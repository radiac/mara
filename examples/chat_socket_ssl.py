"""
A basic chat server with TLS support

Create the TLS certificates with::

    openssl genrsa -out ssl.key 2048
    openssl req -new -key ssl.key -out ssl.csr
    openssl x509 -req -days 365 -in ssl.csr -signkey ssl.key -out ssl.crt

* Set the common name to the hostname when asked

Connect to the TLS server with::

    openssl s_client -connect localhost:9001 -crlf -quiet
"""

from pathlib import Path

from mara import Mara
from mara.servers.socket import TextServer


ssl_cert = Path("ssl.crt")
ssl_key = Path("ssl.key")

if not ssl_cert.exists() or not ssl_key.exists():
    raise FileNotFoundError("SSL cert and key not found - see instructions in comments")


app = Mara()
server = TextServer(host="0", port=9000)
server_ssl = TextServer(host="0", port=9001, ssl_cert=ssl_cert, ssl_key=ssl_key)
app.add_server(server)
app.add_server(server_ssl)


if __name__ == "__main__":
    app.run()
