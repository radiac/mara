from __future__ import annotations

from mara import Mara, events
from mara.servers.socket import SocketServer


app = Mara()
app.add_server(SocketServer(host="0", port=9000))


@app.on(events.Receive)
async def echo(event: events.Receive):
    event.connection.write(event.data)


if __name__ == "__main__":
    app.run()
