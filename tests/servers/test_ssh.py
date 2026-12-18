import asyncio

import asyncssh
import pytest

from mara import Mara, events
from mara.servers.ssh import AsyncSSHServerNoAuth, SSHServer

from ..fixtures.constants import TEST_HOST, TEST_PORT


TIMEOUT = 5
USERNAME = "alice"


@pytest.fixture
def ssh_app(app_harness):
    app = Mara()
    server = SSHServer(host_keys=[asyncssh.generate_private_key("ssh-ed25519")])
    app.add_server(server)

    @app.on(events.Connect)
    async def greet(event: events.Connect):
        event.connection.write(f"Hello {event.connection.username}")

    @app.on(events.Receive)
    async def echo(event: events.Receive):
        event.connection.write(f"You said: {event.data}")

    app_harness(app)
    return app


async def connect(**kwargs):
    return await asyncssh.connect(
        TEST_HOST, TEST_PORT, username=USERNAME, known_hosts=None, **kwargs
    )


def test_server__requires_host_key():
    with pytest.raises(ValueError):
        SSHServer()


def test_server__auth_and_server_factory_conflict():
    key = asyncssh.generate_private_key("ssh-ed25519")
    with pytest.raises(ValueError):
        SSHServer(host_keys=[key], auth=False, server_factory=asyncssh.SSHServer)
    with pytest.raises(ValueError):
        SSHServer(host_keys=[key], auth=True, server_factory=asyncssh.SSHServer)


def test_server__auth_requires_authorized_client_keys():
    key = asyncssh.generate_private_key("ssh-ed25519")
    with pytest.raises(ValueError):
        SSHServer(host_keys=[key], auth=True)


def test_server__defaults_to_no_auth():
    key = asyncssh.generate_private_key("ssh-ed25519")
    assert SSHServer(host_keys=[key]).server_factory is AsyncSSHServerNoAuth
    assert SSHServer(host_keys=[key], auth=False).server_factory is AsyncSSHServerNoAuth


def test_server__auth_uses_bare_asyncssh_server():
    key = asyncssh.generate_private_key("ssh-ed25519")
    server = SSHServer(host_keys=[key], auth=True, authorized_client_keys=[key])
    assert server.server_factory is asyncssh.SSHServer


def test_server__custom_server_factory():
    key = asyncssh.generate_private_key("ssh-ed25519")

    def factory():
        return asyncssh.SSHServer()

    assert SSHServer(host_keys=[key], server_factory=factory).server_factory is factory


async def test_auth__rejects_unknown_key(app_harness):
    server_key = asyncssh.generate_private_key("ssh-ed25519")
    allowed = asyncssh.generate_private_key("ssh-ed25519")
    other = asyncssh.generate_private_key("ssh-ed25519")

    app = Mara()
    app.add_server(
        SSHServer(
            host_keys=[server_key],
            auth=True,
            authorized_client_keys=asyncssh.import_authorized_keys(
                allowed.export_public_key().decode()
            ),
        )
    )
    app_harness(app)

    async with await connect(client_keys=[allowed]):
        pass

    with pytest.raises(asyncssh.PermissionDenied):
        await connect(client_keys=[other], agent_path=None)


async def test_connect__greeted_by_username_and_echoed(ssh_app):
    async with await connect() as client:
        process = await client.create_process(encoding="utf-8")
        assert await asyncio.wait_for(process.stdout.readline(), TIMEOUT) == (
            f"Hello {USERNAME}\n"
        )

        process.stdin.write("hello\n")
        assert await asyncio.wait_for(process.stdout.readline(), TIMEOUT) == (
            "You said: hello\n"
        )


async def test_connect__pty(ssh_app):
    async with await connect() as client:
        process = await client.create_process(encoding="utf-8", term_type="xterm")
        assert await asyncio.wait_for(process.stdout.readline(), TIMEOUT) == (
            f"Hello {USERNAME}\r\n"
        )


async def test_disconnect__connection_removed(ssh_app):
    server = ssh_app.servers[0]
    async with await connect() as client:
        process = await client.create_process(encoding="utf-8")
        await asyncio.wait_for(process.stdout.readline(), TIMEOUT)
        assert len(server.connections) == 1

    for _ in range(50):
        if not server.connections:
            break
        await asyncio.sleep(0.1)
    assert server.connections == []


async def test_close__ends_session(ssh_app):
    server = ssh_app.servers[0]
    async with await connect() as client:
        process = await client.create_process(encoding="utf-8")
        await asyncio.wait_for(process.stdout.readline(), TIMEOUT)

        connection = server.connections[0]
        fut = asyncio.run_coroutine_threadsafe(connection.close(), ssh_app.loop)
        await asyncio.wrap_future(fut)

        await asyncio.wait_for(process.wait_closed(), TIMEOUT)


async def test_write__after_disconnect_does_not_fail(ssh_app):
    server = ssh_app.servers[0]
    async with await connect() as client:
        process = await client.create_process(encoding="utf-8")
        await asyncio.wait_for(process.stdout.readline(), TIMEOUT)
        connection = server.connections[0]
        # Drop the client, then write before the server has noticed
        client.close()
        await asyncio.sleep(0)
        ssh_app.loop.call_soon_threadsafe(connection.write, "too late")

    await asyncio.sleep(0.5)
    assert connection.connected is False


async def test_disconnect__handler_sees_connection_then_removed(app_harness):
    app = Mara()
    server = SSHServer(host_keys=[asyncssh.generate_private_key("ssh-ed25519")])
    app.add_server(server)
    seen: list[bool] = []

    @app.on(events.Connect)
    async def greet(event: events.Connect):
        event.connection.write("hi")

    @app.on(events.Disconnect)
    async def record(event: events.Disconnect):
        seen.append(event.connection in server.connections)

    app_harness(app)

    async with await connect() as client:
        process = await client.create_process(encoding="utf-8")
        await asyncio.wait_for(process.stdout.readline(), TIMEOUT)

    for _ in range(50):
        if not server.connections:
            break
        await asyncio.sleep(0.1)
    assert server.connections == []
    assert seen == [True]


async def test_close__from_handler_fires_disconnect_once(app_harness):
    app = Mara()
    server = SSHServer(host_keys=[asyncssh.generate_private_key("ssh-ed25519")])
    app.add_server(server)
    disconnects: list[object] = []

    @app.on(events.Connect)
    async def greet(event: events.Connect):
        event.connection.write("hi")

    @app.on(events.Receive)
    async def kick(event: events.Receive):
        await event.connection.close()

    @app.on(events.Disconnect)
    async def record(event: events.Disconnect):
        disconnects.append(event.connection)

    app_harness(app)

    async with await connect() as client:
        process = await client.create_process(encoding="utf-8")
        await asyncio.wait_for(process.stdout.readline(), TIMEOUT)
        process.stdin.write("bye\n")
        await asyncio.wait_for(process.wait_closed(), TIMEOUT)

    await asyncio.sleep(0.3)
    assert len(disconnects) == 1
    assert server.connections == []
