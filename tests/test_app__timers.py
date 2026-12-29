import logging

from mara import Mara
from mara.timers import AbstractTimer, DueTimer, PeriodicTimer


async def poll(timer):
    pass


async def other(timer):
    pass


def build_timer(callback, last_due=None) -> PeriodicTimer:
    timer = PeriodicTimer(every=60)
    timer(callback)
    timer.last_due = last_due
    return timer


def test_freeze__by_qualified_callback_name():
    app = Mara()
    app.timers.append(build_timer(poll, last_due=123.5))

    assert app.timers.freeze() == {f"{__name__}.poll": {"last_due": 123.5}}


def test_thaw__restores_timer_by_qualified_callback_name():
    frozen = {f"{__name__}.poll": {"last_due": 123.5}}
    app = Mara()
    timer = build_timer(poll)
    app.timers.append(timer)

    app.timers.thaw(frozen)

    assert timer.last_due == 123.5


def test_thaw__new_timer_gets_nothing(caplog):
    frozen = {f"{__name__}.poll": {"last_due": 1.0}}
    app = Mara()
    old_timer = build_timer(poll)
    new_timer = build_timer(other)
    app.timers.extend([old_timer, new_timer])

    with caplog.at_level(logging.WARNING):
        app.timers.thaw(frozen)

    assert old_timer.last_due == 1.0
    assert new_timer.last_due is None
    assert "not found" not in caplog.text


def test_thaw__removed_timer_warns(caplog):
    frozen = {f"{__name__}.poll": {"last_due": 1.0}}
    app = Mara()
    app.timers.append(build_timer(other))

    with caplog.at_level(logging.WARNING):
        app.timers.thaw(frozen)

    assert f"Timer {__name__}.poll not found after reload" in caplog.text


def test_freeze__timer_without_state_is_not_frozen():
    class Stateless(AbstractTimer):
        pass

    timer = Stateless()
    timer(poll)
    app = Mara()
    app.timers.append(timer)

    assert app.timers.freeze() == {}


def test_freeze__timer_without_stable_name_is_not_frozen():
    async def nested(timer):
        pass

    app = Mara()
    app.timers.append(build_timer(nested, last_due=1.0))

    assert app.timers.freeze() == {}


def test_freeze__timer_without_callback_is_not_frozen():
    app = Mara()
    app.timers.append(DueTimer())

    assert app.timers.freeze() == {}
