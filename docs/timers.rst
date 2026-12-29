======
Timers
======

Mara has built-in support for timers - for example::

    from mara.timers import PeriodicTimer

    @app.add_timer(PeriodicTimer(every=60))
    async def tick(timer):
        ...

There is one built-in timer class, ``PeriodicTimer`` which will call your function
at the specified frequency. For different timer logic you'll need to create your own
timer class - see :ref:`custom_timers` below.

Timers run independently of each other within the asyncio loop, so order is not
guaranteed.

Timer instances are actually callable as decorators, so the above is shorthand for::

    async def tick(timer):
        ...

    timer = PeriodicTimer(every=60)
    app.add_timer(timer)
    timer(tick)


.. _custom_timers:

Custom timers
=============

Simple timers can subclass :class:`~mara.timers.base.DueTimer`, which calls the callback
each time ``next_due(last_due, now)`` says it is due - so you can implement your logic
in ``next_due()``.

Timers which need to do something different, for example check a database for overdue
items, can subclass :class:`~mara.timers.base.AbstractTimer` and implement ``run()``.

A timer which has internal state that must survive a restart implements ``freeze()``,
which returns a dict that is safe to serialise to json, and ``thaw(state)``, which
restores it.


API reference
=============

.. autoclass:: mara.timers.base.AbstractTimer
	:members:

.. autoclass:: mara.timers.base.DueTimer
	:members:

.. autoclass:: mara.timers.periodic.PeriodicTimer
	:members:
