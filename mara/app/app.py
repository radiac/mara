from __future__ import annotations

import asyncio
import logging
import signal
import threading
import warnings
from typing import TYPE_CHECKING, Any, Callable, Coroutine, List

from .. import constants
from ..events import Event, PostStart, PostStop, PreStart, PreStop
from ..status import Status
from . import event_manager
from .logging import configure as configure_logging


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
    servers: List[AbstractServer]
    events: event_manager.EventManager
    timers: List[AbstractTimer]
    _status: Status = Status.IDLE

    #: Set by stop(), ends the main loop. None when the app is not running
    _stop_event: asyncio.Event | None = None

    #: Set by a second shutdown signal, stops waiting for servers to stop
    _force_shutdown: asyncio.Event | None = None

    def __init__(self):
        self.servers = []
        self.timers = []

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

            # TODO: extend self.create_task to callback to a fn to clean up self.timers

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

        self._status = Status.STARTING
        self.loop = loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        self._stop_event = asyncio.Event()
        self._force_shutdown = asyncio.Event()
        restore_signals = self._install_signal_handlers(loop)

        try:
            loop.run_until_complete(self._main())
        finally:
            loop.run_until_complete(loop.shutdown_asyncgens())
            try:
                loop.run_until_complete(
                    asyncio.wait_for(
                        loop.shutdown_default_executor(),
                        timeout=constants.SHUTDOWN_TIMEOUT,
                    )
                )
            except asyncio.TimeoutError:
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

    async def _main(self):
        """
        Start up, run until stop() is called, then shut down
        """
        try:
            logger.debug("Loop starting")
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
                await self._stop_event.wait()
        finally:
            logger.debug("Loop stopping")
            self._status = Status.STOPPING
            await self.events.trigger(PreStop())
            await self._shutdown_tasks()

    def _install_signal_handlers(
        self, loop: asyncio.AbstractEventLoop
    ) -> Callable[[], None]:
        """
        Shut down on SIGINT and SIGTERM

        Returns a function which restores the previous handlers.
        """
        # Signal handlers can only be installed from the main thread
        if threading.current_thread() is not threading.main_thread():
            logger.debug("Not in main thread, not handling signals")
            return lambda: None

        previous = {}
        for sig in SHUTDOWN_SIGNALS:
            previous[sig] = signal.getsignal(sig)
            loop.add_signal_handler(sig, self._handle_signal, sig)

        def restore():
            for sig, handler in previous.items():
                loop.remove_signal_handler(sig)
                # remove_signal_handler resets to the default, not to what was there
                signal.signal(sig, handler)

        return restore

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
