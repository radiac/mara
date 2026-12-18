from __future__ import annotations

from typing import TYPE_CHECKING

import asyncssh

from .base import AbstractConnection


if TYPE_CHECKING:
    from ..ssh import SSHServer


class SSHConnection(AbstractConnection[str]):
    """
    Read and write unicode over an SSH session
    """

    process: asyncssh.SSHServerProcess
    _str: str | None = None
    _closed: bool = False

    def __init__(self, server: SSHServer, process: asyncssh.SSHServerProcess):
        super().__init__(server)
        self.process = process
        self._str = None

    def __str__(self) -> str:
        # Cache value, it won't be available after connection closes
        if not self._str:
            peer = self.process.get_extra_info("peername")
            self._str = str(peer[0]) if peer else "unknown"
        return self._str

    @property
    def username(self) -> str | None:
        "The username the client connected as"
        username: str | None = self.process.get_extra_info("username")
        return username

    async def _write(self, data: str):
        try:
            self.process.stdout.write(data)
            await self.process.stdout.drain()
        except (asyncssh.Error, OSError):
            # The client has gone - the read loop will tidy up
            self.connected = False
            return
        self._check_is_active()

    def _check_is_active(self):
        if self.process.stdin.at_eof() or self.process.is_closing():
            self.connected = False

    async def close(self):
        if self._closed:
            return
        self._closed = True
        self.connected = False

        # Closing the session ends the server's handler for this connection
        self.process.exit(0)
        await super().close()

    async def read(self) -> str:
        # TODO: read size and buffers
        try:
            data = await self.process.stdin.readline()
        except (asyncssh.Error, OSError):
            data = ""

        # A line always ends in a newline, so empty means the client has gone
        if not data:
            self.connected = False
            return ""

        self._check_is_active()
        return data.rstrip("\r\n")

    def write(self, data: str, *, end: str = "\n"):
        data = f"{data}{end}"
        super().write(data)
