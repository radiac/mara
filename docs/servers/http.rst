==========
HttpServer
==========

This wraps ``aiohttp`` to serve HTTP requests. To handle websockets, see
:doc:`websocket`.

Requires the ``http`` extra: ``pip install mara[http]``


Example
=======

A web server with a single route:

.. code-block:: python

    from aiohttp.web import Response
    from mara import Mara
    from mara.servers.http import HttpServer

    app = Mara()
    http = HttpServer(host="0", port=8000)
    app.add_server(http)

    @http.add_route("GET", "/")
    def home(request):
        return Response(text="Hello world")

For a full example see `examples/http_web.py <https://raw.githubusercontent.com/radiac/mara/main/examples/http_web.py>`__.


API
===

.. autoclass:: mara.servers.http.HttpServer
	:members:
	:show-inheritance:
