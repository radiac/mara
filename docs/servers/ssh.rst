=========
SSHServer
=========

This wraps ``asyncssh`` to accept connections over SSH, and reads and writes text
``str``.

Requires the ``ssh`` extra: ``pip install mara[ssh]``


Example
=======

.. code-block:: python

    from mara import Mara, events
    from mara.servers.ssh import SSHServer

    app = Mara()
    app.add_server(SSHServer(host="0", port=2222, host_keys=["ssh_host_key"]))

    @app.on(events.Connect)
    async def greet(event: events.Connect):
        event.connection.write(f"Hello {event.connection.username}")

    @app.on(events.Receive)
    async def reply(event: events.Receive):
        event.connection.write(f"You said: {event.data}")

For a full example see `examples/chat_ssh.py <https://raw.githubusercontent.com/radiac/mara/main/examples/chat_ssh.py>`__.


Host keys
=========

You must provide at least one host key. SSH clients use it to recognise the server, so
keep it between restarts. Generate one with:

.. code-block:: bash

    ssh-keygen -t ed25519 -f ssh_host_key -N ""

.. note::

    Note that ed25519 keys are not post-quantum. Guidance on post-quantum cryptography
    is changing quickly, so revisit your key type for production deployments.


Authentication
==============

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


.. _ssh_restarts:

Restarts
========

An SSH session is kept when the app restarts - see :doc:`../angel`. Sessions which
cannot be kept are closed. These are:

* those using any cipher other than ``chacha20-poly1305@openssh.com``, or compression
* those which are exchanging keys, or are using port forwarding or more than one
  channel
* subsystems, such as SFTP

The frozen state of a session contains its encryption keys, so a ``FreezeConnection``
handler or storage which writes it anywhere other than back to Mara should treat it as
a secret.


API
===

.. autoclass:: mara.servers.ssh.SSHServer
	:members:
	:show-inheritance:

.. autoclass:: mara.servers.ssh.SSHConnection
	:members:
	:show-inheritance:
