from .base import AbstractConnection


try:
    from aiohttp import WSMsgType
    from aiohttp.web import Request, WebSocketResponse
except ImportError:
    raise ImportError("aiohttp not found - pip install mara[http]") from None


class WebSocketConnection(AbstractConnection[str]):
    request: Request
    ws: WebSocketResponse

    def __str__(self):
        return str(self.request.remote)

    async def prepare(self, request: Request):
        self.request = request
        self.ws = WebSocketResponse()
        await self.ws.prepare(request)

    async def read(self) -> str:
        if self.ws.closed:
            self.connected = False
            return ""

        msg = await self.ws.receive()
        if msg.type == WSMsgType.TEXT:
            return msg.data
        elif msg.type in (
            WSMsgType.ERROR,
            WSMsgType.CLOSE,
            WSMsgType.CLOSING,
            WSMsgType.CLOSED,
        ):
            self.connected = False
        return ""

    async def _write(self, data: str):
        await self.ws.send_str(data)

    async def close(self):
        if not self.ws.closed:
            await self.ws.close()
        await super().close()
