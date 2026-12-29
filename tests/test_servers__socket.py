"""
Socket servers keep their connections and listening socket across a restart
"""

from __future__ import annotations

import asyncio
import json
import os

from mara.servers.socket import TextServer

from .fixtures.constants import TEST_HOST
from .fixtures.restart import make_echo_app, start_server


async def test_freeze__text_connection__carries_on_in_new_server(restarted):
    apps, clients = restarted
    old_server = TextServer(host=TEST_HOST, port=0)
    old = make_echo_app(old_server)
    apps.append(old)
    host, port = await start_server(old, old_server)

    reader, writer = await asyncio.open_connection(host, port)
    clients.append(writer)
    writer.write(b"one\r\n")
    assert await asyncio.wait_for(reader.readline(), 2) == b"echo one\r\n"
    [old_connection] = old_server.connections

    frozen = json.loads(json.dumps(await old.freeze()))
    assert old_connection.paused

    # Sent after the old connection stopped reading, so the new one must pick it up
    writer.write(b"two\r\n")
    # Give a connection which was still reading the chance to take it
    await asyncio.sleep(0.2)
    old_server.stop()
    old_connection.writer.transport.abort()

    new_server = TextServer(host=TEST_HOST, port=0)
    new = make_echo_app(new_server)
    apps.append(new)
    assert new_server.key == old_server.key

    await new.thaw(frozen)
    new.loop.create_task(new_server.run(new))

    assert await asyncio.wait_for(reader.readline(), 2) == b"echo two\r\n"
    writer.write(b"three\r\n")
    assert await asyncio.wait_for(reader.readline(), 2) == b"echo three\r\n"

    # The listening socket was passed on too
    assert new_server.get_listening_sockets()[0].getsockname()[:2] == (host, port)
    other_reader, other_writer = await asyncio.open_connection(host, port)
    clients.append(other_writer)
    other_writer.write(b"new\r\n")
    assert await asyncio.wait_for(other_reader.readline(), 2) == b"echo new\r\n"


async def test_freeze__buffered_data__passed_on(restarted):
    apps, clients = restarted
    old_server = TextServer(host=TEST_HOST, port=0)
    old = make_echo_app(old_server)
    apps.append(old)
    host, port = await start_server(old, old_server)

    reader, writer = await asyncio.open_connection(host, port)
    clients.append(writer)
    writer.write(b"one\r\n")
    assert await asyncio.wait_for(reader.readline(), 2) == b"echo one\r\n"
    [old_connection] = old_server.connections

    # Data the stream has read but nothing has handled yet
    old_connection.paused = True
    old_connection.reader.feed_data(b"unhandled\r\n")
    old_state = old_connection.freeze()

    os.close(old_state["socket"])
    assert bytes.fromhex(old_state["buffer"]) == b"unhandled\r\n"
