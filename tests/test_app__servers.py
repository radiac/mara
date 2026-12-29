import asyncio
import json
import logging
import os
import socket

from mara import Mara, events
from mara.exceptions import UnserialisableError

from .fixtures.stubs import (
    StubConnection,
    StubServer,
    UnfreezableConnection,
    add_stub_connection,
    add_stub_server,
)


def round_trip(frozen: dict) -> dict:
    return json.loads(json.dumps(frozen))


async def test_freeze__connection_round_trip(app_with_loop):
    app = app_with_loop
    server = add_stub_server(app)
    connection = add_stub_connection(server, StubConnection(server, ident=7))
    connection.session.name = "alice"

    @app.on(events.FreezeConnection, server=server)
    async def freeze(event):
        assert event.serialisable
        assert event.state == {"name": "alice"}
        event.state["prompt"] = "password"

    frozen = round_trip(await app.servers.freeze())
    assert frozen == {
        "sockets": {},
        "servers": {
            server.key: {
                "listener": None,
                "connections": [
                    {
                        "connection": {"ident": 7},
                        "state": {"name": "alice", "prompt": "password"},
                    }
                ],
            }
        },
    }

    new = Mara()
    new.loop = asyncio.get_running_loop()
    new_server = add_stub_server(new)
    seen = []

    @new.on(events.ThawConnection)
    async def thaw(event):
        # The connection and session have already been restored
        seen.append(
            (
                event.connection.ident,
                event.connection.session.prompt,
                event.state["name"],
                event.connection in new_server.connections,
            )
        )

    await new.servers.thaw(frozen)

    assert seen == [(7, "password", "alice", False)]
    [restored] = new_server.connections
    assert restored.ident == 7
    assert restored.thawed
    assert restored.session.name == "alice"
    assert restored.read_task and not restored.read_task.done()

    await restored.close()


async def test_thaw__restored_connection_does_not_trigger_connect(app_with_loop):
    app = app_with_loop
    server = add_stub_server(app)
    add_stub_connection(server)
    frozen = round_trip(await app.servers.freeze())

    new = Mara()
    new.loop = asyncio.get_running_loop()
    new_server = add_stub_server(new)
    connects = []

    @new.on(events.Connect)
    async def on_connect(event):
        connects.append(event)

    await new.servers.thaw(frozen)
    await asyncio.sleep(0.01)

    assert len(new_server.connections) == 1
    assert connects == []
    await new_server.connections[0].close()


async def test_freeze__unfreezable_connection_can_write_then_closes(app_with_loop):
    app = app_with_loop
    server = add_stub_server(app)
    connection = add_stub_connection(server, UnfreezableConnection(server))
    connection.run()

    @app.on(events.FreezeConnection)
    async def freeze(event):
        assert not event.serialisable
        assert event.state == {}
        event.connection.write("please reconnect")

    frozen = await app.servers.freeze()

    assert frozen["servers"] == {}
    assert connection.written == ["please reconnect"]
    assert not connection.connected
    assert connection not in server.connections


async def test_freeze__handler_can_opt_out_a_connection(app_with_loop):
    app = app_with_loop
    server = add_stub_server(app)
    keep = add_stub_connection(server, StubConnection(server, ident=1))
    drop = add_stub_connection(server, StubConnection(server, ident=2))

    @app.on(events.FreezeConnection)
    async def freeze(event):
        if event.connection is drop:
            raise UnserialisableError("not this one")

    frozen = await app.servers.freeze()

    assert [
        entry["connection"] for entry in frozen["servers"][server.key]["connections"]
    ] == [{"ident": 1}]
    assert keep in server.connections
    assert drop not in server.connections


async def test_freeze__session_not_json_safe__dropped_others_kept(
    app_with_loop, caplog
):
    app = app_with_loop
    server = add_stub_server(app)
    good = add_stub_connection(server, StubConnection(server, ident=1))
    bad = add_stub_connection(server, StubConnection(server, ident=2))
    bad.session.thing = object()

    with caplog.at_level(logging.ERROR):
        frozen = await app.servers.freeze()

    assert [
        entry["connection"] for entry in frozen["servers"][server.key]["connections"]
    ] == [{"ident": 1}]
    assert good in server.connections
    assert bad not in server.connections
    assert "could not be frozen" in caplog.text


async def test_freeze__handler_state_not_json_safe__dropped(app_with_loop):
    app = app_with_loop
    server = add_stub_server(app)
    connection = add_stub_connection(server)

    @app.on(events.FreezeConnection)
    async def freeze(event):
        event.state["thing"] = object()

    frozen = await app.servers.freeze()

    assert frozen["servers"] == {}
    assert connection not in server.connections


async def test_freeze__handlers_filter_by_server(app_with_loop):
    app = app_with_loop
    one = add_stub_server(app, StubServer("one"))
    two = add_stub_server(app, StubServer("two"))
    add_stub_connection(one)
    add_stub_connection(two)

    @one.on(events.FreezeConnection)
    async def freeze_one(event):
        event.state["server"] = "one"

    frozen = await app.servers.freeze()

    assert frozen["servers"][one.key]["connections"][0]["state"] == {"server": "one"}
    assert frozen["servers"][two.key]["connections"][0]["state"] == {}


async def test_thaw__failure_drops_only_that_connection(app_with_loop, caplog):
    app = app_with_loop
    server = add_stub_server(app)
    add_stub_connection(server, StubConnection(server, ident=1))
    add_stub_connection(server, StubConnection(server, ident=2))
    frozen = round_trip(await app.servers.freeze())

    new = Mara()
    new.loop = asyncio.get_running_loop()
    new_server = add_stub_server(new)

    @new.on(events.ThawConnection)
    async def thaw(event):
        if event.connection.ident == 1:
            raise RuntimeError("cannot restore")

    with caplog.at_level(logging.ERROR):
        await new.servers.thaw(frozen)

    assert [connection.ident for connection in new_server.connections] == [2]
    assert "Could not restore" in caplog.text
    await new_server.connections[0].close()


async def test_thaw__server_missing_after_reload_warns(app_with_loop, caplog):
    app = app_with_loop
    server = add_stub_server(app)
    add_stub_connection(server)
    frozen = round_trip(await app.servers.freeze())

    new = Mara()
    with caplog.at_level(logging.WARNING):
        await new.servers.thaw(frozen)

    assert f"Server {server.key} not found after reload" in caplog.text


async def test_thaw__connection_with_socket__server_gets_socket(app_with_loop):
    left, right = socket.socketpair()
    received = []

    class SocketServer(StubServer):
        async def thaw_connection(self, state):
            received.append(state["socket"])
            return await super().thaw_connection(state)

    new = Mara()
    new.loop = asyncio.get_running_loop()
    new_server = add_stub_server(new, SocketServer())
    frozen = {
        "format": 1,
        "servers": {
            new_server.key: {
                "listener": None,
                "connections": [
                    {"connection": {"ident": 1, "socket": "name"}, "state": {}}
                ],
            }
        },
        "sockets": {"name": os.dup(left.fileno())},
    }

    await new.servers.thaw(frozen)

    [sock] = received
    assert isinstance(sock, socket.socket)
    assert sock.fileno() != left.fileno()
    assert sock.getblocking() is False
    await new_server.connections[0].close()
    sock.close()
    left.close()
    right.close()


async def test_thaw__connection_with_socket_fails__socket_closed(app_with_loop):
    received = []

    class BrokenServer(StubServer):
        async def thaw_connection(self, state):
            received.append(state["socket"])
            raise RuntimeError("cannot restore")

    left, right = socket.socketpair()
    new = Mara()
    new.loop = asyncio.get_running_loop()
    new_server = add_stub_server(new, BrokenServer())
    frozen = {
        "servers": {
            new_server.key: {
                "listener": None,
                "connections": [{"connection": {"socket": "name"}, "state": {}}],
            }
        },
        "sockets": {"name": os.dup(left.fileno())},
    }

    await new.servers.thaw(frozen)

    [sock] = received
    assert sock.fileno() == -1
    left.close()
    right.close()
