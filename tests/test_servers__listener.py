"""
Servers listen on a socket they are given, and can pass theirs on
"""

from __future__ import annotations

import asyncio
import socket
import urllib.request

import asyncssh
import pytest

from mara import Mara
from mara.servers.asgi import AsgiServer
from mara.servers.http import HttpServer
from mara.servers.socket import SocketServer, TextServer
from mara.servers.ssh import SSHServer
from mara.servers.telnet import TelnetServer

from .fixtures.constants import TEST_HOST


async def hello_app(scope, receive, send):
    await send(
        {
            "type": "http.response.start",
            "status": 200,
            "headers": [(b"content-type", b"text/plain")],
        }
    )
    await send({"type": "http.response.body", "body": b"hello"})


def make_ssh_server() -> SSHServer:
    return SSHServer(host_keys=[asyncssh.generate_private_key("ssh-ed25519")])


def make_asgi_server() -> AsgiServer:
    return AsgiServer(hello_app, lifespan="off", log_level="warning")


@pytest.fixture
def listener():
    sock = socket.socket()
    sock.bind((TEST_HOST, 0))
    sock.listen()
    sock.setblocking(False)
    yield sock
    sock.close()


@pytest.fixture(
    params=[SocketServer, TextServer, TelnetServer, HttpServer, make_ssh_server]
)
def server_factory(request):
    return request.param


async def start(server, app: Mara):
    app.loop = asyncio.get_running_loop()
    app.servers.append(server)
    task = app.loop.create_task(server.run(app))
    for _ in range(300):
        if server.get_listening_sockets():
            return task
        await asyncio.sleep(0.01)
    raise AssertionError("Server did not start")


async def stop(server, task):
    server.stop()
    await asyncio.wait([task], timeout=2)


async def test_listener__asyncio_servers__listen_on_given_socket(
    server_factory, listener
):
    server = server_factory()
    server.listener = listener
    task = await start(server, Mara())
    try:
        [sock] = server.get_listening_sockets()
        assert sock.getsockname() == listener.getsockname()

        # Connectable on the given port
        _, writer = await asyncio.open_connection(*listener.getsockname()[:2])
        writer.close()
    finally:
        await stop(server, task)


async def test_listener__asgi__serves_on_given_socket(listener):
    server = make_asgi_server()
    server.listener = listener
    task = await start(server, Mara())
    try:
        host, port = listener.getsockname()[:2]
        for _ in range(100):
            if server.server.started:
                break
            await asyncio.sleep(0.01)
        body = await asyncio.get_running_loop().run_in_executor(
            None, lambda: urllib.request.urlopen(f"http://{host}:{port}/").read()
        )
        assert body == b"hello"
    finally:
        await stop(server, task)


async def test_freeze_listener__returns_duplicate_of_bound_socket():
    server = TextServer(host=TEST_HOST, port=0)
    task = await start(server, Mara())
    try:
        [sock] = server.get_listening_sockets()
        duplicate = server.freeze_listener()

        assert duplicate != sock.fileno()
        with socket.socket(fileno=duplicate) as copy:
            assert copy.getsockname() == sock.getsockname()
    finally:
        await stop(server, task)


def test_freeze_listener__not_listening__returns_none():
    assert TextServer(host=TEST_HOST, port=0).freeze_listener() is None


def test_get_listen_kwargs__without_listener__uses_host_and_port():
    server = TextServer(host=TEST_HOST, port=1234)

    assert server.get_listen_kwargs() == {"host": TEST_HOST, "port": 1234}


def test_get_listen_kwargs__with_listener__uses_socket(listener):
    server = TextServer(host=TEST_HOST, port=1234)
    server.listener = listener

    assert server.get_listen_kwargs() == {"sock": listener}
