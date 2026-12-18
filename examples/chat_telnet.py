"""
An extension of the chat server that runs with telnet support

Requires additional libraries::

    pip install mara[telnet]
"""

from chat_socket import app, server

from mara.servers.telnet import TelnetServer


app.remove_server(server)
app.add_server(TelnetServer(host="0", port=9000))

if __name__ == "__main__":
    app.run()
