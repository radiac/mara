"""
A basic chat server
"""

from mara import App, events
from mara.servers.socket import TextServer
from mara.timers import PeriodicTimer

app = App()
server = TextServer(host="0", port=9000)
app.add_server(server)


def broadcast(msg: str):
    "Send a message out to all connected users on all servers"
    for server in app.servers:
        for client in server.clients:
            if "username" not in client.session:
                continue
            client.write(msg)


@app.on(events.Connect)
async def login(event: events.Connect):
    "Prompt for a username and announce to users"
    event.client.write("Username: ", end="")
    username = await event.client.read()
    event.client.write("")

    event.client.session.username = username
    broadcast(f"* {username} has joined")


@app.on(events.Receive)
async def input(event: events.Receive):
    "Broadcast a chat message"
    broadcast(f"{event.client.session.username} says: {event.data}")


@app.on(events.Disconnect)
async def leave(event: events.Disconnect):
    "Announce departure to users"
    broadcast(f"* {event.client.session.username} has left")


@app.add_timer(PeriodicTimer(every=60))
async def poll(timer):
    for server in timer.app.servers:
        for client in server.clients:
            if "username" not in client.session:
                continue
            client.write("Beep!")


if __name__ == "__main__":
    app.run()
