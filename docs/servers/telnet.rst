============
TelnetServer
============

This wraps ``telnetlib3`` to provide a socket with telnet protocol support.

Requires the ``telnet`` extra: ``pip install mara[telnet]``

Extra constructor keyword arguments are passed to ``telnetlib3``.


Example
=======

.. code-block:: python

    from mara import Mara, events
    from mara.servers.telnet import TelnetServer

    app = Mara()
    app.add_server(TelnetServer(host="0", port=2323))

    @app.on(events.Connect)
    async def greet(event: events.Connect):
        event.connection.write("Hello!")

    @app.on(events.Receive)
    async def reply(event: events.Receive):
        event.connection.write(f"You said: {event.data}")

For a full example see `examples/chat_telnet.py <https://raw.githubusercontent.com/radiac/mara/main/examples/chat_telnet.py>`__.


API
===

.. autoclass:: mara.servers.telnet.TelnetServer
	:members:
	:show-inheritance:

.. autoclass:: mara.servers.telnet.TelnetConnection
	:members:
	:show-inheritance:
