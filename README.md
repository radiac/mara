# Mara - Python network service framework

An asynchronous event-based python framework designed for building TCP/IP services - run
multiple socket, telnet, SSH, HTTP and websocket servers from a single async process.

[![PyPI](https://img.shields.io/pypi/v/mara.svg?style=for-the-badge)](https://pypi.org/project/mara/)
[![Documentation](https://img.shields.io/readthedocs/python-mara?style=for-the-badge)](https://python-mara.readthedocs.io/en/latest/)
[![Tests](https://img.shields.io/github/actions/workflow/status/radiac/mara/ci.yml?branch=main&style=for-the-badge)](https://github.com/radiac/mara/actions/workflows/ci.yml)
[![Coverage](https://img.shields.io/codecov/c/github/radiac/mara/main?token=BCNM45T6GI&style=for-the-badge)](https://codecov.io/gh/radiac/mara)

* Project site: https://radiac.net/projects/mara/
* Source code: https://github.com/radiac/mara


## Features

* Asynchronous event-based framework
* Supports multiple servers - text, telnet, SSH, HTTP and websockets included

Requires Python 3.11 or later, see installation.

See the [Documentation](https://python-mara.readthedocs.io/en/latest/)
for details of how Mara works.

Note: The last release to support Python 2 and 3.9 was version 0.6.3.


## Quickstart

Install Mara with `pip install mara`, then write your service using
[event handlers](https://python-mara.readthedocs.io/en/latest/events.html).

The telnet, HTTP and SSH servers need extra libraries, so install the ones you use:
`pip install mara[telnet]`, `mara[http]`, `mara[ssh]` - or `mara[all]` for everything.

A minimal Mara service looks something like this:

```python
from mara import Mara, events
from mara.servers.socket import SocketServer

app = Mara()
app.add_server(SocketServer(host="127.0.0.1", port=9000))


@app.on(events.Receive)
async def echo(event: events.Receive):
    event.connection.write(event.data)
```

Save it as `echo.py` and run it:

```
$ mara run echo.py
Server listening: Socket 127.0.0.1:9000
```

Or run it using the angel process, which persists existing connections over restarts:
```
$ mara angel echo.py
Server listening: Socket 127.0.0.1:9000

$ pkill -HUP -f "mara angel echo.py"
Server listening: Socket 127.0.0.1:9000
```

## More examples

Take a look at the [examples](https://github.com/radiac/mara/tree/master/examples) to
see how to start writing more complex services:

* Chat over a raw text TCP socket, or one with TLS encryption
* Chat over a telnet server
* Chat over an SSH server
* Chat over a websocket server
* Two servers, one process: chat between a websocket and a telnet server


Read the [documentation](https://python-mara.readthedocs.io/en/latest/) for details of
how Mara works.
