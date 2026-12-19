==========
AsgiServer
==========

This wraps ``uvicorn`` to serve an ASGI application in the same process and event loop
as Mara and its other servers, so the application can share their state.

Requires the ``asgi`` extra: ``pip install mara[asgi]``.

Unlike other Mara servers, the ASGI application owns its connections. The server's
``connections`` list is always empty, and it does not trigger ``Connect``, ``Receive``
or ``Disconnect`` events.

If you want Mara events, use the :class:`~mara.servers.http.HttpServer` instead.


Example
=======

A nanodjango site:

.. code-block:: python

    from nanodjango import Django
    from mara import Mara
    from mara.servers.asgi import AsgiServer

    app = Mara()
    web = Django()

    app.add_server(AsgiServer(web.asgi, host="0", port=8000))

For a full example see `examples/asgi_nanodjango.py <https://raw.githubusercontent.com/radiac/mara/main/examples/asgi_nanodjango.py>`__.


API
===

.. autoclass:: mara.servers.asgi.AsgiServer
	:members:
	:show-inheritance:
