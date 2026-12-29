"""
Mara exceptions
"""


class MaraError(Exception):
    "Base class for Mara errors"


class UnserialisableError(MaraError):
    """
    Raised when freezing something which cannot be restored after a restart

    Raised by a connection which cannot be frozen, or by a ``FreezeConnection`` handler
    to stop a connection from persisting. The connection is flushed and closed.
    """


class ThawError(MaraError):
    """
    Raised when the app cannot be thawed, so a restart should be rolled back
    """


class TargetError(MaraError):
    """
    Raised when the ``mara`` command cannot find the script or app it was asked to run
    """
