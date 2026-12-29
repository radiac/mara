"""
The angel's child process
"""

from __future__ import annotations

import asyncio
import logging
import os
import socket
from multiprocessing.connection import Connection
from typing import TYPE_CHECKING, Any

from .. import constants
from ..events import ListenStart, PreRestart
from ..status import Status
from .channel import Channel


if TYPE_CHECKING:
    from ..app import Mara
    from ..servers import AbstractServer

logger = logging.getLogger("mara.angel")


class AngelClient:
    """
    Lets the app take part in restarts managed by the angel
    """

    app: Mara
    channel: Channel

    #: Data from the previous process (or None if no previous process)
    frozen: dict[str, Any] | None = None

    #: File descriptors in ``frozen``
    sockets: dict[str, int]

    #: Listening sockets which the angel has kept, {server_key: socket}
    listeners: dict[str, socket.socket]

    #:Data this process is freezing for a restart
    _freezing: dict[str, Any] | None = None

    def __init__(self, app: Mara, channel: Channel):
        self.app = app
        self.channel = channel
        self.sockets = {}
        self.listeners = {}

    @classmethod
    def from_environment(cls, app: Mara) -> AngelClient | None:
        """
        Connect to the angel which started this process, if there is one
        """
        fd = os.environ.pop(constants.ANGEL_ENV_VAR, None)
        if fd is None:
            return None
        return cls(app, Channel(Connection(int(fd))))

    def connect(self):
        """
        Wait for the angel to say how to start

        Call before the app's loop starts.
        """
        message, fds = self.channel.receive_blocking()
        if message["type"] != "start":
            raise RuntimeError(f"Angel sent {message['type']} instead of start")

        for key in message["listeners"]:
            self.listeners[key] = socket.socket(fileno=fds.pop(0))
        self.sockets = dict(zip(message["sockets"], fds))
        self.frozen = message["frozen"]

    def adopt_listener(self, server: AbstractServer):
        """
        Use the listening socket the angel kept for this server, if it has one
        """
        listener = self.listeners.pop(server.key, None)
        if listener is not None:
            listener.setblocking(False)
            server.listener = listener

    def send(self, message: dict[str, Any], fds: list[int] | None = None):
        try:
            self.channel.send(message, fds)
        except OSError:
            logger.error(f"Could not tell the angel: {message['type']}")

    def start(self):
        """
        Start talking to the angel, once the app's loop is running
        """
        self.app.on(ListenStart, self._register_listener)
        self.app.create_task(self._listen())
        self.app.create_task(self._send_ready())

    async def _register_listener(self, event: ListenStart):
        """
        Give the angel a listening socket which the server has just bound, so that it
        keeps it for the next process
        """
        server = event.server
        if server.listener is not None:
            return
        fd = server.freeze_listener()
        if fd is None:
            return
        try:
            self.send({"type": "listeners", "names": [server.key]}, [fd])
        finally:
            os.close(fd)

    async def _send_ready(self):
        """
        Tell the angel when every server is listening
        """
        while self.app.status != Status.RUNNING:
            await asyncio.sleep(0.05)
        self.send({"type": "ready"})

    async def _listen(self):
        while True:
            message, _ = await self.channel.receive()
            kind = message["type"]
            if kind == "freeze":
                await self._freeze()
            elif kind == "abort":
                self._resume()
            elif kind == "commit":
                self._exit()
            elif kind == "closed":
                logger.warning("Lost the angel, shutting down")
                self.app.stop()
                return
            else:
                logger.warning(f"Unknown message from the angel: {kind}")

    async def _freeze(self):
        logger.info("Freezing for a restart")
        try:
            await self.app.events.trigger(PreRestart())
            frozen = await self.app.freeze()
        except Exception:
            logger.exception("Could not freeze")
            self.send({"type": "failed"})
            self.app.resume()
            return

        self._freezing = frozen
        names = list(frozen["sockets"])
        self.send(
            {"type": "frozen", "payload": frozen, "names": names},
            [frozen["sockets"][name] for name in names],
        )

    def _resume(self):
        logger.warning("Restart failed, carrying on")
        self.app.resume(self._freezing)
        self._freezing = None

    def _exit(self):
        """
        Leave the connections to the new process
        """
        logger.info("Handed over to the new process")
        logging.shutdown()
        os._exit(0)
