from __future__ import annotations

import asyncio
import logging
from typing import TYPE_CHECKING, Any, Generic, TypeVar

from ... import constants
from ...events import Connect, Disconnect, Receive
from ...exceptions import UnserialisableError
from ...storage.dict import DictStore


if TYPE_CHECKING:
    from ..base import AbstractServer


ContentType = TypeVar("ContentType")

logger = logging.getLogger("mara.connection")


class AbstractConnection(Generic[ContentType]):
    server: AbstractServer
    connected: bool
    read_task: asyncio.Task
    write_task: asyncio.Task
    write_queue: asyncio.Queue
    session: DictStore

    #: True for a connection which has been restored after a restart
    thawed: bool = False

    #: True once the connection has stopped reading, ready to be frozen
    paused: bool = False

    #: True once the Connect event has been triggered, or the connection was restored
    #: from a previous process
    announced: bool = False
    _reading: bool = False

    def __init__(self, server: AbstractServer):
        self.server = server
        self.connected = True
        self.session = DictStore()
        # TODO: Queue(maxsize=?) - configure from server
        self.write_queue = asyncio.Queue()

    def __str__(self):
        return "unknown"

    async def pause(self):
        """
        Stop reading and send everything waiting to be written

        Anything the client sends from now on stays in the operating system's buffer,
        for the process which restores this connection. A handler which is already
        running is allowed to finish.
        """
        self.paused = True
        read_task = getattr(self, "read_task", None)
        if read_task is not None:
            if self._reading:
                read_task.cancel()
            await asyncio.wait([read_task])

        await self.flush_with_timeout()

        transport = self.get_transport()
        if transport is not None:
            transport.pause_reading()
            try:
                async with asyncio.timeout(constants.SHUTDOWN_TIMEOUT):
                    while transport.get_write_buffer_size():
                        await asyncio.sleep(0.01)
            except TimeoutError:
                logger.warning(f"Connection {self} did not send everything in time")

    def get_transport(self) -> asyncio.Transport | None:
        """
        Return the transport this connection reads from and writes to

        ``pause()`` stops it reading and waits for it to send what it has been given.
        A connection which has no transport cannot be frozen.
        """
        return None

    def freeze(self) -> dict[str, Any]:
        """
        Return the state of this connection, other than its session, so that it can be
        restored after a restart

        The dict must be safe to serialise to json, and is only called once the
        connection is paused.

        A connection which uses a socket should put a duplicate of its file descriptor
        in the ``socket`` key. Its server gets it back as a socket in
        ``thaw_connection()``.

        Connections cannot be frozen by default. A connection class which can be
        restored after a restart should override this. One which cannot should raise
        ``UnserialisableError``, which will cause it to be closed.
        """
        raise UnserialisableError(f"{type(self).__name__} cannot be frozen")

    async def read(self) -> ContentType:
        raise NotImplementedError()

    def write(self, data: ContentType):
        """
        Write to the outbound queue
        """
        self.write_queue.put_nowait(data)

    async def flush(self):
        """
        Wait for all outbound data to be sent
        """
        await self.write_queue.join()

    async def _write(self, data: ContentType):
        """
        Write to the connection
        """
        raise NotImplementedError()

    async def flush_with_timeout(self):
        """
        Wait for all outbound data to be sent, giving up after the shutdown timeout
        """
        try:
            await asyncio.wait_for(self.flush(), constants.SHUTDOWN_TIMEOUT)
        except asyncio.TimeoutError:
            logger.warning(f"Connection {self} did not flush in time")

    async def flush_and_close(self):
        """
        Send everything waiting to be written, then close
        """
        await self.flush_with_timeout()
        await self.close()

    async def close(self):
        """
        Close the connection and unregister it from the server

        Subclasses should call this after they close their transport.
        It is called automatically when the client disconnects.

        It is safe to call more than once.
        """
        logger.info(f"Connection {self} closed")

        # Stop the write loop to avoid hanging
        if hasattr(self, "write_task"):
            self.write_task.cancel()

        await self.server.disconnected(self)

    def run(self):
        """
        Add the connection read and write tasks to the app's loop
        """
        if not self.server.app:
            raise ValueError("Connection read loop must be part of an active server")
        self.read_task = self.server.app.create_task(self._read_loop())
        self.write_task = self.server.app.create_task(self._write_loop())

    def resume(self):
        """
        Start reading again after ``pause()``, when a restart has been abandoned
        """
        if not self.paused:
            return
        self.paused = False
        transport = self.get_transport()
        if transport is not None:
            transport.resume_reading()
        self.read_task = self.server.app.create_task(self._read_loop())

    async def _read_loop(self):
        app = self.server.app
        if not app:
            raise ValueError("Connection read loop must be part of an active server")
        if self.thawed:
            logger.info(f"Connection {self} restored")
        elif self.announced:
            logger.info(f"Connection {self} resumed")
        else:
            await app.events.trigger(Connect(self))
            logger.info(f"Connection {self} connected")
        self.announced = True
        while self.connected and not self.paused:
            self._reading = True
            try:
                data: ContentType = await self.read()
            except asyncio.CancelledError:
                # pause() cancels a read which is waiting for data
                if self.paused:
                    return
                raise
            finally:
                self._reading = False
            if data:
                await app.events.trigger(Receive(self, data))

        if self.paused:
            return

        logger.info(f"Connection {self} disconnected")
        await app.events.trigger(Disconnect(self))

        # Handlers have seen the disconnect, now release the connection
        await self.close()

    async def _write_loop(self):
        while self.connected:
            data: ContentType = await self.write_queue.get()
            await self._write(data)
            self.write_queue.task_done()
