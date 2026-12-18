"""
An extension of the chat server that runs over SSH

Requires the ssh extra: ``pip install mara[ssh]``

On first run this generates a host key at ``examples/ssh_host_key``. Connect with::

    ssh -p 9000 localhost

No SSH authentication is required - login is handled by the chat server itself.

Post-quantum guidance is moving quickly - revisit the key type for anything you deploy.
"""

from pathlib import Path

import asyncssh
from chat_socket import app, server

from mara.servers.ssh import SSHServer


host_key = Path(__file__).parent / "ssh_host_key"
if not host_key.exists():
    asyncssh.generate_private_key("ssh-ed25519").write_private_key(host_key)

app.remove_server(server)
app.add_server(SSHServer(host="0", port=9000, host_keys=[host_key]))

if __name__ == "__main__":
    app.run()
