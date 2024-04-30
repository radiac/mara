from __future__ import annotations

from mara import App, events
from mara.servers.http import HttpServer

from aiohttp.web import Response

app = App()
http = HttpServer(host="0", port=8000)
app.add_server(http)


@http.add_route("GET", '/')
def home(request):
    return Response(text="Hello world")


if __name__ == "__main__":
    app.run()
