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

Requires the ``telnet`` extra: ``pip install mara[telnet]``

.. autoclass:: mara.servers.telnet.TelnetServer
	:members:
	:show-inheritance:

.. autoclass:: mara.servers.telnet.TelnetConnection
	:members:
	:show-inheritance:


SSHServer
=========

This wraps ``asyncssh`` to accept connections over SSH, and reads and writes text
``str``.

Requires the ``ssh`` extra: ``pip install mara[ssh]``

You must provide at least one host key. SSH clients use it to recognise the server, so
keep it between restarts. Generate one with:

.. code-block:: bash

    ssh-keygen -t ed25519 -f ssh_host_key -N ""

.. note::

    Note that ed25519 keys are not post-quantum. Guidance on post-quantum cryptography
    is changing quickly, so revisit your key type for production deployments.

There are three ways to handle authentication:

*   **No SSH authentication** (the default, or ``auth=False``): any client can connect,
    and the username they give is available as ``connection.username``, but it is not
    verified. Login is then up to your event handlers, as it is for the other servers.

    .. code-block:: python

        from mara.servers.ssh import SSHServer

        app.add_server(SSHServer(host="0", port=2222, host_keys=["ssh_host_key"]))

*   **Public key authentication** (``auth=True``): clients must authenticate with a key.
    Pass ``authorized_client_keys`` (an ``authorized_keys`` file path or key list),
    which is passed through to ``asyncssh``.

    .. code-block:: python

        app.add_server(
            SSHServer(
                host="0",
                port=2222,
                host_keys=["ssh_host_key"],
                auth=True,
                authorized_client_keys="authorized_keys",
            )
        )

*   **Custom authentication** (``server_factory``): pass a callable which returns an
    ``asyncssh.SSHServer`` instance, for example to validate passwords. It is called
    once per connection, so use ``functools.partial`` or a ``lambda`` to give it shared
    state:

    .. code-block:: python

        app.add_server(
            SSHServer(
                host="0",
                port=2222,
                host_keys=["ssh_host_key"],
                server_factory=lambda: PasswordAuth(user_db),
            )
        )

Specify ``auth`` or ``server_factory``, not both.

.. autoclass:: mara.servers.ssh.SSHServer
	:members:
	:show-inheritance:

.. autoclass:: mara.servers.ssh.SSHConnection
	:members:
	:show-inheritance:


HttpServer
==========

This wraps ``aiohttp`` to serve HTTP requests

Requires the ``http`` extra: ``pip install mara[http]``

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
