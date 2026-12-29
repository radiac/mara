from mara.servers.socket import TextServer

from .fixtures.stubs import StubServer


def test_key__is_type_host_and_port():
    assert TextServer(host="127.0.0.1", port=9000).key == "TextServer://127.0.0.1:9000"


def test_key__differs_by_port():
    assert TextServer(port=9000).key != TextServer(port=9001).key


def test_key__stub_server():
    assert StubServer("one").key == "StubServer://one:1"
