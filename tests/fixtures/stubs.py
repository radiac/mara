"""
Servers and connections which can be frozen and thawed without real sockets
"""

from __future__ import annotations

import asyncio

import pytest

from mara import Mara
from mara.exceptions import UnserialisableError
from mara.servers import AbstractServer
from mara.servers.connections import AbstractConnection


class StubConnection(AbstractConnection[str]):
    """
    A connection which can be frozen
    """

    def __init__(self, server: AbstractServer, ident: int = 0):
        super().__init__(server)
        self.ident = ident
        self.written: list[str] = []

    def __str__(self):
        return f"stub{self.ident}"

    def freeze(self):
        return {"ident": self.ident}

    async def read(self) -> str:
        await asyncio.Event().wait()

    async def _write(self, data: str):
        self.written.append(data)

    async def close(self):
        self.connected = False
        await super().close()


class UnfreezableConnection(StubConnection):
    def freeze(self):
        raise UnserialisableError("stub cannot be frozen")


class StubServer(AbstractServer):
    connection_class = StubConnection

    def __init__(self, name: str = "stub"):
        super().__init__()
        self.host = name
        self.port = 1

    async def thaw_connection(self, state):
        return self.connection_class(self, state["ident"])


@pytest.fixture
async def app_with_loop():
    """
    An app with a running loop, so that its connections can start their tasks
    """
    app = Mara()
    app.loop = asyncio.get_running_loop()
    yield app
    for server in app.servers:
        for connection in list(server.connections):
            await connection.close()
    app.loop = None


def add_stub_server(app: Mara, server: StubServer | None = None) -> StubServer:
    server = server or StubServer()
    server.app = app
    app.servers.append(server)
    return server


def add_stub_connection(
    server: StubServer, connection: AbstractConnection | None = None
) -> AbstractConnection:
    connection = connection or server.connection_class(server)
    server.connections.append(connection)
    return connection
