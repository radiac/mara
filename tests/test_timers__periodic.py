import asyncio

import pytest

from mara.timers import PeriodicTimer


async def test_strict__does_not_drift():
    timer = PeriodicTimer(every=0.03, strict=True)
    runs: list[float] = []

    @timer
    async def callback(timer):
        runs.append(timer.last_due)
        if len(runs) >= 3:
            timer.stop()

    await asyncio.wait_for(timer.run(None), timeout=5)

    assert runs[1] - runs[0] == pytest.approx(0.03)
    assert runs[2] - runs[1] == pytest.approx(0.03)


def test_next_due():
    strict = PeriodicTimer(every=10, strict=True)
    assert strict.next_due(last_due=100, now=101) == 110
    # Overran, so skips the missed run
    assert strict.next_due(last_due=100, now=115) == 125

    relaxed = PeriodicTimer(every=10)
    assert relaxed.next_due(last_due=100, now=101) == 111


def test_interface_takes_every_only():
    timer = PeriodicTimer(5)
    assert timer.every == 5
    assert timer.strict is False
