from __future__ import annotations

import asyncio
import json
import logging
import os
import signal
import sys
import threading
import warnings
from concurrent.futures import ThreadPoolExecutor
from typing import TYPE_CHECKING, Any, Callable, Coroutine

from .. import constants
from ..angel import Angel
from ..angel.client import AngelClient
from ..events import (
    Event,
    FreezeApp,
    PostRestart,
    PostStart,
    PostStop,
    PreStart,
    PreStop,
    ThawApp,
)
from ..exceptions import ThawError
from ..status import Status
from ..storage.base import Store
from ..storage.dict import DictStore
from . import event_manager
from .logging import configure as configure_logging
from .servers import ServerRegistry
from .timers import TimerRegistry


if TYPE_CHECKING:
    from ..servers import AbstractServer
    from ..timers import AbstractTimer

configure_logging()
logger = logging.getLogger("mara.app")


#: Signals which ask Mara to shut down
SHUTDOWN_SIGNALS = (signal.SIGINT, signal.SIGTERM)


class Mara:
    """
    Orchestrate servers and tasks
    """

    loop: asyncio.AbstractEventLoop | None = None
    servers: ServerRegistry
    events: event_manager.EventManager
    timers: TimerRegistry

    #: State which is kept when the app restarts
    state: Store
    _status: Status = Status.IDLE

    #: Connection to the angel, if the app was started by one
    _angel: AngelClient | None = None

    #: Set by stop(), ends the main loop. None when the app is not running
    _stop_event: asyncio.Event | None = None

    #: Set by a second shutdown signal, stops waiting for servers to stop
    _force_shutdown: asyncio.Event | None = None

    def __init__(self):
        self.servers = ServerRegistry(self)
        self.timers = TimerRegistry(self)
        self.state = DictStore()

        self.events = event_manager.EventManager(self)

    def add_server(self, server: AbstractServer) -> AbstractServer:
        """
        Add a new Server instance to the async loop

        The server will start listening when the app is ``run()``. If it is already
        running, it will start listening immediately.
        """
        logger.debug(f"Add server {server}")
        self.servers.append(server)

        if self.loop:
            self._create_server_task(server)

        return server

    def _create_server_task(self, server: AbstractServer):
        """
        Start the server's task, unless it has already been started
        """
        if server.task is None:
            logger.debug(f"Running server {server}")
            if self._angel:
                self._angel.adopt_listener(server)
            server.task = self.create_task(server.run(self))

    def remove_server(self, server: AbstractServer):
        """
        Stop and remove the specified Server instance
        """
        if server.status == Status.RUNNING:
            logger.debug(f"Stopping server {server}")
            server.stop()

        logger.debug(f"Removing server {server}")
        self.servers.remove(server)

    def add_timer(self, timer: AbstractTimer) -> AbstractTimer:
        """
        Add a new Timer instance to the async loop

        The timer will start when the app is ``run()``. If it is already running, it
        will start immediately.

        Returns the timer instance. Because timer instances are callable decorators, you
        can use this as a decorator to define a timer and its function in one::

            @app.add_timer(PeriodicTimer(every=1))
            async def tick(timer):
                ...

        which is shorthand for::

            async def tick(timer):
                ...

            timer = PeriodicTimer(every=60)
            app.add_timer(timer)
            timer(tick)
        """
        logger.debug(f"Add timer {timer}")
        self.timers.append(timer)

        if self.loop:
            logger.debug(f"Timer {timer} starting")
            self.create_task(timer.run(self))
            logger.debug(f"Timer {timer} stopped")

        return timer

    def run(self):
        """
        Start the main app async loop

        This will start any Servers which have been added with ``add_server()``
        """
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            pass
        else:
            raise RuntimeError("Mara.run() cannot be called from a running event loop")

        self._angel = AngelClient.from_environment(self)
        if self._angel:
            self._angel.connect()
        else:
            logger.info("Running without angel")

        self._status = Status.STARTING
        self.loop = loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        executor = ThreadPoolExecutor()
        loop.set_default_executor(executor)
        self._stop_event = asyncio.Event()
        self._force_shutdown = asyncio.Event()
        restore_signals = self._install_signal_handlers(loop)

        try:
            loop.run_until_complete(self._main())
        finally:
            loop.run_until_complete(loop.shutdown_asyncgens())
            # Python 3.11 cannot give up on loop.shutdown_default_executor() once it has
            # started, so wait for the pool in a thread of its own
            waiter = threading.Thread(target=executor.shutdown, daemon=True)
            waiter.start()
            waiter.join(constants.SHUTDOWN_TIMEOUT)
            if waiter.is_alive():
                logger.error("Thread pool did not shut down in time, giving up on it")
            restore_signals()
            asyncio.set_event_loop(None)
            loop.close()
            self._status = Status.STOPPED
            self.loop = None
            self._stop_event = None
            self._force_shutdown = None
            for server in self.servers:
                server.task = None
            logger.debug("Loop stopped")

            # Loop has terminated
            asyncio.run(self.events.trigger(PostStop()))

    def angel(self):
        """
        Run the app under an angel

        Starts an angel, or if there is already an angel, runs the app.
        """
        if os.environ.get(constants.ANGEL_ENV_VAR):
            self.run()
            return

        command = [sys.executable, *sys.orig_argv[1:]]
        sys.exit(asyncio.run(Angel(command).run()))

    async def freeze(self) -> dict[str, Any]:
        """
        Freeze the app's state, timers and servers so that it can be restarted

        Returns a dict which is safe to serialise to json, for ``thaw()``.
        """
        # Avoid circular import
        from .. import __version__

        # Servers go first, so connection handlers can change the app state
        frozen_servers = await self.servers.freeze()

        event = FreezeApp(json.loads(await self.state.store()))
        await self.events.trigger(event)

        return {
            "format": constants.FREEZE_FORMAT,
            "mara": __version__,
            "state": event.state,
            "timers": self.timers.freeze(),
            **frozen_servers,
        }

    async def thaw(
        self, frozen: dict[str, Any], sockets: dict[str, int] | None = None
    ) -> None:
        """
        Restore the app's state, timers and servers

        Call this before the app starts.

        Raises ``ThawError`` if the data is not in a format this version of Mara can
        read.

        Arguments:
            frozen (dict): Frozen data from ``freeze()``
            sockets (dict): File descriptors by name, as this process knows them.
                Defaults to the descriptors in ``frozen``, for a process which
                inherited them.
        """
        if frozen.get("format") != constants.FREEZE_FORMAT:
            raise ThawError(
                f"Cannot thaw data in format {frozen.get('format')!r}, expected "
                f"{constants.FREEZE_FORMAT}"
            )

        self.state = await type(self.state).restore(json.dumps(frozen["state"]))
        await self.events.trigger(ThawApp(frozen["state"]))
        self.timers.thaw(frozen["timers"])
        await self.servers.thaw(frozen, sockets)

    async def _main(self):
        """
        Start up, run until stop() is called, then shut down
        """
        try:
            logger.debug("Loop starting")
            if self._angel:
                await self._start_with_angel()
            await self.events.trigger(PreStart())

            # A stop requested while starting up skips straight to shutting down
            if not self._stop_event.is_set():
                for server in self.servers:
                    self._create_server_task(server)

                for timer in self.timers:
                    self.create_task(timer.run(self))

                logger.debug("Loop running")
                self._status = Status.RUNNING
                await self.events.trigger(PostStart())
                if self._angel and self._angel.frozen:
                    await self.events.trigger(PostRestart())
                await self._stop_event.wait()
        finally:
            logger.debug("Loop stopping")
            self._status = Status.STOPPING
            await self.events.trigger(PreStop())
            await self._shutdown_tasks()

    async def _start_with_angel(self) -> None:
        """
        Restore what the previous process froze, and start talking to the angel
        """
        for server in self.servers:
            self._angel.adopt_listener(server)

        if self._angel.frozen:
            try:
                await self.thaw(self._angel.frozen, self._angel.sockets)
            except Exception:
                logger.exception("Could not restore the app after the restart")
                self._angel.send({"type": "failed"})
                raise
        self._angel.start()

    def restart(self) -> bool:
        """
        Ask the angel to restart the app, keeping its connections

        Returns False if the app was not started by the angel.
        """
        if self._angel is None:
            logger.warning("Cannot restart without the angel - start with ``mara``")
            return False
        self._angel.send({"type": "restart"})
        return True

    def resume(self, frozen: dict[str, Any] | None = None) -> None:
        """
        Carry on after ``freeze()`` when the restart has been abandoned

        Arguments:
            frozen (dict): The dict returned by ``freeze()``, to release what it holds
        """
        self.servers.resume(frozen)

    def _install_signal_handlers(
        self, loop: asyncio.AbstractEventLoop
    ) -> Callable[[], None]:
        """
        Shut down on SIGINT and SIGTERM, and restart on SIGHUP if there is an angel

        Returns a function which restores the previous handlers.
        """
        # Signal handlers can only be installed from the main thread
        if threading.current_thread() is not threading.main_thread():
            logger.debug("Not in main thread, not handling signals")
            return lambda: None

        handlers = {sig: self._handle_signal for sig in SHUTDOWN_SIGNALS}
        if self._angel:
            handlers[signal.SIGHUP] = self._handle_hangup

        previous = {}
        for sig, handler in handlers.items():
            previous[sig] = signal.getsignal(sig)
            loop.add_signal_handler(sig, handler, sig)

        def restore():
            for sig, handler in previous.items():
                loop.remove_signal_handler(sig)
                # remove_signal_handler resets to the default, not to what was there
                signal.signal(sig, handler)

        return restore

    def _handle_hangup(self, sig: signal.Signals) -> None:
        logger.info(f"Received {sig.name}, restarting")
        self.restart()

    def _handle_signal(self, sig: signal.Signals) -> None:
        """
        Handle a shutdown signal

        The first call asks for a graceful stop, the second stops waiting for servers.
        """
        if not self._stop_event.is_set():
            logger.info(f"Received {sig.name}, shutting down")
            self.stop()
            return

        logger.warning(f"Received {sig.name} again, forcing shutdown")
        if self._force_shutdown:
            self._force_shutdown.set()

    async def _shutdown_tasks(self) -> None:
        """
        Wait for servers to finish stopping, then cancel everything left running
        """
        logger.debug(f"Waiting up to {constants.SHUTDOWN_TIMEOUT}s for servers to stop")
        stopped = asyncio.ensure_future(self._shutdown_servers())
        forced = asyncio.ensure_future(self._force_shutdown.wait())
        try:
            await asyncio.wait(
                [stopped, forced],
                timeout=constants.SHUTDOWN_TIMEOUT,
                return_when=asyncio.FIRST_COMPLETED,
            )
        finally:
            if not stopped.done():
                running = ", ".join(
                    str(server)
                    for server in self.servers
                    if server.status != Status.STOPPED
                )
                logger.warning(f"Servers did not stop in time, cancelling: {running}")
            stopped.cancel()
            forced.cancel()

        current = asyncio.current_task()
        remaining = [task for task in asyncio.all_tasks() if task is not current]
        if remaining:
            logger.debug(f"Cancelling {len(remaining)} tasks")
            for task in remaining:
                task.cancel()
            _, stuck = await asyncio.wait(remaining, timeout=constants.SHUTDOWN_TIMEOUT)
            if stuck:
                logger.error(f"{len(stuck)} tasks did not cancel, giving up on them")

    async def _shutdown_servers(self) -> None:
        """
        Close all connections and shut down the servers
        """
        connections = [
            connection for server in self.servers for connection in server.connections
        ]
        if connections:
            logger.debug(f"Closing {len(connections)} connections")
            await asyncio.gather(
                *(connection.close() for connection in connections),
                return_exceptions=True,
            )

        results = await asyncio.gather(
            *(server.shutdown() for server in self.servers), return_exceptions=True
        )
        for server, result in zip(self.servers, results):
            if isinstance(result, BaseException):
                logger.error(f"Failed to shut down server {server}", exc_info=result)

        pending = [
            server.task
            for server in self.servers
            if server.task and not server.task.done()
        ]
        if pending:
            await asyncio.wait(pending)

    def create_task(self, task_fn: Coroutine[Any, Any, Any]):
        if self.loop is None:
            # TODO: Handle pending tasks here
            raise ValueError("Loop is not running")
        task = self.loop.create_task(task_fn)
        task.add_done_callback(self._handle_task_complete)
        return task

    def _handle_task_complete(self, task: asyncio.Task):
        try:
            task.result()
        except asyncio.CancelledError:
            pass
        except Exception:
            logger.exception("Task failed")

    def on(
        self,
        event_class: type[Event],
        handler: event_manager.HandlerType | None = None,
        **filters: event_manager.FilterType,
    ):
        """
        Bind a handler callback to the specified event class, and to its subclasses

        Arguments:
            event_class (Type[Event]): The Event class to listen for
            handler (Awaitable | None): The handler, if not being decorated
            **filters: Key value pairs to match against inbound events

        Can be called directly::

            app.on(Event, handler)

        or can be called as a decorator with no handler argument::

            @app.on(Event)
            async def callback(event):
                ...

        and can filter based on event attributes::

            @app.on(ServerEvent, server=telnet)
            async def callback(event):
                ...
        """
        return self.events.listen(event_class, handler, **filters)

    @property
    def status(self):
        """
        Get the status of the app and its servers

        Difference between this and self._status is when the app loop is RUNNING, this
        will return STARTING until all servers are listening
        """
        if not self._status == Status.RUNNING:
            return self._status

        if all([server.status == Status.RUNNING for server in self.servers]):
            return Status.RUNNING
        return Status.STARTING

    def stop(self):
        """
        This will ask the main loop to stop, shutting down all servers, connections and
        other async tasks.
        """
        # Nothing to do if the app isn't running, or is already stopping
        if self._stop_event is None or self._stop_event.is_set():
            return
        self._stop_event.set()

        logger.debug("Stopping servers")
        for server in self.servers:
            # Servers which haven't been launched yet have nothing to stop
            if server.task is None:
                continue
            try:
                server.stop()
            except Exception:
                # A server which failed to start may not be able to stop; it must
                # not stop the rest of the app from shutting down
                logger.exception(f"Failed to stop server {server}")


class App(Mara):
    """
    Deprecated alias for :class:`Mara`

    Will be removed in version 2.3
    """

    def __init__(self, *args, **kwargs):
        warnings.warn(
            "mara.App has been renamed to mara.Mara and will be removed in version 2.3",
            DeprecationWarning,
            stacklevel=2,
        )
        super().__init__(*args, **kwargs)
