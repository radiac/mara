from __future__ import annotations

from aiohttp.web import Response

from mara import Mara, events
from mara.servers.http import HttpServer
from mara.servers.telnet import TelnetServer


app = Mara()
http = HttpServer(host="0", port=8000)
telnet = TelnetServer(host="0", port=9000)
app.add_server(http)
app.add_server(telnet)
ws = http.create_websocket("/ws/")


@http.add_route("GET", "/")
def home(request):
    return Response(body=get_html(), content_type="text/html")


@app.on(events.Connect)
async def connect(event: events.Connect):
    event.connection.write("Hello")


@app.on(events.Receive)
async def receive(event):
    data = event.data
    msg = f"{event.connection}: {data}"
    for server in app.servers:
        for connection in server.connections:
            connection.write(msg)


def get_html():
    # Simple HTML page with a websocket client
    return """
    <!doctype html>
    <html lang="en">
    <head>
        <meta charset="utf-8">
        <title></title>
    </head>
    <body>

    <div id="messages"></div>
    <input id="prompt"><input id="submit" type="submit" value="Send">

    <script>
        const ws = new WebSocket(`ws://${window.location.host}/ws/`);

        // Sending
        const prompt = document.getElementById("prompt");
        function send() {
            ws.send(prompt.value);
            prompt.value = "";
        }
        document.getElementById("submit").addEventListener("click", send)
        prompt.addEventListener("keydown", (e) => { if (e.key === "Enter") { send(); } });

        // Receiving
        const messages = document.getElementById("messages");
        ws.onmessage = (event) => {
            const p = document.createElement("p");
            const msg = textNode = document.createTextNode(event.data);
            p.appendChild(msg);
            messages.appendChild(p);
        };
    </script>
    </body>
    </html>
    """


if __name__ == "__main__":
    app.run()
