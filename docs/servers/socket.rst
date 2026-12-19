============
SocketServer
============

This is a low-level socket server which reads and writes bytes. To read and write text
instead, see :doc:`text`.


Example
=======

A server which sends back everything it receives:

.. code-block:: python

    from mara import Mara, events
    from mara.servers.socket import SocketServer

    app = Mara()
    app.add_server(SocketServer(host="0", port=9000))

    @app.on(events.Receive)
    async def echo(event: events.Receive):
        event.connection.write(event.data)

Pass ``ssl_cert`` and ``ssl_key`` (or an ``ssl.SSLContext`` as ``ssl``) to accept TLS
connections:

.. code-block:: python

    SocketServer(host="0", port=9001, ssl_cert="cert.pem", ssl_key="key.pem")

For a full example see `examples/echo.py <https://raw.githubusercontent.com/radiac/mara/main/examples/echo.py>`__.


API
===

.. autoclass:: mara.servers.socket.SocketServer
	:members:
	:show-inheritance:

.. autoclass:: mara.servers.socket.SocketConnection
	:members:
	:show-inheritance:
