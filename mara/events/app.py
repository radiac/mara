"""
Service events
"""

from __future__ import annotations

from typing import Any

from .base import Event


__all__ = [
    "App",
    "PreStart",
    "PostStart",
    "PreStop",
    "PostStop",
    "PreRestart",
    "PostRestart",
    "FreezeApp",
    "ThawApp",
]


class App(Event):
    "Service event"


class PreStart(App):
    "Service starting"


class PostStart(App):
    "Service started"


class PreStop(App):
    "Service stopping"


class PostStop(App):
    "Service stopped"


class PreRestart(App):
    "Service restarting"


class PostRestart(App):
    "Service restarted"


class FreezeApp(App):
    """
    App state is being frozen for a restart

    ``state`` is the frozen ``app.state`` as a dict which is safe to serialise to
    json. Handlers can add to it or change it; whatever it holds when the handlers
    have finished is what will be restored.

    This is triggered after all connections have been frozen, so changes made to
    ``app.state`` by connection handlers are included.
    """

    state: dict[str, Any]

    def __init__(self, state: dict[str, Any]):
        super().__init__()
        self.state = state


class ThawApp(App):
    """
    App state has been restored after a restart

    ``app.state`` has already been restored when handlers are called, and handlers can
    change it. ``state`` is the frozen dict it was restored from, which handlers can
    use to migrate state which was frozen by an earlier version of the code.
    """

    state: dict[str, Any]

    def __init__(self, state: dict[str, Any]):
        super().__init__()
        self.state = state
