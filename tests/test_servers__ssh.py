"""
SSH connections keep their session across a restart
"""

from __future__ import annotations

import asyncio
import json

import asyncssh
import asyncssh.channel
import asyncssh.connection
import asyncssh.editor
import asyncssh.encryption
import pytest

from mara import Mara
from mara.exceptions import UnserialisableError
from mara.servers.connections import ssh as ssh_connection
from mara.servers.ssh import SSHServer

from .fixtures.code_hash import assert_code_hash
from .fixtures.constants import TEST_HOST
from .fixtures.restart import make_echo_app, start_server


CHACHA = "chacha20-poly1305@openssh.com"
TIMEOUT = 10


def make_app(host_key) -> tuple[Mara, SSHServer]:
    server = SSHServer(host=TEST_HOST, port=0, host_keys=[host_key])
    return make_echo_app(server), server


async def connect(address, **kwargs):
    return await asyncssh.connect(
        *address,
        username="alice",
        known_hosts=None,
        encryption_algs=[CHACHA],
        compression_algs=None,
        **kwargs,
    )


async def read_until(process, text: str) -> str:
    seen = ""
    while text not in seen:
        seen += await asyncio.wait_for(process.stdout.read(100), TIMEOUT)
    return seen


async def restart(old: Mara, old_server: SSHServer, new: Mara, new_server: SSHServer):
    """
    Freeze the old app, drop its sockets as a process exit would, thaw the new app
    """
    old_connection = old_server.connections[0]
    frozen = json.loads(json.dumps(await old.freeze()))
    transport = old_connection.get_transport()
    old_server.stop()
    transport.abort()

    await new.thaw(frozen)
    new.loop.create_task(new_server.run(new))


@pytest.mark.parametrize("term_type", [None, "xterm"])
async def test_freeze__ssh_session__carries_on_in_new_server(restarted, term_type):
    apps, clients = restarted
    host_key = asyncssh.generate_private_key("ssh-ed25519")
    old, old_server = make_app(host_key)
    apps.append(old)
    address = await start_server(old, old_server)

    client = await connect(address)
    clients.append(client)
    process = await client.create_process(
        term_type=term_type, request_pty=bool(term_type), encoding="utf-8"
    )
    process.stdin.write("one\n")
    await read_until(process, "echo one")
    # Typed, but not yet sent
    process.stdin.write("par")
    await asyncio.sleep(0.2)

    new, new_server = make_app(host_key)
    apps.append(new)
    await restart(old, old_server, new, new_server)

    process.stdin.write("tial\n")
    await read_until(process, "echo partial")
    process.stdin.write("three\n")
    await read_until(process, "echo three")

    [connection] = new_server.connections
    assert connection.thawed
    assert connection.username == "alice"
    assert connection.process.term_type == term_type


async def test_freeze__data_sent_during_restart__not_lost(restarted):
    apps, clients = restarted
    host_key = asyncssh.generate_private_key("ssh-ed25519")
    old, old_server = make_app(host_key)
    apps.append(old)
    address = await start_server(old, old_server)

    client = await connect(address)
    clients.append(client)
    process = await client.create_process(request_pty=False, encoding="utf-8")
    process.stdin.write("one\n")
    await read_until(process, "echo one")
    old_connection = old_server.connections[0]

    frozen = json.loads(json.dumps(await old.freeze()))
    process.stdin.write("sent after freeze\n")
    await asyncio.sleep(0.2)
    transport = old_connection.get_transport()
    old_server.stop()
    transport.abort()

    new, new_server = make_app(host_key)
    apps.append(new)
    await new.thaw(frozen)
    new.loop.create_task(new_server.run(new))

    await read_until(process, "echo sent after freeze")


async def test_freeze__cipher_without_rebuildable_state__unserialisable(restarted):
    apps, clients = restarted
    old, old_server = make_app(asyncssh.generate_private_key("ssh-ed25519"))
    apps.append(old)
    address = await start_server(old, old_server)

    client = await asyncssh.connect(
        *address,
        username="alice",
        known_hosts=None,
        encryption_algs=["aes128-ctr"],
        compression_algs=None,
    )
    clients.append(client)
    process = await client.create_process(request_pty=False, encoding="utf-8")
    process.stdin.write("one\n")
    await read_until(process, "echo one")

    with pytest.raises(UnserialisableError, match="cipher"):
        old_server.connections[0].freeze()


async def test_freeze__compression__unserialisable(restarted):
    apps, clients = restarted
    old, old_server = make_app(asyncssh.generate_private_key("ssh-ed25519"))
    apps.append(old)
    address = await start_server(old, old_server)

    client = await asyncssh.connect(
        *address,
        username="alice",
        known_hosts=None,
        encryption_algs=[CHACHA],
        compression_algs=["zlib@openssh.com"],
    )
    clients.append(client)
    process = await client.create_process(request_pty=False, encoding="utf-8")
    process.stdin.write("one\n")
    await read_until(process, "echo one")

    with pytest.raises(UnserialisableError, match="compression"):
        old_server.connections[0].freeze()


def test_asyncssh_source_unchanged():
    # The restored connection is built by setting what these set, and by repeating
    # what these do
    assert_code_hash(asyncssh.connection.SSHConnection.__init__)
    assert_code_hash(asyncssh.connection.SSHServerConnection.__init__)
    assert_code_hash(asyncssh.connection.SSHConnection.connection_made)
    assert_code_hash(asyncssh.connection.SSHConnection._send_version)
    assert_code_hash(asyncssh.connection.SSHConnection.send_newkeys)
    assert_code_hash(asyncssh.connection.SSHConnection._recv_pkthdr)
    assert_code_hash(asyncssh.connection.SSHConnection._recv_packet)
    assert_code_hash(asyncssh.connection.SSHConnection._send_kexinit)
    assert_code_hash(asyncssh.connection.SSHServerConnection._process_session_open)
    assert_code_hash(asyncssh.channel.SSHChannel.__init__)
    assert_code_hash(asyncssh.channel.SSHChannel._finish_open_request)
    assert_code_hash(asyncssh.channel.SSHChannel._report_response)
    assert_code_hash(asyncssh.channel.SSHServerChannel.__init__)
    assert_code_hash(asyncssh.channel.SSHServerChannel._start_session)
    assert_code_hash(asyncssh.channel.SSHServerChannel._wrap_session)
    assert_code_hash(asyncssh.channel.SSHServerChannel._process_pty_req_request)
    assert_code_hash(asyncssh.editor.SSHLineEditor.__init__)
    assert_code_hash(asyncssh.editor.SSHLineEditorSession.session_started)
    assert_code_hash(asyncssh.encryption.ChachaEncryption)
    assert_code_hash(asyncssh.encryption.get_encryption)


def test_asyncssh_encryption_is_recorded():
    assert asyncssh.connection.get_encryption is ssh_connection.get_recorded_encryption
