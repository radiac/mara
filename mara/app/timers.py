from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any


if TYPE_CHECKING:
    from ..timers import AbstractTimer
    from .app import Mara

logger = logging.getLogger("mara.timer")


class TimerRegistry(list["AbstractTimer"]):
    """
    The app's timers
    """

    app: Mara

    def __init__(self, app: Mara):
        super().__init__()
        self.app = app

    def _get_key(self, timer: AbstractTimer) -> str | None:
        """
        Get the fully qualified name of the timer's callback, which identifies it across
        a restart

        Returns None if it has no stable name, such as a lambda or a nested function.
        """
        callback = timer.callback
        if callback is None:
            return None
        module = getattr(callback, "__module__", None)
        qualname = getattr(callback, "__qualname__", None)
        if not module or not qualname or "<" in qualname:
            return None
        return f"{module}.{qualname}"

    def freeze(self) -> dict[str, dict[str, Any]]:
        """
        Freeze the state of each timer which has any, by its key
        """
        frozen = {}
        for timer in self:
            key = self._get_key(timer)
            if key is None:
                continue
            state = timer.freeze()
            if state:
                frozen[key] = state
        return frozen

    def thaw(self, frozen: dict[str, dict[str, Any]]) -> None:
        """
        Restore the state of each timer from ``freeze()``
        """
        timers = {self._get_key(timer): timer for timer in self}
        for key, state in frozen.items():
            timer = timers.get(key)
            if timer is None:
                logger.warning(f"Timer {key} not found after reload")
                continue
            timer.thaw(state)
