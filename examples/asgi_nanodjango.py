"""
Run nanodjango as part of a Mara process, sharing state with it

A small text chat server runs alongside a nanodjango web app in the same process and
event loop. Connect to the chat with ``telnet localhost 9000``, then browse to
http://localhost:8000/ to see who is online, or to http://localhost:8000/say/hello/ to
send a message to everyone in the chat.

Requires additional libraries::

    pip install mara[asgi] nanodjango

The web views are ``async`` so they run in Mara's event loop, which makes it safe for
them to talk to Mara's connections. Django runs ``def`` views in a thread, where
writing to a connection is not safe.
"""

from nanodjango import Django

from mara import Mara, events
from mara.servers.asgi import AsgiServer
from mara.servers.socket import TextServer


app = Mara()
web = Django(ALLOWED_HOSTS=["*"])


def usernames(mara: Mara) -> list[str]:
    "List the usernames of everyone logged in to the chat"
    return [
        conn.session.username
        for server in mara.servers
        for conn in server.connections
        if "username" in conn.session
    ]


def broadcast(mara: Mara, msg: str):
    "Send a message out to everyone logged in to the chat"
    for server in mara.servers:
        for conn in server.connections:
            if "username" in conn.session:
                conn.write(msg)


# Chat server


@app.on(events.Connect)
async def login(event: events.Connect):
    "Prompt for a username and announce to users"
    event.connection.write("Username: ", end="")
    username = await event.connection.read()
    event.connection.write("")

    event.connection.session.username = username
    broadcast(app, f"* {username} has joined")


@app.on(events.Receive)
async def chat(event: events.Receive):
    "Broadcast a chat message"
    broadcast(app, f"{event.connection.session.username} says: {event.data}")


@app.on(events.Disconnect)
async def leave(event: events.Disconnect):
    "Announce departure to users"
    broadcast(app, f"* {event.connection.session.username} has left")


# Web app


@web.route("/")
async def online(request):
    "List who is online, reading Mara's state through the module-level ``app``"
    names = usernames(app)
    if not names:
        return "Nobody is online"
    return "Online: " + ", ".join(names)


@web.route("/say/<str:message>/")
async def say(request, message):
    """
    Send a message to the chat

    This reaches Mara through the ASGI scope instead, which also works when the web app
    is in a different module to the Mara app.
    """
    mara = request.scope["mara"]
    broadcast(mara, f"web says: {message}")
    return f"Sent to {len(usernames(mara))} users"


app.add_server(TextServer(host="0", port=9000))
app.add_server(AsgiServer(web.asgi, host="0", port=8000))


if __name__ == "__main__":
    app.run()
