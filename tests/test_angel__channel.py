from __future__ import annotations

import asyncio
import os
from multiprocessing.connection import Pipe

from mara.angel.channel import Channel


async def test_send__message_and_fd__received():
    sender_end, receiver_end = Pipe()
    sender = Channel(sender_end)
    receiver = Channel(receiver_end)
    read_fd, write_fd = os.pipe()

    # From Python 3.14, sending a descriptor waits until the receiver has taken it, so
    # the send needs a thread of its own
    _, (message, fds) = await asyncio.gather(
        asyncio.to_thread(sender.send, {"type": "hello", "value": [1, 2]}, [read_fd]),
        receiver.receive(),
    )

    assert message == {"type": "hello", "value": [1, 2]}
    [received_fd] = fds
    assert received_fd != read_fd
    os.write(write_fd, b"through")
    assert os.read(received_fd, 10) == b"through"
    for fd in (read_fd, write_fd, received_fd):
        os.close(fd)


async def test_receive__other_end_closed__returns_closed():
    sender_end, receiver_end = Pipe()
    receiver = Channel(receiver_end)
    sender_end.close()

    message, fds = await receiver.receive()

    assert message == {"type": "closed"}
    assert fds == []
