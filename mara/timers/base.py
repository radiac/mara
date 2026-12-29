from __future__ import annotations

import asyncio
import logging
from time import time
from typing import TYPE_CHECKING, Any, Awaitable, Callable


if TYPE_CHECKING:
    from .. import Mara


logger = logging.getLogger("mara.timer")


class AbstractTimer:
    """
    Base class for all timers

    A subclass must implement ``run()``. If it has internal state which should survive
    a restart, it should also implement ``freeze()`` and ``thaw()``. Most timers will
    want to subclass :class:`DueTimer` instead, which implements ``run()`` for timers
    which are due at a time worked out by ``next_due()``.
    """

    app: Mara
    callback: Callable[[AbstractTimer], Awaitable[None]] | None = None
    running: bool = False

    def __str__(self):
        if self.callback is None:
            return str(id(self))
        return self.callback.__name__

    def __call__(
        self, callback: Callable[[AbstractTimer], Awaitable[None]]
    ) -> Callable[[AbstractTimer], Awaitable[None]]:
        logger.debug(f"Timer {self} assigned callback {callback.__name__}")
        self.callback = callback
        return callback

    async def run(self, app: Mara):
        """
        Run the timer until it is stopped or has nothing left to do
        """
        raise NotImplementedError()

    def freeze(self) -> dict[str, Any]:
        """
        Return the internal state of this timer so that it can be restored after a
        restart

        The dict must be safe to serialise to json. Timers which have no internal
        state do not need to implement this.
        """
        return {}

    def thaw(self, state: dict[str, Any]) -> None:
        """
        Restore the internal state returned by ``freeze()``

        This is called before ``run()``. The state may have been frozen by an older
        version of the code, so it may be missing keys, or have extra keys.
        """
        pass

    def stop(self):
        logger.debug(f"Timer {self} stopping")
        self.running = False


class DueTimer(AbstractTimer):
    """
    A timer which is due at the time returned by ``next_due()``

    Subclasses must implement ``next_due()``.
    """

    #: Unix time the timer was last due. When the timer starts this is the time it
    #: started, until it has run for the first time.
    last_due: float | None = None

    async def run(self, app: Mara):
        self.app = app

        logger.debug(f"Timer {self} starting")
        if not self.callback:
            raise ValueError(f"Timer {self} has not been assigned a callback")

        # If this timer has been restored, it will already have a last_due
        if self.last_due is None:
            self.last_due = time()

        self.running = True
        while self.running:
            now = time()
            next_due = self.next_due(self.last_due, now)
            if not next_due:
                logger.debug(f"Timer {self} at {now} has no next due, stopping")
                break

            logger.debug(f"Timer {self} at {now} is next due {next_due}")
            await asyncio.sleep(max(0, next_due - now))
            self.last_due = next_due
            logger.debug(f"Timer {self} active")
            await self.callback(self)

        self.running = False
        logger.debug(f"Timer {self} stopped")

    def next_due(self, last_due: float, now: float) -> int | float | None:
        """
        Return unix time for the next time the trigger is due

        Arguments:

            last_due (float): when this was last due
            now (float): when this was actually triggered

        Timers using ``now`` for relative calculations will result in drift. Timers
        should ensure that their next due is after ``now``.

        A next due time of 0 or None will terminate the timer
        """
        raise NotImplementedError()

    def freeze(self) -> dict[str, Any]:
        return {"last_due": self.last_due}

    def thaw(self, state: dict[str, Any]) -> None:
        self.last_due = state.get("last_due")
