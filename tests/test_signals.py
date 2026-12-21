"""
Test signal handling and shutdown - these run Mara in the main thread, and send the
test process real signals
"""

import asyncio
import os
import signal
import threading
import time

import aiohttp
import pytest

from mara import Mara, constants, events
from mara.servers.base import AbstractServer
from mara.servers.http import HttpServer
from mara.servers.socket import TextServer
from mara.status import Status

from .fixtures.constants import TEST_HOST, TEST_PORT


class StubbornServer(AbstractServer):
    """
    Server which doesn't stop when asked to
    """

    async def listen_loop(self):
        await asyncio.sleep(3600)


class BrokenStopServer(StubbornServer):
    """
    Server which raises when asked to stop, such as one which failed to start
    """

    def stop(self):
        raise RuntimeError("cannot stop")


def send_after_start(app: Mara, *sigs: signal.Signals, gap: float = 0.05):
    """
    Send signals to this process once the app has started
    """

    @app.on(events.PostStart)
    async def send(event):
        loop = asyncio.get_running_loop()
        for i, sig in enumerate(sigs):
            loop.call_later(gap * (i + 1), os.kill, os.getpid(), sig)


@pytest.mark.parametrize("sig", [signal.SIGINT, signal.SIGTERM])
def test_signal__stops_app(sig):
    app = Mara()
    send_after_start(app, sig)

    app.run()

    assert app.status == Status.STOPPED
    assert app.loop is None


@pytest.mark.parametrize("sig", [signal.SIGINT, signal.SIGTERM])
def test_signal__restores_previous_handlers(sig):
    original = signal.getsignal(sig)
    app = Mara()
    send_after_start(app, sig)

    app.run()

    assert signal.getsignal(sig) == original


def test_signal__cancels_running_tasks():
    app = Mara()
    tasks = []

    @app.on(events.PostStart)
    async def start(event):
        tasks.append(app.create_task(asyncio.sleep(3600)))

    send_after_start(app, signal.SIGINT)

    app.run()

    assert tasks[0].cancelled()


def test_signal__stops_servers(monkeypatch):
    monkeypatch.setattr(constants, "SHUTDOWN_TIMEOUT", 0.1)
    app = Mara()
    server = app.add_server(StubbornServer())
    send_after_start(app, signal.SIGINT)

    app.run()

    assert server.status == Status.STOPPING


def test_signal__second_signal_skips_wait(monkeypatch):
    monkeypatch.setattr(constants, "SHUTDOWN_TIMEOUT", 30)
    app = Mara()
    app.add_server(StubbornServer())
    send_after_start(app, signal.SIGINT, signal.SIGINT)

    start = time.monotonic()
    app.run()

    assert time.monotonic() - start < 10
    assert app.status == Status.STOPPED


def test_stop__waits_for_shutdown_timeout_then_cancels_servers(monkeypatch):
    monkeypatch.setattr(constants, "SHUTDOWN_TIMEOUT", 0.3)
    app = Mara()
    app.add_server(StubbornServer())

    @app.on(events.PostStart)
    async def stop(event):
        asyncio.get_running_loop().call_later(0.05, app.stop)

    start = time.monotonic()
    app.run()
    elapsed = time.monotonic() - start

    assert 0.3 <= elapsed < 10
    assert app.status == Status.STOPPED


def test_signal__server_stop_fails__app_still_stops(monkeypatch):
    monkeypatch.setattr(constants, "SHUTDOWN_TIMEOUT", 0.1)
    app = Mara()
    app.add_server(BrokenStopServer())
    send_after_start(app, signal.SIGINT)

    app.run()

    assert app.status == Status.STOPPED


def run_with_open_connection(app: Mara, request: bytes = b"") -> float:
    """
    Run the app, connect to the test port once it is listening, then stop the app
    while the connection is still open. Returns how long the app took to stop.
    """

    # Keep a reference, or the client connection is closed when it is garbage collected
    clients = []

    @app.on(events.ListenStart)
    async def connect(event):
        reader, writer = await asyncio.open_connection(TEST_HOST, TEST_PORT)
        clients.append((reader, writer))
        if request:
            writer.write(request)
            await reader.read(1024)

        # Stop once the handler has returned and the server is serving
        asyncio.get_running_loop().call_later(0.2, app.stop)

    start = time.monotonic()
    app.run()
    return time.monotonic() - start


def test_stop__socket_server_with_open_connection__stops_cleanly(monkeypatch):
    monkeypatch.setattr(constants, "SHUTDOWN_TIMEOUT", 30)
    app = Mara()
    server = app.add_server(TextServer(host=TEST_HOST, port=TEST_PORT))
    stopped = []

    @app.on(events.ListenStop)
    async def listen_stop(event):
        stopped.append(event.server)

    elapsed = run_with_open_connection(app)

    assert elapsed < 10
    assert server.status == Status.STOPPED
    assert stopped == [server]
    assert server.connections == []


def test_stop__http_server_with_keep_alive_connection__stops_cleanly(monkeypatch):
    monkeypatch.setattr(constants, "SHUTDOWN_TIMEOUT", 30)
    app = Mara()
    server = app.add_server(HttpServer(host=TEST_HOST, port=TEST_PORT))

    elapsed = run_with_open_connection(
        app, b"GET / HTTP/1.1\r\nHost: localhost\r\n\r\n"
    )

    assert elapsed < 10
    assert server.status == Status.STOPPED


def test_stop__http_server_with_websocket_connection__closes_websocket():
    app = Mara()
    http_server = app.add_server(HttpServer(host=TEST_HOST, port=TEST_PORT))
    websocket = http_server.create_websocket("/ws")
    received = []

    @app.on(events.ListenStart, server=http_server)
    async def connect(event):
        try:
            session = aiohttp.ClientSession()
            client = await session.ws_connect(f"http://{TEST_HOST}:{TEST_PORT}/ws")

            async def read_until_closed():
                message = await client.receive()
                received.append(message.type)

            app.create_task(read_until_closed())
        finally:
            # Stop once the handler has returned and the connection is registered
            asyncio.get_running_loop().call_later(0.2, app.stop)

    start = time.monotonic()
    app.run()

    assert time.monotonic() - start < 10
    assert websocket.connections == []
    assert received == [aiohttp.WSMsgType.CLOSE]


@pytest.mark.parametrize("phase", [events.PreStart, events.PostStart])
def test_signal__during_startup__stops_cleanly(monkeypatch, phase):
    monkeypatch.setattr(constants, "SHUTDOWN_TIMEOUT", 0.1)
    app = Mara()
    server = app.add_server(StubbornServer())

    @app.on(phase)
    async def interrupt(event):
        os.kill(os.getpid(), signal.SIGINT)
        await asyncio.sleep(0.1)

    app.run()

    assert app.status == Status.STOPPED
    if phase is events.PreStart:
        # Stopped before anything was launched
        assert server.status == Status.IDLE


def test_run__clears_server_tasks(monkeypatch):
    monkeypatch.setattr(constants, "SHUTDOWN_TIMEOUT", 0.1)
    app = Mara()
    server = app.add_server(StubbornServer())
    tasks = []

    @app.on(events.PostStart)
    async def record(event):
        tasks.append(server.task)

    send_after_start(app, signal.SIGINT)

    app.run()

    assert tasks[0] is not None
    assert server.task is None


def test_run__twice__runs_servers_again(monkeypatch):
    monkeypatch.setattr(constants, "SHUTDOWN_TIMEOUT", 0.1)
    app = Mara()
    launched = []

    @app.on(events.ListenStart)
    async def listen_start(event):
        launched.append(event.server)

    server = app.add_server(StubbornServer())
    send_after_start(app, signal.SIGINT)

    app.run()
    app.run()

    assert launched == [server, server]
    assert app.status == Status.STOPPED


def test_add_server__during_prestart__launched_once(monkeypatch):
    monkeypatch.setattr(constants, "SHUTDOWN_TIMEOUT", 0.1)
    app = Mara()
    launched = []

    class CountingServer(StubbornServer):
        async def run(self, app):
            launched.append(self)
            await super().run(app)

    @app.on(events.PreStart)
    async def add(event):
        app.add_server(CountingServer())

    send_after_start(app, signal.SIGINT)

    app.run()

    assert len(launched) == 1


def test_run__from_running_loop__raises():
    app = Mara()

    async def run_in_loop():
        app.run()

    with pytest.raises(RuntimeError, match="running event loop"):
        asyncio.run(run_in_loop())


def test_run__clears_current_event_loop():
    app = Mara()
    send_after_start(app, signal.SIGINT)

    app.run()

    # The closed loop must not be left behind as the thread's current loop
    with pytest.raises(RuntimeError):
        asyncio.get_event_loop()


def test_run__waits_for_thread_pool(monkeypatch):
    monkeypatch.setattr(constants, "SHUTDOWN_TIMEOUT", 0.2)
    app = Mara()
    release = threading.Event()
    done = []

    @app.on(events.PostStart)
    async def start(event):
        def work():
            release.wait(0.1)
            done.append(True)

        asyncio.get_running_loop().run_in_executor(None, work)
        asyncio.get_running_loop().call_later(0.02, app.stop)

    app.run()

    assert done == [True]


def test_run__stuck_thread_pool__gives_up(monkeypatch):
    monkeypatch.setattr(constants, "SHUTDOWN_TIMEOUT", 0.2)
    app = Mara()
    release = threading.Event()

    @app.on(events.PostStart)
    async def start(event):
        asyncio.get_running_loop().run_in_executor(None, release.wait, 30)
        asyncio.get_running_loop().call_later(0.02, app.stop)

    began = time.monotonic()
    try:
        app.run()
    finally:
        release.set()

    assert time.monotonic() - began < 10
    assert app.status == Status.STOPPED
