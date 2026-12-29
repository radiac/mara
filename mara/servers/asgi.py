"""
ASGI server

Wrapper around uvicorn, https://pypi.org/project/uvicorn/
"""

from __future__ import annotations

import contextlib
from typing import Any, Callable, Iterator

from ..constants import DEFAULT_HOST, DEFAULT_PORT
from ..status import Status
from .base import AbstractServer


try:
    import uvicorn
except ImportError:
    raise ImportError("uvicorn not found - pip install mara[asgi]") from None


#: Key in the ASGI scope which holds the :class:`~mara.app.app.Mara` instance
SCOPE_KEY = "mara"


class UvicornServer(uvicorn.Server):
    """
    uvicorn.Server subclass which doesn't hijack SIGINT and SIGTERM
    """

    @contextlib.contextmanager
    def capture_signals(self) -> Iterator[None]:
        yield


class AsgiServer(AbstractServer):
    """
    Serve an ASGI application

    The ASGI application owns its connections - Mara does not see them, so doesn't
    get any events.

    The running :class:`~mara.app.app.Mara` instance is added to the ASGI scope under
    ``"mara"``, so the application can reach the state shared with the rest of the
    process. In Django that is ``request.scope["mara"]``.

    Arguments:
        asgi_app (Callable): The ASGI application to serve
        host (str): Host to listen on
        port (int): Port to listen on
        **uvicorn_kwargs: Passed to ``uvicorn.Config``
    """

    asgi_app: Callable
    host: str
    port: int
    uvicorn_kwargs: dict[str, Any]
    server: UvicornServer

    def __init__(
        self,
        asgi_app: Callable,
        host: str = DEFAULT_HOST,
        port: int = DEFAULT_PORT,
        **uvicorn_kwargs: Any,
    ):
        if "app" in uvicorn_kwargs:
            raise ValueError("Cannot specify app for AsgiServer, use asgi_app")

        self.asgi_app = asgi_app
        self.host = host
        self.port = port
        self.uvicorn_kwargs = uvicorn_kwargs
        super().__init__()

    def __str__(self):
        return f"ASGI {self.host}:{self.port}"

    async def __call__(self, scope, receive, send):
        """
        ASGI wrapper which adds Mara to the scope before calling the application
        """
        scope[SCOPE_KEY] = self.app
        await self.asgi_app(scope, receive, send)

    async def create(self):
        await super().create()
        config = uvicorn.Config(
            self, host=self.host, port=self.port, **self.uvicorn_kwargs
        )
        self.server = UvicornServer(config)

    async def listen_loop(self):
        sockets = [self.listener] if self.listener is not None else None
        await self.server.serve(sockets=sockets)

    def get_listening_sockets(self):
        if not hasattr(self, "server"):
            return []
        return [sock for listener in self.server.servers for sock in listener.sockets]

    def stop(self):
        super().stop()
        if hasattr(self, "server"):
            self.server.should_exit = True

    @property
    def status(self) -> Status:
        status = super().status

        # The server is only running once uvicorn is accepting connections
        if status == Status.RUNNING and not (
            hasattr(self, "server") and self.server.started
        ):
            return Status.STARTING

        return status
