"""
Messages and file descriptors between the angel and the process it supervises
"""

from __future__ import annotations

import asyncio
import json
from multiprocessing import reduction
from multiprocessing.connection import Connection
from typing import Any


class Channel:
    """
    One end of the connection between the angel and a supervised process

    A message is a json-safe dict, and can be followed by file descriptors.
    """

    def __init__(self, connection: Connection):
        self.connection = connection

    def close(self):
        self.connection.close()

    def send(self, message: dict[str, Any], fds: list[int] | None = None):
        """
        Send a message, and then any file descriptors to go with it

        Raises ``OSError`` if the other end has gone.
        """
        fds = fds or []
        data = json.dumps({**message, "fds": len(fds)}).encode()
        self.connection.send_bytes(data)
        for fd in fds:
            # The destination pid is not used on unix
            reduction.send_handle(self.connection, fd, 0)

    def receive_blocking(self) -> tuple[dict[str, Any], list[int]]:
        """
        Wait for the next message, and the file descriptors which came with it

        If the other end has gone, returns a ``closed`` message.
        """
        try:
            data = self.connection.recv_bytes()
        except (EOFError, ConnectionResetError):
            return {"type": "closed"}, []
        message = json.loads(data)
        fds = [
            reduction.recv_handle(self.connection) for _ in range(message.pop("fds"))
        ]
        return message, fds

    async def receive(self) -> tuple[dict[str, Any], list[int]]:
        """
        Wait for the next message without blocking the loop
        """
        loop = asyncio.get_running_loop()
        readable = loop.create_future()
        fileno = self.connection.fileno()
        loop.add_reader(fileno, readable.set_result, None)
        try:
            await readable
        finally:
            loop.remove_reader(fileno)

        # The message is already on its way, so this will not block for long
        return self.receive_blocking()
