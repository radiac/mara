"""
SSH server

Wrapper around asyncssh, https://pypi.org/project/asyncssh/
"""

from __future__ import annotations

import asyncio
import time
from pathlib import Path
from typing import Any, Callable, Sequence

from .. import constants
from ..constants import DEFAULT_HOST, DEFAULT_PORT
from .base import AbstractServer
from .connections.ssh import SSHConnection


try:
    import asyncssh
    from asyncssh.connection import SSHServerConnection, SSHServerConnectionOptions
    from asyncssh.encryption import get_encryption
    from asyncssh.process import SSHServerProcess
except ImportError:
    raise ImportError("asyncssh not found - pip install mara[ssh]") from None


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
            **self.get_listen_kwargs(),
            **self.get_ssh_kwargs(),
        )

    def get_ssh_kwargs(self) -> dict[str, Any]:
        """
        Return the arguments for asyncssh which are the same for every connection
        """
        return {
            "server_host_keys": self.host_keys,
            "process_factory": self.handle_connect,
            **self.ssh_kwargs,
        }

    def get_listening_sockets(self):
        if not hasattr(self, "server"):
            return []
        return list(self.server.sockets)

    async def listen_loop(self):
        await self.server.wait_closed()

    def stop(self):
        super().stop()
        if hasattr(self, "server"):
            self.server.close()

    async def handle_connect(self, process: asyncssh.SSHServerProcess):
        connection: SSHConnection = self.connection_class(server=self, process=process)
        await self.connected(connection)
        await self.hold(connection)

    async def hold(self, connection: SSHConnection):
        """
        Keep the session open until the connection is done

        asyncssh ends the session when its handler returns. A connection which is paused
        for a restart stops reading, but the session stays open until the restart
        finishes one way or the other.
        """
        try:
            while True:
                await asyncio.wait([connection.read_task])
                if not connection.paused:
                    break
                await connection.running.wait()
        finally:
            await connection.close()

    async def thaw_connection(self, state: dict[str, Any]) -> SSHConnection:
        """
        Rebuild an SSH connection from its frozen state, by reaching into asyncssh

        asyncssh does the handshake when a client connects, so the rebuilt connection
        starts from the end of it, and the session is started again without telling
        the client.
        """
        loop = asyncio.get_running_loop()
        restored: asyncio.Future[SSHConnection] = loop.create_future()

        async def restored_handler(process: asyncssh.SSHServerProcess):
            connection = self.connection_class(server=self, process=process)
            restored.set_result(connection)
            await connection.running.wait()
            await self.hold(connection)

        options = SSHServerConnectionOptions(
            server_factory=self.server_factory, **self.get_ssh_kwargs()
        )
        ssh_connection = SSHServerConnection(loop, options)
        # The client has already had the version
        setattr(ssh_connection, "_send_version", lambda: None)

        await loop.connect_accepted_socket(lambda: ssh_connection, sock=state["socket"])

        # Nothing can be read until this returns to the loop
        self._restore_ssh_connection(ssh_connection, state["connection"])
        self._restore_session(ssh_connection, state["channel"], restored_handler)
        return await asyncio.wait_for(restored, constants.SHUTDOWN_TIMEOUT)

    def _restore_ssh_connection(
        self, ssh_connection: SSHServerConnection, state: dict[str, Any]
    ):
        """
        Set an asyncssh connection to how it was after the handshake
        """
        cipher = state["cipher"].encode()
        ssh_connection._client_version = state["client_version"].encode()
        ssh_connection._server_version = state["server_version"].encode()
        ssh_connection._session_id = bytes.fromhex(state["session_id"])
        ssh_connection._username = state["username"]
        ssh_connection._enc_alg_cs = ssh_connection._enc_alg_sc = cipher
        ssh_connection._mac_alg_cs = ssh_connection._mac_alg_sc = cipher
        ssh_connection._cmp_alg_cs = ssh_connection._cmp_alg_sc = b"none"

        ssh_connection._send_seq = state["send_seq"]
        ssh_connection._recv_seq = state["recv_seq"]
        ssh_connection._send_enchdrlen = state["send_enchdrlen"]
        ssh_connection._send_blocksize = state["send_blocksize"]
        ssh_connection._recv_blocksize = state["recv_blocksize"]
        ssh_connection._recv_macsize = state["recv_macsize"]
        ssh_connection._send_encryption = get_encryption(
            *self._decode_encryption(state["encryption"]["send"])
        )
        ssh_connection._recv_encryption = get_encryption(
            *self._decode_encryption(state["encryption"]["recv"])
        )

        ssh_connection._kex_complete = True
        ssh_connection._auth_complete = True
        ssh_connection._strict_kex = True
        ssh_connection._recv_handler = ssh_connection._recv_pkthdr
        ssh_connection._extra.update(state["extra"])
        ssh_connection._extensions_to_send.clear()

        # Handshake timers: it is not logging in, but it is not about to rekey either
        ssh_connection._cancel_login_timer()
        ssh_connection._release_startup_slot()
        ssh_connection._set_keepalive_timer()
        if ssh_connection._rekey_seconds:
            ssh_connection._rekey_time = (
                time.monotonic() + ssh_connection._rekey_seconds
            )

        # Whatever the old process read from the client but did not get to process
        unprocessed = bytes.fromhex(state["unprocessed"])
        if unprocessed:
            ssh_connection.data_received(unprocessed)

    @staticmethod
    def _decode_encryption(params: list[Any]) -> list[Any]:
        return [
            bytes.fromhex(param) if isinstance(param, str) else param
            for param in params
        ]

    def _restore_session(
        self,
        ssh_connection: SSHServerConnection,
        state: dict[str, Any],
        process_factory: Callable[[asyncssh.SSHServerProcess], Any],
    ):
        """
        Open the session again, as asyncssh does when a client asks for one
        """
        channel = ssh_connection.create_server_channel(
            state["encoding"],
            state["errors"],
            state["recv_window"],
            state["recv_pktsize"],
        )
        if channel._recv_chan != state["recv_chan"]:
            raise RuntimeError("Could not restore the SSH channel number")
        process = SSHServerProcess(
            process_factory,
            ssh_connection._sftp_factory,
            ssh_connection._sftp_version,
            ssh_connection._allow_scp,
        )
        ssh_connection._open_sessions.add(channel)
        ssh_connection.reserve_send_chan(state["send_chan"])

        channel._send_chan = state["send_chan"]
        channel._send_window = state["send_window"]
        channel._send_pktsize = state["send_pktsize"]
        channel._recv_window = state["recv_window"]
        channel._term_type = state["term_type"]
        channel._term_size = tuple(state["term_size"])
        channel._term_modes = {mode: value for mode, value in state["term_modes"]}
        channel._env = {
            bytes.fromhex(key): bytes.fromhex(value) for key, value in state["env"]
        }
        channel._command = state["command"]

        wrapped_channel, channel._session = channel._wrap_session(process)
        channel._send_state = "open"
        channel._recv_state = "open"
        channel._session.connection_made(wrapped_channel)

        channel._session_started = True
        if state["command"] is not None:
            channel._session.exec_requested(state["command"])
        else:
            channel._session.shell_requested()
        channel._session.session_started()

        editor = getattr(channel._session, "_editor", None)
        if editor and state["editor"]:
            for field, value in state["editor"].items():
                setattr(editor, field, value)

        if state["unread"]:
            process.data_received(state["unread"], None)
        channel.resume_reading()
