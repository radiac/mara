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
