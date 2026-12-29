from __future__ import annotations

import asyncio
import os
from typing import TYPE_CHECKING, Any, Protocol

from ...exceptions import UnserialisableError
from .base import AbstractConnection


if TYPE_CHECKING:
    from ..servers import AbstractServer


class ConnectionCanStream(Protocol):
    reader: asyncio.StreamReader
    writer: asyncio.StreamWriter

    def __init__(
        self,
        server: AbstractServer,
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
    ): ...


class SocketMixin(AbstractConnection):
    """
    Mixin for any connection class which uses byte sockets
    """

    reader: asyncio.StreamReader
    writer: asyncio.StreamWriter

    def __init__(
        self,
        server: AbstractServer,
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
    ):
        super().__init__(server)
        self.reader = reader
        self.writer = writer

    def __str__(self) -> str:
        ip, port = self.writer.get_extra_info("peername")
        return str(ip)

    def get_transport(self) -> asyncio.Transport:
        return self.writer.transport

    def freeze(self) -> dict[str, Any]:
        # OpenSSL holds the state of a TLS connection, which cannot be passed on
        if self.writer.get_extra_info("ssl_object") is not None:
            raise UnserialisableError("TLS connections cannot be frozen")

        sock = self.writer.get_extra_info("socket")
        return {
            "socket": os.dup(sock.fileno()),
            "buffer": bytes(self.reader._buffer).hex(),
        }

    async def _write(self, data: bytes):
        self.writer.write(data)
        await self.writer.drain()
        self._check_is_active()

    def _check_is_active(self):
        if self.reader.at_eof() or self.writer.transport.is_closing():
            self.connected = False

    async def close(self):
        # Close the streams
        self.writer.close()
        try:
            await self.writer.wait_closed()
        except OSError:
            # The client has already gone
            pass

        # Terminate the listener loop
        # TODO
        # this.listener_task

        await super().close()


class SocketConnection(SocketMixin, AbstractConnection[bytes]):
    """
    Read and write bytes
    """

    async def read(self) -> bytes:
        # TODO: read size and buffers
        data = await self.reader.read(1024)
        self._check_is_active()
        return data


class TextConnection(SocketMixin, AbstractConnection[str]):
    """
    Read and write unicode over an underlying byte socket
    """

    async def read(self) -> str:
        # TODO: read size and buffers
        try:
            data: bytes = await self.reader.readuntil(b"\r\n")
        except asyncio.exceptions.IncompleteReadError:
            self.connected = False
            return ""
        data = data.rstrip(b"\r\n")
        self._check_is_active()
        text: str = data.decode()
        return text

    def write(self, data: str, *, end: str = "\r\n"):
        raw_data: bytes = f"{data}{end}".encode()
        super().write(raw_data)
