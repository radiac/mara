==========
TextServer
==========

This wraps the :doc:`socket` to read and write text ``str``. Like ``SocketServer`` it
accepts ``ssl_cert`` and ``ssl_key`` for TLS.


Example
=======

.. code-block:: python

    from mara import Mara, events
    from mara.servers.socket import TextServer

    app = Mara()
    app.add_server(TextServer(host="0", port=9000))

    @app.on(events.Connect)
    async def greet(event: events.Connect):
        event.connection.write("Hello!")

    @app.on(events.Receive)
    async def reply(event: events.Receive):
        event.connection.write(f"You said: {event.data}")

For a full chat example see `examples/chat_socket.py <https://raw.githubusercontent.com/radiac/mara/main/examples/chat_socket.py>`__, or `examples/chat_socket_ssl.py <https://raw.githubusercontent.com/radiac/mara/main/examples/chat_socket_ssl.py>`__ for
the same chat with TLS.


API
===

.. autoclass:: mara.servers.socket.TextServer
	:members:
	:show-inheritance:

.. autoclass:: mara.servers.socket.TextConnection
	:members:
	:show-inheritance:
