import asyncio
import json

import pytest

from mara import Mara, events
from mara.exceptions import ThawError
from mara.timers import PeriodicTimer

from .fixtures.stubs import (
    StubConnection,
    add_stub_connection,
    add_stub_server,
)


def round_trip(frozen: dict) -> dict:
    return json.loads(json.dumps(frozen))


async def poll(timer):
    pass


async def test_freeze__state_round_trip(app_with_loop):
    app = app_with_loop
    app.state.score = 5

    @app.on(events.FreezeApp)
    async def freeze(event):
        event.state["extra"] = "added on freeze"

    frozen = round_trip(await app.freeze())
    assert frozen["state"] == {"score": 5, "extra": "added on freeze"}

    new = Mara()
    seen = []

    @new.on(events.ThawApp)
    async def thaw(event):
        seen.append((dict(event.state), new.state.score))

    await new.thaw(frozen)

    assert new.state.score == 5
    assert new.state.extra == "added on freeze"
    assert seen == [({"score": 5, "extra": "added on freeze"}, 5)]


async def test_freeze__app_state_frozen_after_connections(app_with_loop):
    app = app_with_loop
    server = add_stub_server(app)
    add_stub_connection(server)

    @app.on(events.FreezeConnection)
    async def freeze_connection(event):
        app.state.connections_seen = 1

    frozen = await app.freeze()

    assert frozen["state"] == {"connections_seen": 1}


async def test_thaw__handler_can_migrate_state(app_with_loop):
    app = app_with_loop
    app.state.old_name = "x"
    frozen = round_trip(await app.freeze())

    new = Mara()

    @new.on(events.ThawApp)
    async def migrate(event):
        new.state.new_name = new.state.pop("old_name")

    await new.thaw(frozen)
    assert new.state == {"new_name": "x"}


async def test_thaw__unknown_format__thaw_error(app_with_loop):
    frozen = round_trip(await app_with_loop.freeze())
    frozen["format"] = 999
    with pytest.raises(ThawError):
        await Mara().thaw(frozen)


async def test_freeze_and_thaw__restores_timers_and_connections(app_with_loop):
    app = app_with_loop
    timer = PeriodicTimer(every=60)
    timer(poll)
    timer.last_due = 123.5
    app.timers.append(timer)
    server = add_stub_server(app)
    add_stub_connection(server, StubConnection(server, ident=7))

    frozen = round_trip(await app.freeze())

    new = Mara()
    new.loop = asyncio.get_running_loop()
    new_timer = PeriodicTimer(every=60)
    new_timer(poll)
    new.timers.append(new_timer)
    new_server = add_stub_server(new)
    await new.thaw(frozen)

    assert new_timer.last_due == 123.5
    assert [connection.ident for connection in new_server.connections] == [7]
    await new_server.connections[0].close()
