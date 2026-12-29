"""
Telnet connections keep their negotiated options across a restart
"""

from __future__ import annotations

import asyncio
import json

import pytest
import telnetlib3
import telnetlib3.server
import telnetlib3.server_base

from mara.exceptions import UnserialisableError
from mara.servers.telnet import TelnetServer

from .fixtures.code_hash import assert_code_hash
from .fixtures.constants import TEST_HOST
from .fixtures.restart import make_echo_app, start_server


async def wait_for_connection(server: TelnetServer):
    for _ in range(300):
        if server.connections:
            return server.connections[0]
        await asyncio.sleep(0.01)
    raise AssertionError("No connection")


async def test_freeze__negotiated_connection__keeps_options(restarted):
    apps, clients = restarted
    old_server = TelnetServer(host=TEST_HOST, port=0, connect_maxwait=1.0)
    old = make_echo_app(old_server)
    apps.append(old)
    host, port = await start_server(old, old_server)

    reader, writer = await telnetlib3.open_connection(
        host, port, term="xterm", cols=100, rows=30, connect_minwait=0.1
    )
    clients.append(writer)
    old_connection = await wait_for_connection(old_server)
    writer.write("one\r\n")
    assert await asyncio.wait_for(reader.readline(), 2) == "echo one\r\n"

    frozen = json.loads(json.dumps(await old.freeze()))
    writer.write("two\r\n")
    # Give a connection which was still reading the chance to take it
    await asyncio.sleep(0.2)
    old_server.stop()
    old_connection.writer.transport.abort()

    new_server = TelnetServer(host=TEST_HOST, port=0, connect_maxwait=1.0)
    new = make_echo_app(new_server)
    apps.append(new)
    await new.thaw(frozen)
    new.loop.create_task(new_server.run(new))

    assert await asyncio.wait_for(reader.readline(), 2) == "echo two\r\n"
    [new_connection] = new_server.connections
    assert new_connection.thawed
    assert new_connection.writer.get_extra_info("TERM") == "xterm"
    assert new_connection.writer.get_extra_info("cols") == 100
    assert new_connection.writer.local_option == old_connection.writer.local_option
    assert new_connection.writer.remote_option == old_connection.writer.remote_option


async def test_freeze__compressed_connection__cannot_be_frozen(restarted):
    apps, clients = restarted
    server = TelnetServer(host=TEST_HOST, port=0, connect_maxwait=1.0)
    app = make_echo_app(server)
    apps.append(app)
    host, port = await start_server(app, server)

    reader, writer = await telnetlib3.open_connection(host, port, connect_minwait=0.1)
    clients.append(writer)
    connection = await wait_for_connection(server)
    connection.writer._protocol._mccp2_compressor = object()

    with pytest.raises(UnserialisableError):
        connection.freeze()


def test_telnetlib3_source_unchanged():
    # Our restored protocol replaces negotiation, and relies on how these work
    assert_code_hash(telnetlib3.server.TelnetServer.begin_negotiation)
    assert_code_hash(telnetlib3.server.TelnetServer.connection_made)
    assert_code_hash(telnetlib3.server_base.BaseServer.begin_negotiation)
    assert_code_hash(telnetlib3.server_base.BaseServer.connection_made)
    assert_code_hash(telnetlib3.server_base.BaseServer.begin_shell)
    assert_code_hash(telnetlib3.server_base.BaseServer._check_negotiation_timer)
