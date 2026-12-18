"""
Connections should be released from their server once the client disconnects, after
Disconnect handlers have run
"""

import time

import pytest

from mara import Mara, events
from mara.servers.socket import SocketServer


def wait_for(condition, timeout: float = 5):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if condition():
            return True
        time.sleep(0.05)
    return condition()


@pytest.fixture
def socket_app(app_harness):
    app = Mara()
    server = SocketServer()
    app.add_server(server)

    # Records whether the connection was still registered when handlers ran
    seen: list[bool] = []

    @app.on(events.Receive)
    async def echo(event: events.Receive):
        event.connection.write(event.data)

    @app.on(events.Disconnect)
    async def record(event: events.Disconnect):
        seen.append(event.connection in server.connections)

    app_harness(app)
    return app, server, seen


def test_socket_disconnect__connection_removed_after_handlers(
    socket_app, socket_client_factory
):
    _, server, seen = socket_app
    client = socket_client_factory()
    client.write(b"hello")
    assert client.read() == b"hello"
    assert len(server.connections) == 1

    client.close()
    assert wait_for(lambda: not server.connections)
    assert server.connections == []

    # The Disconnect handler ran while the connection was still registered
    assert seen == [True]


def test_socket_disconnect__handler_close_is_safe(app_harness, socket_client_factory):
    app = Mara()
    server = SocketServer()
    app.add_server(server)
    closed: list[bool] = []

    @app.on(events.Disconnect)
    async def close_again(event: events.Disconnect):
        # Closing in a handler as well as the automatic close must not fail
        await event.connection.close()
        closed.append(True)

    app_harness(app)

    client = socket_client_factory()
    assert wait_for(lambda: len(server.connections) == 1)
    client.close()

    assert wait_for(lambda: closed)
    assert wait_for(lambda: not server.connections)
