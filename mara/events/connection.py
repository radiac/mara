"""
Connection events
"""

from __future__ import annotations

from typing import Any

from .base import Event


__all__ = [
    "Connection",
    "Connect",
    "Receive",
    "Disconnect",
    "FreezeConnection",
    "ThawConnection",
]


class Connection(Event):
    "Connection event"

    def __init__(self, connection):
        super(Connection, self).__init__()
        self.connection = connection
        self.server = getattr(connection, "server", None)

    def __str__(self):
        msg = super(Connection, self).__str__().strip()
        return f"{msg} ({self.connection})"


class Connect(Connection):
    "Connection connected"


class Disconnect(Connection):
    "Connection disconnected"


class Receive(Connection):
    "Data received"

    def __init__(self, connection, data):
        super(Receive, self).__init__(connection)
        self.data = data

    def __str__(self):
        msg = super(Receive, self).__str__().strip()
        return f"{msg}: {self.data}"


class FreezeConnection(Connection):
    """
    Connection is being frozen for a restart

    ``state`` is the connection's frozen session as a dict which is safe to
    serialise to json. Handlers can add to it or change it; whatever it holds when the
    handlers have finished is what will be restored as the session.

    If the connection cannot be frozen, ``serialisable`` is ``False`` and ``state`` is
    empty. Handlers can write to the connection, for example to ask the client to
    reconnect; it is flushed then closed once the handlers have finished. Handlers can
    also raise ``UnserialisableError`` to stop a connection from persisting.
    """

    state: dict[str, Any]
    serialisable: bool

    def __init__(self, connection, state: dict[str, Any], serialisable: bool = True):
        super().__init__(connection)
        self.state = state
        self.serialisable = serialisable


class ThawConnection(Connection):
    """
    Connection has been restored after a restart

    The connection and its session have already been restored when handlers are
    called, and the connection will not start reading until they have finished.
    ``Connect`` is not triggered for a restored connection.

    ``state`` is the frozen dict that the session was restored from, which handlers
    can use to migrate state which was frozen by an earlier version of the code.
    """

    state: dict[str, Any]

    def __init__(self, connection, state: dict[str, Any]):
        super().__init__(connection)
        self.state = state
