"""
Run the angel with a real child process, and restart it
"""

from __future__ import annotations

import asyncio
import signal
import socket
import sys
import time
from pathlib import Path

import pytest

from mara.angel import Angel
from mara.exceptions import TargetError

from .fixtures.constants import TEST_HOST


SCRIPT = Path(__file__).parent / "fixtures" / "angel_script.py"
TIMEOUT = 15


def get_free_port() -> int:
    with socket.socket() as sock:
        sock.bind((TEST_HOST, 0))
        return sock.getsockname()[1]


class Client:
    def __init__(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
        self.reader = reader
        self.writer = writer

    async def ask(self, text: str) -> str:
        self.writer.write(f"{text}\r\n".encode())
        line = await asyncio.wait_for(self.reader.readline(), TIMEOUT)
        return line.decode().strip()

    def say(self, text: str):
        self.writer.write(f"{text}\r\n".encode())


async def connect(port: int) -> Client:
    deadline = time.monotonic() + TIMEOUT
    while True:
        try:
            reader, writer = await asyncio.open_connection(TEST_HOST, port)
            return Client(reader, writer)
        except OSError:
            if time.monotonic() > deadline:
                raise
            await asyncio.sleep(0.1)


@pytest.fixture
async def angel_running():
    port = get_free_port()
    angel = Angel([sys.executable, str(SCRIPT), str(port)])
    task = asyncio.ensure_future(angel.run())
    clients: list[Client] = []

    async def connect_client() -> Client:
        client = await connect(port)
        clients.append(client)
        return client

    yield angel, task, connect_client

    for client in clients:
        client.writer.close()
    if not task.done():
        angel.stop()
        await asyncio.wait_for(task, TIMEOUT)


async def wait_for_new_pid(client: Client, old_pid: str) -> str:
    deadline = time.monotonic() + TIMEOUT
    while time.monotonic() < deadline:
        pid = await client.ask("pid")
        if pid != old_pid:
            return pid
        await asyncio.sleep(0.2)
    raise AssertionError("Process did not change")


async def wait_for_log(caplog, text: str):
    deadline = time.monotonic() + TIMEOUT
    while text not in caplog.text:
        if time.monotonic() > deadline:
            raise AssertionError(f"Never logged: {text}")
        await asyncio.sleep(0.1)


async def test_restart__keeps_connection_session_and_state(angel_running):
    angel, task, connect_client = angel_running
    client = await connect_client()
    old_pid = await client.ask("pid")
    client.say("name alice")
    assert await client.ask("count") == "1"

    angel.restart()
    new_pid = await wait_for_new_pid(client, old_pid)

    assert new_pid != old_pid
    assert await client.ask("whoami") == "alice"
    assert await client.ask("count") == "2"


async def test_restart__app_asks_for_it__restarts(angel_running):
    angel, task, connect_client = angel_running
    client = await connect_client()
    old_pid = await client.ask("pid")

    client.say("restart")

    assert await wait_for_new_pid(client, old_pid) != old_pid


async def test_restart__new_clients_are_accepted_by_new_process(angel_running):
    angel, task, connect_client = angel_running
    client = await connect_client()
    old_pid = await client.ask("pid")

    angel.restart()
    new_pid = await wait_for_new_pid(client, old_pid)

    other = await connect_client()
    assert await other.ask("pid") == new_pid


async def test_restart__new_process_fails__old_process_carries_on(
    angel_running, monkeypatch, caplog
):
    angel, task, connect_client = angel_running
    monkeypatch.setenv("MARA_TEST_FAIL_THAW", "1")
    client = await connect_client()
    old_pid = await client.ask("pid")
    client.say("name alice")

    angel.restart()
    await wait_for_log(caplog, "carrying on with")

    assert await client.ask("pid") == old_pid
    assert await client.ask("whoami") == "alice"
    assert not task.done()


async def test_crash__restarts_and_keeps_listening(angel_running):
    angel, task, connect_client = angel_running
    client = await connect_client()
    old_pid = await client.ask("pid")

    client.say("crash")
    assert await asyncio.wait_for(client.reader.read(), TIMEOUT) == b""

    other = await connect_client()
    assert await other.ask("pid") != old_pid


async def test_exit__clean_exit_stops_angel(angel_running):
    angel, task, connect_client = angel_running
    client = await connect_client()

    client.say("exit")

    assert await asyncio.wait_for(task, TIMEOUT) == 0


async def test_stop__stops_child_and_angel(angel_running):
    angel, task, connect_client = angel_running
    client = await connect_client()
    await client.ask("pid")

    angel.stop()

    assert await asyncio.wait_for(task, TIMEOUT) == 0
    assert angel.current.process.returncode == 0


async def test_restart__target_gone__old_process_carries_on(angel_running, caplog):
    angel, task, connect_client = angel_running
    client = await connect_client()
    old_pid = await client.ask("pid")

    def check():
        raise TargetError("Cannot find script")

    angel.check = check
    angel.restart()
    await wait_for_log(caplog, "Not restarting")

    assert await client.ask("pid") == old_pid
    assert not task.done()


async def test_run__target_missing__stops_without_starting(caplog):
    def check():
        raise TargetError("Cannot find script")

    angel = Angel([sys.executable, "-c", "pass"], check=check)

    assert await asyncio.wait_for(angel.run(), TIMEOUT) == 2
    assert "Cannot find script" in caplog.text
    assert angel.current is None


async def test_run__child_cannot_find_target__stops_without_restarting():
    angel = Angel([sys.executable, "-c", "import sys; sys.exit(2)"])

    assert await asyncio.wait_for(angel.run(), TIMEOUT) == 2


@pytest.fixture
async def supervised():
    """
    Start a python command which supervises the angel script, and stop it afterwards
    """
    processes: list[asyncio.subprocess.Process] = []

    async def start(*command: str) -> asyncio.subprocess.Process:
        process = await asyncio.create_subprocess_exec(sys.executable, *command)
        processes.append(process)
        return process

    yield start

    for process in processes:
        if process.returncode is None:
            process.kill()
            await process.wait()


@pytest.mark.parametrize(
    "command", [(str(SCRIPT),), ("-m", "mara", "angel", str(SCRIPT))]
)
async def test_angel__started_by_script_or_command__restarts_script(
    supervised, command
):
    port = get_free_port()
    process = await supervised(*command, str(port))
    client = await connect(port)
    old_pid = await client.ask("pid")

    client.say("restart")

    assert await wait_for_new_pid(client, old_pid) != old_pid
    process.send_signal(signal.SIGTERM)
    assert await asyncio.wait_for(process.wait(), TIMEOUT) == 0
