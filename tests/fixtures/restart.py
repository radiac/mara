"""
Helpers for tests which freeze an app in one Mara and thaw it in another
"""

from __future__ import annotations

import asyncio
from typing import Any

import pytest

from mara import Mara, events
from mara.servers import AbstractServer


def make_echo_app(server: AbstractServer) -> Mara:
    """
    Create an app with a running loop, which has the server and echoes what it receives
    """
    app = Mara()
    app.loop = asyncio.get_running_loop()
    app.servers.append(server)

    @app.on(events.Receive)
    async def echo(event: events.Receive):
        event.connection.write(f"echo {event.data}")

    return app


async def start_server(app: Mara, server: AbstractServer) -> tuple[str, int]:
    """
    Start a server in the app, and return the address it is listening on
    """
    app.loop.create_task(server.run(app))
    while not server.get_listening_sockets():
        await asyncio.sleep(0.01)
    return server.get_listening_sockets()[0].getsockname()[:2]


@pytest.fixture
async def restarted():
    """
    The apps and clients created by a test, which are shut down afterwards
    """
    apps: list[Mara] = []
    clients: list[Any] = []
    yield apps, clients
    for client in clients:
        client.close()
    for app in apps:
        for server in app.servers:
            server.stop()
            for connection in list(server.connections):
                await connection.close()
