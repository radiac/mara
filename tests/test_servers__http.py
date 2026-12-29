from mara.servers.http import HttpServer


def test_websocket_key__is_http_server_key_and_path():
    http_server = HttpServer(host="127.0.0.1", port=9000)

    chat = http_server.create_websocket("/chat")
    news = http_server.create_websocket("/news")

    assert chat.key == f"{http_server.key}/chat"
    assert news.key == f"{http_server.key}/news"
    assert chat.key != news.key
