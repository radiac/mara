import asyncio

import aiohttp

from mara import Mara, events
from mara.servers.http import HttpServer

from ..fixtures.constants import TEST_HOST, TEST_PORT


URL = f"http://{TEST_HOST}:{TEST_PORT}/ws"


async def test_disconnect__client_closes__handler_sees_connection_then_removed(
    app_harness,
):
    app = Mara()
    http_server = HttpServer(host=TEST_HOST, port=TEST_PORT)
    websocket = http_server.create_websocket("/ws")
    app.add_server(http_server)
    seen: list[bool] = []

    @app.on(events.Disconnect)
    async def record(event: events.Disconnect):
        seen.append(event.connection in websocket.connections)

    app_harness(app)

    async with aiohttp.ClientSession() as session:
        async with session.ws_connect(URL) as client:
            for _ in range(50):
                if websocket.connections:
                    break
                await asyncio.sleep(0.1)
            assert len(websocket.connections) == 1

    for _ in range(50):
        if not websocket.connections:
            break
        await asyncio.sleep(0.1)
    assert websocket.connections == []
    assert seen == [True]
    assert client.closed
