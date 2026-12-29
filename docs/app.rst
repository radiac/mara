==============
The Mara class
==============

The main ``Mara`` class manages the asyncio loop, the servers and events.

It can be imported using::

    from mara import Mara


Running your app
================

Call ``app.run()`` in your script to run it with ``python myscript.py``::

    if __name__ == "__main__":
        app.run()

Or run it with the ``mara`` command::

    mara run myscript.py
    mara run mypackage

Mara looks for a ``Mara`` instance in the referenced script or package. It won't search
submodules in a package, but you can give it a reference to follow in ``__init__.py``::

    __mara__ = "mypackage.server:mara"

The ``:mara`` is optional. Without it, there must be exactly one instance in the module.
If there is more than one, you can also specify which one on the command line::

    mara run mypackage:mara

To keep your app running and restart it without dropping connections, run it with
``mara angel`` or ``app.angel()`` instead - see :doc:`angel`.


API reference
=============

.. autoclass:: mara.app.app.Mara
	:members:
