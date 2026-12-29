"""
Telnet server

Wrapper around telnetlib3, https://pypi.org/project/telnetlib3/
"""

from __future__ import annotations

import asyncio
from typing import Any

from .. import constants
from ..constants import DEFAULT_HOST, DEFAULT_PORT
from .base import AbstractAsyncioServer
from .connections.telnet import TelnetConnection


try:
    import telnetlib3
except ImportError:
    raise ImportError("telnetlib3 not found - pip install mara[telnet]") from None


class RestoredTelnetProtocol(telnetlib3.TelnetServer):
    """
    Telnet protocol for a connection which has already been negotiated by a previous
    process: it applies the saved options in place of negotiating again
    """

    def __init__(self, state: dict[str, Any], **kwargs):
        super().__init__(**kwargs)
        self.state = state

    def begin_negotiation(self):
        self._extra.update(self.state["extra"])
        for name, options in self.state["options"].items():
            target = getattr(self.writer, f"{name}_option")
            for option, enabled in options.items():
                dict.__setitem__(target, bytes.fromhex(option), enabled)

        # The client has already answered everything
        self._advanced = True
        self._waiter_connected.set_result(None)


class TelnetServer(AbstractAsyncioServer):
    connection_class: type[TelnetConnection] = TelnetConnection

    def __init__(
        self, host: str = DEFAULT_HOST, port: int = DEFAULT_PORT, **telnet_kwargs
    ):
        self.host = host
        self.port = port

        if "shell" in telnet_kwargs:
            raise ValueError("Cannot specify a shell for TelnetServer")
        self.telnet_kwargs = telnet_kwargs
        self.telnet_kwargs["shell"] = self.handle_connect

        super().__init__()

    def __str__(self):
        return f"Telnet {self.host}:{self.port}"

    async def create(self):
        await super().create()
        if not self.app or (loop := self.app.loop) is None:
            raise ValueError("Cannot start TelnetServer without running loop")

        self.server = await loop.create_server(
            protocol_factory=lambda: telnetlib3.TelnetServer(**self.telnet_kwargs),
            **self.get_listen_kwargs(),
        )

    async def thaw_connection(self, state: dict[str, Any]) -> TelnetConnection:
        loop = asyncio.get_running_loop()
        shell_args: asyncio.Future = loop.create_future()

        async def restored_shell(reader, writer):
            shell_args.set_result((reader, writer))

        await loop.connect_accepted_socket(
            lambda: RestoredTelnetProtocol(
                state, **{**self.telnet_kwargs, "shell": restored_shell}
            ),
            sock=state["socket"],
        )
        reader, writer = await asyncio.wait_for(shell_args, constants.SHUTDOWN_TIMEOUT)

        # Anything the old process had read but not handled
        reader.feed_data(bytes.fromhex(state["buffer"]))
        return self.connection_class(server=self, reader=reader, writer=writer)

    async def handle_connect(
        self, reader: telnetlib3.TelnetReader, writer: telnetlib3.TelnetWriter
    ):
        connection: TelnetConnection = self.connection_class(
            server=self, reader=reader, writer=writer
        )
        await self.connected(connection)
