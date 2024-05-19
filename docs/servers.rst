==============
Server classes
==============

Each server has a corresponding connection, which is created automatically when a new
connection is made.


SocketServer
============

This is a low-level socket server which reads and writes bytes.

.. autoclass:: mara.servers.socket.SocketServer
	:members:
	:show-inheritance:

.. autoclass:: mara.servers.socket.SocketConnection
	:members:
	:show-inheritance:


TextServer
==========

This wraps the ``SocketServer`` to read and write text ``str``.

.. autoclass:: mara.servers.socket.TextServer
	:members:
	:show-inheritance:

.. autoclass:: mara.servers.socket.TextConnection
	:members:
	:show-inheritance:


TelnetServer
============

This wraps ``telnetlib3`` to provide a socket with telnet protocol support.

.. autoclass:: mara.servers.telnet.TelnetServer
	:members:
	:show-inheritance:

.. autoclass:: mara.servers.telnet.TelnetConnection
	:members:
	:show-inheritance:


HttpServer
==========

This wraps ``aiohttp`` to serve HTTP requests

.. autoclass:: mara.servers.http.HttpServer
	:members:
	:show-inheritance:


WebSocketServer
---------------

Create a websocket server using ``HttpServer.create_websocket(..)``


.. autoclass:: mara.servers.http.WebSocketServer
	:members:
	:show-inheritance:

.. autoclass:: mara.servers.http.WebSocketConnection
	:members:
	:show-inheritance:
