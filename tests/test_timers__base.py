import asyncio
from time import time

import pytest

from mara.timers import AbstractTimer, DueTimer


class FixedTimer(DueTimer):
    """
    Due ``delay`` seconds after it was last due
    """

    def __init__(self, delay: float):
        self.delay = delay

    def next_due(self, last_due: float, now: float) -> float:
        return last_due + self.delay


def record_runs(timer: DueTimer, limit: int) -> list[float]:
    """
    Give the timer a callback which records ``last_due`` for each run, and stops the
    timer after ``limit`` runs

    Returns the list the runs are recorded in.
    """
    runs: list[float] = []

    @timer
    async def callback(timer):
        runs.append(timer.last_due)
        if len(runs) >= limit:
            timer.stop()

    return runs


async def run_timer(timer: DueTimer):
    await asyncio.wait_for(timer.run(None), timeout=5)


def test_abstract_timer__has_no_state():
    timer = AbstractTimer()
    assert timer.freeze() == {}
    timer.thaw({"anything": 1})


async def test_due_timer__runs_after_delay():
    timer = FixedTimer(0.05)
    runs = record_runs(timer, limit=1)
    start = time()

    await run_timer(timer)

    assert len(runs) == 1
    assert 0.04 <= time() - start < 1


async def test_due_timer__without_callback_raises():
    with pytest.raises(ValueError):
        await FixedTimer(0.01).run(None)


async def test_due_timer__last_due_advances_to_scheduled_time():
    timer = FixedTimer(0.02)
    runs = record_runs(timer, limit=3)
    start = time()

    await run_timer(timer)

    assert runs[0] == pytest.approx(start + 0.02, abs=0.01)
    assert runs[1] - runs[0] == pytest.approx(0.02)
    assert runs[2] - runs[1] == pytest.approx(0.02)


def test_due_timer__freeze_returns_last_due():
    timer = FixedTimer(5)
    assert timer.freeze() == {"last_due": None}
    timer.last_due = 123.5
    assert timer.freeze() == {"last_due": 123.5}


async def test_due_timer__thaw_restores_last_due():
    timer = FixedTimer(100)
    runs = record_runs(timer, limit=1)

    # Due almost immediately, because most of the delay has already passed
    timer.thaw({"last_due": time() - 99.95})
    start = time()
    await run_timer(timer)

    assert len(runs) == 1
    assert time() - start < 1


def test_due_timer__thaw_tolerates_missing_and_extra_keys():
    timer = FixedTimer(5)
    timer.thaw({})
    assert timer.last_due is None
    timer.thaw({"last_due": 9.0, "removed_in_new_version": True})
    assert timer.last_due == 9.0


def test_due_timer__next_due_must_be_implemented():
    with pytest.raises(NotImplementedError):
        DueTimer().next_due(0, 0)
