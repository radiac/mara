from __future__ import annotations

import asyncio
import logging
import os
import socket
from typing import TYPE_CHECKING, Any

from ..app import event_manager
from ..events import Event, ListenStart, ListenStop
from ..status import Status


if TYPE_CHECKING:
    from ..app import Mara
    from .connections import AbstractConnection

logger = logging.getLogger("mara.server")

DeferredEventType = tuple[
    type[Event], event_manager.HandlerType, event_manager.FilterType
]


class AbstractServer:
    app: Mara | None = None
    host: str
    port: int
    connections: list[AbstractConnection]

    #: Listening socket to use instead of binding a new one, set when restoring
    #: after a restart
    listener: socket.socket | None = None
    _status: Status = Status.IDLE
    _events: list[DeferredEventType]

    #: The task running this server, set by the app while it is running
    task: asyncio.Task | None = None

    def __init__(self):
        self.connections = []
        self._events: list[DeferredEventType] = []

    def __str__(self):
        return self.__class__.__name__

    @property
    def key(self) -> str:
        """
        Identify this server across a restart, to match it with its frozen connections

        A server without a ``host`` and ``port`` must override this to be restarted.
        """
        return f"{type(self).__name__}://{self.host}:{self.port}"

    def get_listening_sockets(self) -> list[Any]:
        """
        Return the sockets this server is listening on
        """
        return []

    def freeze_listener(self) -> int | None:
        """
        Return a duplicate of the file descriptor of the listening socket, so that it
        can be passed to a new process, or None if there is nothing to pass on
        """
        sockets = self.get_listening_sockets()
        if len(sockets) != 1:
            if sockets:
                logger.warning(
                    f"Server {self} listens on {len(sockets)} sockets, "
                    "so cannot pass its socket on"
                )
            return None
        return os.dup(sockets[0].fileno())

    def get_listen_kwargs(self) -> dict[str, Any]:
        """
        Return the arguments which tell asyncio where to listen
        """
        if self.listener is not None:
            return {"sock": self.listener}
        return {"host": self.host, "port": self.port}

    async def run(self, app: Mara):
        """
        Create the server
        """
        self.app = app

        # Register deferred events
        for event_class, handler, filters in self._events:
            self.app.on(event_class=event_class, handler=handler, **filters)

        # Initialise server and listen
        await self.create()
        await self.listen()

    async def create(self):
        logger.debug(f"Server starting: {self}")
        self._status = Status.STARTING

    async def listen(self):
        """
        Main listening loop
        """
        logger.debug(f"Server running: {self}")
        self._status = Status.RUNNING

        # Raise the event
        await self.app.events.trigger(ListenStart(self))

        # Start the server
        await self.listen_loop()

        # Look has exited, likely due to a call to self.stop()
        logger.debug(f"Server stopping: {self}")
        await self.app.events.trigger(ListenStop(self))
        logger.info(f"Server stopped: {self}")
        self._status = Status.STOPPED

    async def listen_loop(self):
        """
        Placeholder for subclasses to implement their listen loop
        """
        pass

    async def connected(self, connection: AbstractConnection):
        """
        Register a new connection and start the lifecycle
        """
        logger.info(f"[{self}] Connection from {connection}")
        self.connections.append(connection)
        connection.run()

    async def thaw_connection(self, state: dict[str, Any]) -> AbstractConnection:
        """
        Create a connection from the state returned by its ``freeze()`` method

        If the connection froze a ``socket`` file descriptor, it is replaced in
        ``state`` by a non-blocking ``socket.socket`` for the same descriptor.

        A server whose connections can be frozen must implement this.
        """
        raise NotImplementedError(f"{self} cannot restore connections")

    async def thawed(self, connection: AbstractConnection):
        """
        Register a connection which has been restored after a restart, and start its
        lifecycle
        """
        logger.info(f"[{self}] Connection {connection} restored")
        self.connections.append(connection)
        connection.run()

    async def disconnected(self, connection: AbstractConnection):
        """
        Unregister a connection that has disconnected

        Safe to call for a connection which has already been unregistered.
        """
        if connection in self.connections:
            self.connections.remove(connection)

    def stop(self):
        """
        Shut down the server
        """
        self._status = Status.STOPPING
        logger.info(f"Server closing: {self}")

    async def shutdown(self):
        """
        Release anything which stops the server from finishing

        Called once while the app is shutting down, after ``stop()``,
        and after the connections have been closed.
        """

    @property
    def status(self) -> Status:
        return self._status

    def on(
        self,
        event_class: type[Event],
        handler: event_manager.HandlerType | None = None,
        **filters: event_manager.FilterType,
    ):
        filters["server"] = self

        if self.app is not None:
            return self.app.on(event_class=event_class, handler=handler, **filters)

        def defer(handler):
            self._events.append((event_class, handler, filters))
            return handler

        if handler is not None:
            defer(handler)
            return handler

        return defer


class AbstractAsyncioServer(AbstractServer):
    """
    Base class for servers based on asyncio.Server
    """

    server: asyncio.base_events.Server

    async def listen_loop(self):
        # Not serve_forever(): from Python 3.15 that closes every client socket as
        # soon as the server is closed, before the connections can close cleanly
        try:
            async with self.server:
                await self.server.start_serving()
                await self.server.wait_closed()
        except asyncio.CancelledError:
            # The task is cancelled if the connections do not close in time
            if self._status != Status.STOPPING:
                raise

    def get_listening_sockets(self) -> list[Any]:
        if not hasattr(self, "server"):
            return []
        return list(self.server.sockets)

    def stop(self):
        """
        Shut down the server
        """
        super().stop()
        self.server.close()

    @property
    def status(self) -> Status:
        status = super().status

        if status == Status.RUNNING and not self.server.is_serving():
            return Status.STARTING

        return status
