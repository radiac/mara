from __future__ import annotations

import asyncio
import os
from typing import TYPE_CHECKING, Any

from ...exceptions import UnserialisableError
from .base import AbstractConnection


if TYPE_CHECKING:
    from ..ssh import SSHServer

try:
    import asyncssh
    import asyncssh.connection
except ImportError:
    raise ImportError("asyncssh not found - pip install mara[ssh]") from None


#: The only cipher whose state can be rebuilt: it has none other than its key and the
#: packet sequence number
FREEZABLE_CIPHER = b"chacha20-poly1305@openssh.com"

#: State of the input line editor, which is a plain value on the editor
EDITOR_FIELDS = (
    "_line_pending",
    "_line_mode",
    "_echo",
    "_start_column",
    "_end_column",
    "_cursor",
    "_left_pos",
    "_right_pos",
    "_pos",
    "_line",
    "_erased",
    "_history",
    "_history_index",
)

_get_encryption = asyncssh.connection.get_encryption


def get_recorded_encryption(
    enc_alg: bytes,
    key: bytes,
    iv: bytes,
    mac_alg: bytes = b"",
    mac_key: bytes = b"",
    etm: bool = False,
):
    """
    Build the encryption object asyncssh asks for, and remember what it was built from

    asyncssh derives the keys for a connection and then forgets them, so this is the
    only chance to keep them for a connection which will be restored after a restart.
    """
    encryption = _get_encryption(enc_alg, key, iv, mac_alg, mac_key, etm)
    encryption.mara_params = (enc_alg, key, iv, mac_alg, mac_key, etm)
    return encryption


asyncssh.connection.get_encryption = get_recorded_encryption


class SSHConnection(AbstractConnection[str]):
    """
    Read and write unicode over an SSH session
    """

    process: asyncssh.SSHServerProcess
    _str: str | None = None
    _closed: bool = False

    def __init__(self, server: SSHServer, process: asyncssh.SSHServerProcess):
        super().__init__(server)
        self.process = process
        self._str = None

        #: Set while the connection is reading, so that the server can tell when a
        #: restored connection has started or a paused one has resumed
        self.running = asyncio.Event()

    def run(self):
        super().run()
        self.running.set()

    async def pause(self):
        self.running.clear()
        await super().pause()

    def resume(self):
        super().resume()
        self.running.set()

    def get_channel(self) -> Any:
        """
        Return the asyncssh channel for the session, without any line editor wrapper
        """
        channel = self.process._chan
        return getattr(channel, "_orig_chan", channel)

    def get_transport(self) -> asyncio.Transport | None:
        return self.get_channel()._conn._transport

    def freeze(self) -> dict[str, Any]:
        """
        Freeze the SSH session, by reaching into asyncssh for what it does not expose

        Only a connection which has finished its handshake, uses the
        ``chacha20-poly1305@openssh.com`` cipher without compression, and has a single
        shell or command session can be frozen. The client is not told anything about
        the restart.

        The state contains the keys for the connection.
        """
        editor_channel = self.process._chan
        channel = self.get_channel()
        conn = channel._conn
        self._check_can_freeze(conn, channel)

        encryptions = {}
        for direction, encryption in (
            ("send", conn._send_encryption),
            ("recv", conn._recv_encryption),
        ):
            params = getattr(encryption, "mara_params", None)
            if params is None or params[0] != FREEZABLE_CIPHER:
                raise UnserialisableError(
                    f"SSH cipher cannot be frozen, only {FREEZABLE_CIPHER.decode()}"
                )
            encryptions[direction] = [
                param.hex() if isinstance(param, bytes) else param for param in params
            ]

        unread = []
        for item in self.process._recv_buf[None]:
            if not isinstance(item, str):
                raise UnserialisableError("SSH session has an error to report")
            unread.append(item)

        editor = getattr(editor_channel, "_editor", None)
        sock = conn._transport.get_extra_info("socket")
        return {
            "socket": os.dup(sock.fileno()),
            "connection": {
                "client_version": conn._client_version.decode(),
                "server_version": conn._server_version.decode(),
                "session_id": conn._session_id.hex(),
                "username": conn._username,
                "cipher": conn._enc_alg_cs.decode(),
                "send_seq": conn._send_seq,
                "recv_seq": conn._recv_seq,
                "send_enchdrlen": conn._send_enchdrlen,
                "send_blocksize": conn._send_blocksize,
                "recv_blocksize": conn._recv_blocksize,
                "recv_macsize": conn._recv_macsize,
                "encryption": encryptions,
                "extra": {
                    key: value
                    for key, value in conn._extra.items()
                    if isinstance(value, (str, int))
                },
                "unprocessed": bytes(conn._inpbuf).hex(),
            },
            "channel": {
                "send_chan": channel._send_chan,
                "recv_chan": channel._recv_chan,
                "send_window": channel._send_window,
                "recv_window": channel._recv_window,
                "send_pktsize": channel._send_pktsize,
                "recv_pktsize": channel._recv_pktsize,
                "encoding": channel._encoding,
                "errors": channel._errors,
                "term_type": channel._term_type,
                "term_size": list(channel._term_size),
                "term_modes": [
                    [mode, value] for mode, value in channel._term_modes.items()
                ],
                "env": [
                    [key.hex(), value.hex()] for key, value in channel._env.items()
                ],
                "command": channel._command,
                "unread": "".join(unread),
                "editor": (
                    {field: getattr(editor, field) for field in EDITOR_FIELDS}
                    if editor
                    else None
                ),
            },
        }

    def _check_can_freeze(self, conn: Any, channel: Any):
        """
        Raise ``UnserialisableError`` unless the SSH session is in a state which can be
        rebuilt
        """
        problem = None
        if not (conn._kex_complete and conn._auth_complete):
            problem = "still connecting"
        elif conn._kex or conn._kexinit_sent or conn._kexinit_received:
            problem = "exchanging keys"
        elif conn._recv_handler != conn._recv_pkthdr:
            problem = "part way through a packet"
        elif conn._compressor or conn._decompressor:
            problem = "using compression"
        elif conn._deferred_packets or conn._global_request_queue:
            problem = "waiting to send"
        elif len(conn._channels) != 1 or conn._local_listeners or conn._x11_listener:
            problem = "using more than a session"
        elif channel._send_buf or channel._request_queue or channel._subsystem:
            problem = "busy"
        elif channel._send_state != "open" or channel._recv_state != "open":
            problem = "closing"
        if problem:
            raise UnserialisableError(f"SSH session is {problem}")

    def __str__(self) -> str:
        # Cache value, it won't be available after connection closes
        if not self._str:
            peer = self.process.get_extra_info("peername")
            self._str = str(peer[0]) if peer else "unknown"
        return self._str

    @property
    def username(self) -> str | None:
        "The username the client connected as"
        username: str | None = self.process.get_extra_info("username")
        return username

    async def _write(self, data: str):
        try:
            self.process.stdout.write(data)
            await self.process.stdout.drain()
        except (asyncssh.Error, OSError):
            # The client has gone - the read loop will tidy up
            self.connected = False
            return
        self._check_is_active()

    def _check_is_active(self):
        if self.process.stdin.at_eof() or self.process.is_closing():
            self.connected = False

    async def close(self):
        if self._closed:
            return
        self._closed = True
        self.connected = False

        # Closing the session ends the server's handler for this connection
        self.process.exit(0)
        await super().close()

    async def read(self) -> str:
        # TODO: read size and buffers
        try:
            data = await self.process.stdin.readline()
        except (asyncssh.Error, OSError):
            data = ""

        # A line always ends in a newline, so empty means the client has gone
        if not data:
            self.connected = False
            return ""

        self._check_is_active()
        return data.rstrip("\r\n")

    def write(self, data: str, *, end: str = "\n"):
        data = f"{data}{end}"
        super().write(data)
