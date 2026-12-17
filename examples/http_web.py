from __future__ import annotations

from aiohttp.web import Response

from mara import Mara
from mara.servers.http import HttpServer


app = Mara()
http = HttpServer(host="0", port=8000)
app.add_server(http)


@http.add_route("GET", "/")
def home(request):
    return Response(text="Hello world")


if __name__ == "__main__":
    app.run()
