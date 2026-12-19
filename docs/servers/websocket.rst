===============
WebSocketServer
===============

A websocket server is a sub-server of an :doc:`http` - create one using
``HttpServer.create_websocket(..)``.

Unlike the :doc:`asgi`, Mara owns the websocket
connections, so they trigger ``Connect``, ``Receive`` and ``Disconnect`` events.

Requires the ``http`` extra: ``pip install mara[http]``


Example
=======

A websocket at ``/ws/`` which sends every message to everyone connected:

.. code-block:: python

    from mara import Mara, events
    from mara.servers.http import HttpServer

    app = Mara()
    http = HttpServer(host="0", port=8000)
    app.add_server(http)
    ws = http.create_websocket("/ws/")

    @ws.on(events.Receive)
    async def broadcast(event: events.Receive):
        for connection in ws.connections:
            connection.write(event.data)

Full examples:

* `examples/http_websocket.py <https://raw.githubusercontent.com/radiac/mara/main/examples/http_websocket.py>`__
  serves a web page with a chat client
* `examples/http_websocket_telnet.py <https://raw.githubusercontent.com/radiac/mara/main/examples/http_websocket_telnet.py>`__
  adds a telnet server, so people can chat between the web page and a telnet client


API
===

.. autoclass:: mara.servers.http.WebSocketServer
	:members:
	:show-inheritance:

.. autoclass:: mara.servers.http.WebSocketConnection
	:members:
	:show-inheritance:
