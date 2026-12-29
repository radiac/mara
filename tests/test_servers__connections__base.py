import asyncio

from mara import constants, events

from .fixtures.stubs import StubConnection, StubServer, add_stub_server


async def test_flush_and_close__writes_then_closes(app_with_loop):
    server = add_stub_server(app_with_loop)
    connection = StubConnection(server)
    server.connections.append(connection)
    connection.run()
    connection.write("goodbye")

    await connection.flush_and_close()

    assert connection.written == ["goodbye"]
    assert not connection.connected
    assert connection not in server.connections


async def test_flush_and_close__closes_if_flush_times_out(
    app_with_loop, monkeypatch, caplog
):
    monkeypatch.setattr(constants, "SHUTDOWN_TIMEOUT", 0.05)

    class StuckConnection(StubConnection):
        async def _write(self, data: str):
            await asyncio.Event().wait()

    server = add_stub_server(app_with_loop, StubServer())
    connection = StuckConnection(server)
    server.connections.append(connection)
    connection.run()
    connection.write("never sent")

    await connection.flush_and_close()

    assert not connection.connected
    assert "did not flush in time" in caplog.text


async def test_pause__stops_reading_and_flushes(app_with_loop):
    server = add_stub_server(app_with_loop)
    connection = StubConnection(server)
    server.connections.append(connection)
    connection.run()
    await asyncio.sleep(0)
    connection.write("last words")

    await connection.pause()

    assert connection.paused
    assert connection.read_task.done()
    assert connection.written == ["last words"]
    # Pausing is not a disconnect
    assert connection.connected
    assert connection in server.connections


async def test_pause__waits_for_running_handler(app_with_loop):
    app = app_with_loop
    server = add_stub_server(app)
    started = asyncio.Event()
    finished = []

    class OneShotConnection(StubConnection):
        data_sent = False

        async def read(self):
            if not self.data_sent:
                self.data_sent = True
                return "data"
            return await super().read()

    @app.on(events.Receive)
    async def slow(event):
        started.set()
        await asyncio.sleep(0.05)
        finished.append(True)

    connection = OneShotConnection(server)
    server.connections.append(connection)
    connection.run()
    await started.wait()
    assert finished == []

    await connection.pause()

    assert finished == [True]
