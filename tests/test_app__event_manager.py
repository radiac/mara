from types import SimpleNamespace

from mara import Mara, events


async def test_filter__non_matching_handler_does_not_block_later_handlers():
    app = Mara()
    server = SimpleNamespace(name="server")
    other = SimpleNamespace(name="other")
    called = []

    async def for_other(event):
        called.append("other")

    async def for_server(event):
        called.append("server")

    async def for_all(event):
        called.append("all")

    # The non-matching filtered handler is registered first
    app.on(events.Connect, for_other, server=other)
    app.on(events.Connect, for_server, server=server)
    app.on(events.Connect, for_all)

    await app.events.trigger(events.Connect(SimpleNamespace(server=server)))

    assert called == ["server", "all"]
