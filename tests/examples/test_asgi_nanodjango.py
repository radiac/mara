import urllib.request

import pytest

from examples.asgi_nanodjango import app as nanodjango_app
from tests.fixtures.constants import TEST_HOST, TEST_PORT


# The chat server is added first, so the web app is on the next port
WEB_URL = f"http://{TEST_HOST}:{TEST_PORT + 1}"


@pytest.fixture(autouse=True)
def nanodjango_app_harness(app_harness):
    return app_harness(nanodjango_app)


def get(path: str) -> str:
    with urllib.request.urlopen(WEB_URL + path, timeout=5) as response:
        return response.read().decode()


def test_online__nobody(socket_client_factory):
    assert get("/") == "Nobody is online"


def test_online__lists_chat_users(socket_client_factory):
    alice = socket_client_factory(name="alice")
    assert alice.read() == b"Username: "
    alice.write(b"alice\r\n")
    assert alice.read_line() == b""
    assert alice.read_line() == b"* alice has joined"

    assert get("/") == "Online: alice"


def test_say__reaches_chat_users(socket_client_factory):
    alice = socket_client_factory(name="alice")
    assert alice.read() == b"Username: "
    alice.write(b"alice\r\n")
    assert alice.read_line() == b""
    assert alice.read_line() == b"* alice has joined"

    assert get("/say/hello/") == "Sent to 1 users"
    assert alice.read_line() == b"web says: hello"
