import signal
import urllib.request

import pytest
import uvicorn

from mara import Mara
from mara.servers.asgi import AsgiServer, UvicornServer

from ..fixtures.constants import TEST_HOST, TEST_PORT


URL = f"http://{TEST_HOST}:{TEST_PORT}/"


async def hello_app(scope, receive, send):
    """
    Minimal ASGI app which records the scope it was called with
    """
    hello_app.scopes.append(scope)
    await send(
        {
            "type": "http.response.start",
            "status": 200,
            "headers": [(b"content-type", b"text/plain")],
        }
    )
    await send({"type": "http.response.body", "body": b"hello"})


hello_app.scopes = []


@pytest.fixture
def asgi_app(app_harness):
    hello_app.scopes.clear()
    app = Mara()
    app.add_server(AsgiServer(hello_app, lifespan="off", log_level="warning"))
    app_harness(app)
    return app


def get(url: str = URL) -> bytes:
    with urllib.request.urlopen(url, timeout=5) as response:
        return response.read()


def test_server__app_not_allowed_in_uvicorn_kwargs():
    with pytest.raises(ValueError):
        AsgiServer(hello_app, app=hello_app)


def test_server__serves_asgi_app(asgi_app):
    assert get() == b"hello"


def test_server__adds_mara_to_scope(asgi_app):
    get()
    assert hello_app.scopes[0]["mara"] is asgi_app


def test_server__has_no_connections(asgi_app):
    get()
    assert asgi_app.servers[0].connections == []


def test_server__does_not_capture_signals():
    original = {sig: signal.getsignal(sig) for sig in (signal.SIGINT, signal.SIGTERM)}
    server = UvicornServer(uvicorn.Config(hello_app))
    with server.capture_signals():
        for sig, handler in original.items():
            assert signal.getsignal(sig) is handler
