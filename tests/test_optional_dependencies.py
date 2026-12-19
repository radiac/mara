import importlib
import sys

import pytest


@pytest.mark.parametrize(
    "server_module,library,extra",
    [
        ("mara.servers.telnet", "telnetlib3", "telnet"),
        ("mara.servers.http", "aiohttp", "http"),
        ("mara.servers.ssh", "asyncssh", "ssh"),
        ("mara.servers.asgi", "uvicorn", "asgi"),
    ],
)
def test_server__library_missing__error_names_extra(
    monkeypatch, server_module, library, extra
):
    # Make the library unimportable, and make sure the server module is imported afresh
    monkeypatch.setitem(sys.modules, library, None)
    for name in list(sys.modules):
        if name == server_module or name.startswith("mara.servers.connections."):
            monkeypatch.delitem(sys.modules, name)

    with pytest.raises(ImportError, match=rf"pip install mara\[{extra}\]"):
        importlib.import_module(server_module)
