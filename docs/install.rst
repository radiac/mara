============
Installation
============

Installing Mara
===============

Mara requires Python 3.11 or later. It is only tested on Linux.

Install to your Python environment with:

.. code-block:: bash

    pip install mara

This installs the core of Mara and the socket servers, with no other dependencies. The
telnet, HTTP, SSH and ASGI servers each need a library, which you can install as an extra:

.. code-block:: bash

    pip install mara[telnet]    # TelnetServer, using telnetlib3
    pip install mara[http]      # HttpServer and websockets, using aiohttp
    pip install mara[ssh]       # SSHServer, using asyncssh
    pip install mara[asgi]      # AsgiServer, using uvicorn

Combine them with ``pip install mara[telnet,ssh]``, or use ``pip install mara[all]``
for everything.

If you are planning to contribute to Mara, see :doc:`contributing` for more details.


Running the examples
--------------------

The examples are not installed by pip. To try them out, grab them from github:

.. code-block:: bash

    git checkout https://github.com/radiac/mara.git
    cd mara/examples

You can then run the examples using ``python``:

.. code-block:: bash

    python echo.py

Each example lists how to connect to it in its docstring and on its page in :doc:`servers/index`.


Deploying Mara
==============

If deploying your Mara project to a Linux environment, we recommend using your
distribution's init daemon (eg init.d or systemd) to run your project on boot and
restart it if necessary.

.. TODO: Add instructions for systemd and containerised deployment
