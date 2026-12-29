from __future__ import annotations

import json
import logging
import os
import socket
from typing import TYPE_CHECKING, Any

from ..events import FreezeConnection, ThawConnection
from ..exceptions import UnserialisableError


if TYPE_CHECKING:
    from ..servers import AbstractServer
    from ..servers.connections import AbstractConnection
    from .app import Mara

logger = logging.getLogger("mara.server")


class ServerRegistry(list["AbstractServer"]):
    """
    The app's servers
    """

    app: Mara

    def __init__(self, app: Mara):
        super().__init__()
        self.app = app

    async def freeze(self) -> dict[str, Any]:
        """
        Freeze the listeners and connections of each server, by server key

        File descriptors are duplicated and returned by name in ``sockets``: the
        server key for its listener, and ``key#n`` for the nth connection of a server.

        A connection which cannot be frozen is flushed and closed.
        """
        servers: dict[str, Any] = {}
        sockets: dict[str, int] = {}
        for server in self:
            listener = None
            listener_fd = server.freeze_listener()
            if listener_fd is not None:
                listener = server.key
                sockets[listener] = listener_fd

            entries = []
            for number, connection in enumerate(list(server.connections)):
                entry = await self._freeze_connection(connection)
                if entry is None:
                    continue
                if "socket" in entry["connection"]:
                    name = f"{server.key}#{number}"
                    sockets[name] = entry["connection"]["socket"]
                    entry["connection"]["socket"] = name
                entries.append(entry)

            if listener or entries:
                servers[server.key] = {"listener": listener, "connections": entries}
        return {"servers": servers, "sockets": sockets}

    async def _freeze_connection(
        self, connection: AbstractConnection
    ) -> dict[str, Any] | None:
        """
        Freeze a connection, or close it if it cannot be frozen

        Returns the frozen connection, or None if it was closed.
        """
        connection_state: dict[str, Any] = {}
        state: dict[str, Any] = {}
        serialisable = True
        try:
            await connection.pause()
            connection_state = connection.freeze()
            state = json.loads(await connection.session.store())
        except UnserialisableError as e:
            logger.info(f"Connection {connection} cannot be frozen: {e}")
            serialisable = False
        except Exception:
            logger.exception(f"Connection {connection} could not be frozen")
            serialisable = False

        event = FreezeConnection(
            connection, state if serialisable else {}, serialisable=serialisable
        )
        try:
            await self.app.events.trigger(event)
            if serialisable:
                # Check now, so one connection with bad state doesn't stop the rest
                _ = json.dumps({"connection": connection_state, "state": event.state})
        except UnserialisableError as e:
            logger.info(f"Connection {connection} will not be frozen: {e}")
            serialisable = False
        except Exception:
            logger.exception(f"Connection {connection} could not be frozen")
            serialisable = False

        if not serialisable:
            if "socket" in connection_state:
                os.close(connection_state["socket"])
            await self._close_connection(connection)
            return None

        return {"connection": connection_state, "state": event.state}

    async def _close_connection(self, connection: AbstractConnection) -> None:
        logger.info(f"Closing connection {connection}")
        try:
            await connection.flush_and_close()
        except Exception:
            logger.exception(f"Connection {connection} could not close")

    async def thaw(
        self, frozen: dict[str, Any], sockets: dict[str, int] | None = None
    ) -> None:
        """
        Restore the listeners and connections of each server from ``freeze()``

        Arguments:
            sockets (dict): File descriptors by name, as this process knows them.
                Defaults to the descriptors in ``frozen``.

        A connection which cannot be restored is closed, and does not stop the others.
        """
        if sockets is None:
            sockets = frozen["sockets"]

        servers = {server.key: server for server in self}
        for key, entry in frozen["servers"].items():
            server = servers.get(key)
            if server is None:
                logger.warning(
                    f"Server {key} not found after reload, "
                    f"dropping {len(entry['connections'])} connections"
                )
                self._release_sockets(entry, sockets)
                continue

            # The server may not have started yet, and its connections need the app
            server.app = self.app
            if entry["listener"]:
                if server.listener is None:
                    server.listener = socket.socket(fileno=sockets[entry["listener"]])
                else:
                    # Already given one, such as by the angel
                    os.close(sockets[entry["listener"]])
            for connection_entry in entry["connections"]:
                await self._thaw_connection(server, connection_entry, sockets)

    def _release_sockets(self, entry: dict[str, Any], sockets: dict[str, int]):
        """
        Close the file descriptors of a server which has gone
        """
        names = [entry["listener"]] + [
            connection_entry["connection"].get("socket")
            for connection_entry in entry["connections"]
        ]
        for name in names:
            if name:
                os.close(sockets[name])

    async def _thaw_connection(
        self,
        server: AbstractServer,
        entry: dict[str, Any],
        sockets: dict[str, int],
    ) -> None:
        connection = None
        sock = None
        try:
            connection_state = dict(entry["connection"])
            if "socket" in connection_state:
                sock = socket.socket(fileno=sockets[connection_state["socket"]])
                sock.setblocking(False)
                connection_state["socket"] = sock
            connection = await server.thaw_connection(connection_state)
            connection.thawed = True
            connection.session = await type(connection.session).restore(
                json.dumps(entry["state"])
            )
            await self.app.events.trigger(ThawConnection(connection, entry["state"]))
        except Exception:
            logger.exception(f"Could not restore a connection to {server}")
            if connection is not None:
                await self._close_connection(connection)
            elif sock is not None:
                sock.close()
            return

        await server.thawed(connection)

    def resume(self, frozen: dict[str, Any] | None = None) -> None:
        """
        Resume the connections which were paused for ``freeze()``, and release the
        file descriptors it duplicated
        """
        for server in self:
            for connection in server.connections:
                connection.resume()
        if frozen:
            for fd in frozen["sockets"].values():
                os.close(fd)
