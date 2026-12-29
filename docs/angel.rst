=====
Angel
=====

The angel runs your app as a child process and keeps it running, without dropping
connections for most server types.

This improves reliability, and gives you a way to reload your project code without
impacting your users.

Running the angel
=================

Run your app with the angel::

    mara angel myscript.py
    mara angel mypackage

The target is the same as for ``mara run``, including ``__mara__`` and ``:name`` - see
:doc:`app`.

A script can also start the angel itself. Call ``app.angel()``::

    if __name__ == "__main__":
        app.angel()



Restarting
==========

There are three ways to restart your child process:

* send ``SIGHUP`` to the angel, or;
* send ``SIGHUP`` to the child, or:
* call ``app.restart()`` from within your code.

This will start up a new process with your new code, stop listening on the old servers,
start listening on the new, hand the existing connections over to the new process, and
terminate the old process.

If the new script fails to run for some reason, the old script resumes where it left off
and the restart is abandoned.

Most connections can be handed across processes:

* ``SocketServer`` and ``TextServer``: yes, unless the connection uses TLS
* ``TelnetServer``: yes, unless compression is active or negotiation is incomplete
* ``SSHServer``: yes, for most clients - see :ref:`ssh_restarts`
* ``HttpServer``, ``WebSocketServer``, ``AsgiServer``: no


Note that changes to how Mara itself handles connections may not be restorable.


Reference
=========

.. autoclass:: mara.angel.Angel
    :members:
    :exclude-members: run

.. automethod:: mara.Mara.restart

.. automethod:: mara.Mara.angel
