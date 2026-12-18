"""
SSH server

Wrapper around asyncssh, https://pypi.org/project/asyncssh/
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any, Callable, Sequence


try:
    import asyncssh
except ImportError:
    raise ImportError("asyncssh not found - pip install mara[ssh]") from None

from ..constants import DEFAULT_HOST, DEFAULT_PORT
from .base import AbstractServer
from .connections.ssh import SSHConnection


class AsyncSSHServerNoAuth(asyncssh.SSHServer):
    """
    asyncssh.SSHServer subclass which lets any client connect without authenticating
    """

    def begin_auth(self, username: str) -> bool:
        return False


class SSHServer(AbstractServer):
    """
    Accept connections over SSH, reading and writing text ``str``

    Leave both ``auth`` and ``server_factory`` blank for no SSH-level authentication.

    Arguments:
        host (str): Host to listen on
        port (int): Port to listen on
        host_keys (list): Host keys, as private key file paths or ``asyncssh.SSHKey``
            objects. Required
        auth (bool): Use to pick a default ``server_factory`` - if ``False`` any client
            can connect. If ``True`` pass ``authorized_client_keys`` for public key
            auth. Cannot use with ``server_factory``.
        server_factory (Callable): Returns an ``asyncssh.SSHServer`` instance. Cannot
            use with ``auth``.
        **ssh_kwargs: Passed to ``asyncssh.create_server``, for example
            ``authorized_client_keys``
    """

    connection_class: type[SSHConnection] = SSHConnection
    server: asyncssh.SSHAcceptor

    def __init__(
        self,
        host: str = DEFAULT_HOST,
        port: int = DEFAULT_PORT,
        host_keys: Sequence[str | Path | asyncssh.SSHKey] | None = None,
        auth: bool | None = None,
        server_factory: Callable[[], asyncssh.SSHServer] | None = None,
        **ssh_kwargs: Any,
    ):
        if not host_keys:
            raise ValueError("SSHServer requires at least one host key")
        for reserved in ("process_factory", "server_host_keys"):
            if reserved in ssh_kwargs:
                raise ValueError(f"Cannot specify {reserved} for SSHServer")
        if auth is not None and server_factory is not None:
            raise ValueError("Specify auth or server_factory for SSHServer, not both")

        if server_factory is None:
            if auth:
                if "authorized_client_keys" not in ssh_kwargs:
                    raise ValueError(
                        "SSHServer with auth=True requires authorized_client_keys"
                    )
                server_factory = asyncssh.SSHServer
            else:
                server_factory = AsyncSSHServerNoAuth

        self.host = host
        self.port = port
        self.host_keys = [
            str(key) if isinstance(key, Path) else key for key in host_keys
        ]
        self.server_factory = server_factory
        self.ssh_kwargs = ssh_kwargs
        self.ssh_kwargs.setdefault("encoding", "utf-8")

        super().__init__()

    def __str__(self):
        return f"SSH {self.host}:{self.port}"

    async def create(self):
        await super().create()

        self.server = await asyncssh.create_server(
            self.server_factory,
            host=self.host,
            port=self.port,
            server_host_keys=self.host_keys,
            process_factory=self.handle_connect,
            **self.ssh_kwargs,
        )

    async def listen_loop(self):
        await self.server.wait_closed()

    def stop(self):
        super().stop()
        self.server.close()

    async def handle_connect(self, process: asyncssh.SSHServerProcess):
        connection: SSHConnection = self.connection_class(server=self, process=process)
        await self.connected(connection)

        # asyncssh ends the session when this handler returns, so hold it open
        try:
            await asyncio.wait([connection.read_task])
        finally:
            await connection.close()
