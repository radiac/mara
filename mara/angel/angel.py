"""
Supervise an app, restarting it when it crashes or is asked to
"""

from __future__ import annotations

import asyncio
import logging
import os
import signal
import socket
import time
from multiprocessing.connection import Pipe
from typing import Any, Callable

from .. import constants
from ..exceptions import TargetError
from .channel import Channel


logger = logging.getLogger("mara.angel")

#: What the angel can be asked to do
RESTART = "restart"
STOP = "stop"


class Child:
    """
    A process which the angel is supervising
    """

    def __init__(self, process: asyncio.subprocess.Process, channel: Channel):
        self.process = process
        self.channel = channel
        self.started = time.monotonic()

    def __str__(self):
        return f"process {self.process.pid}"


class Angel:
    """
    Run a Mara app as a child process, and keep it running

    * If the child crashes, start another
    * On ``SIGHUP``, or when the child asks, restart (start new child and replace old)
    * On ``SIGTERM`` or ``SIGINT``, stop the child and exit
    """

    command: list[str]

    #: Called before every start, and raises ``TargetError`` if there is nothing to run
    check: Callable[[], object] | None
    current: Child | None = None

    #: Listening sockets, by server key
    listeners: dict[str, socket.socket]

    #: What the angel has been asked to do: ``RESTART`` or ``STOP``
    _requests: asyncio.Queue[str]

    def __init__(self, command: list[str], check: Callable[[], object] | None = None):
        self.command = command
        self.check = check
        self.listeners = {}
        self._requests = asyncio.Queue()

    def restart(self):
        """
        Ask the angel to restart the child, keeping its connections
        """
        self._requests.put_nowait(RESTART)

    def stop(self):
        """
        Ask the angel to stop the child and exit
        """
        self._requests.put_nowait(STOP)

    async def run(self) -> int:
        """
        Supervise until the child exits cleanly or the angel is stopped

        Returns the exit code for the angel.
        """
        loop = asyncio.get_running_loop()
        loop.add_signal_handler(signal.SIGHUP, self.restart)
        for sig in (signal.SIGINT, signal.SIGTERM):
            loop.add_signal_handler(sig, self.stop)

        delay = constants.CRASH_DELAY_MIN
        try:
            while True:
                if not self._target_exists():
                    return constants.EXIT_TARGET_ERROR
                self.current = await self._spawn()
                code = await self._supervise()
                if code is not None:
                    return code

                if (
                    time.monotonic() - self.current.started
                    > constants.CRASH_STABLE_TIME
                ):
                    delay = constants.CRASH_DELAY_MIN
                logger.warning(f"Restarting in {delay}s")
                if await self._wait_for_stop(delay):
                    return 0
                delay = min(delay * 2, constants.CRASH_DELAY_MAX)
        finally:
            for sig in (signal.SIGHUP, signal.SIGINT, signal.SIGTERM):
                loop.remove_signal_handler(sig)
            for listener in self.listeners.values():
                listener.close()

    def _target_exists(self) -> bool:
        """
        Check there is something to run, logging the reason if there is not
        """
        if self.check is None:
            return True
        try:
            self.check()
        except TargetError as error:
            logger.error(error)
            return False
        return True

    async def _wait_for_stop(self, delay: float) -> bool:
        """
        Wait for a delay, returning True if the angel is asked to stop in that time
        """
        try:
            async with asyncio.timeout(delay):
                while True:
                    if await self._requests.get() == STOP:
                        return True
        except TimeoutError:
            return False

    async def _spawn(
        self,
        frozen: dict[str, Any] | None = None,
        sockets: dict[str, int] | None = None,
    ) -> Child:
        """
        Start the script, and tell it how to start
        """
        sockets = sockets or {}
        angel_end, child_end = Pipe()
        process = await asyncio.create_subprocess_exec(
            *self.command,
            env={**os.environ, constants.ANGEL_ENV_VAR: str(child_end.fileno())},
            pass_fds=[child_end.fileno()],
            # Keep terminal signals for the angel, which decides what to do with them
            process_group=0,
        )
        child_end.close()

        child = Child(process, Channel(angel_end))
        logger.info(f"Started {child}")
        try:
            child.channel.send(
                {
                    "type": "start",
                    "frozen": frozen,
                    "listeners": list(self.listeners),
                    "sockets": list(sockets),
                },
                [listener.fileno() for listener in self.listeners.values()]
                + list(sockets.values()),
            )
        except OSError:
            logger.error(f"Could not start {child}")
        return child

    async def _supervise(self) -> int | None:
        """
        Handle the current child until it exits

        Returns the angel's exit code, or None if the child crashed and should be
        replaced.
        """
        while True:
            child = self.current
            exited = asyncio.ensure_future(child.process.wait())
            message = asyncio.ensure_future(child.channel.receive())
            request = asyncio.ensure_future(self._requests.get())
            done, pending = await asyncio.wait(
                {exited, message, request}, return_when=asyncio.FIRST_COMPLETED
            )
            for future in pending:
                future.cancel()

            restart = False
            gone = False
            if request in done:
                kind = request.result()
                if kind == STOP:
                    return await self._stop(child)
                restart = True

            if message in done:
                received, fds = message.result()
                if received["type"] == "closed":
                    # The child has gone or is going, so wait for it to finish
                    gone = True
                elif self._handle_message(received, fds) == RESTART:
                    restart = True

            if restart:
                await self._hand_over()
                continue

            if exited in done or gone:
                code = await child.process.wait()
                if code == 0:
                    logger.info(f"{child} exited, stopping")
                    return 0
                if code == constants.EXIT_TARGET_ERROR:
                    logger.error(f"{child} could not find what to run, stopping")
                    return code
                logger.error(f"{child} exited with code {code}")
                return None

    def _handle_message(self, message: dict[str, Any], fds: list[int]) -> str | None:
        """
        Handle a message which can arrive at any time

        Returns ``RESTART`` if the child asked for a restart.
        """
        kind = message["type"]
        if kind == "listeners":
            for key, fd in zip(message["names"], fds):
                previous = self.listeners.pop(key, None)
                if previous is not None:
                    previous.close()
                self.listeners[key] = socket.socket(fileno=fd)
                logger.info(f"Keeping listener {key}")
            return None

        # Nothing else will use what came with it
        for fd in fds:
            os.close(fd)
        if kind == RESTART:
            return RESTART
        return None

    async def _stop(self, child: Child) -> int:
        """
        Ask the child to shut down, and kill it if it takes too long
        """
        logger.info(f"Stopping {child}")
        if child.process.returncode is None:
            child.process.send_signal(signal.SIGTERM)
        try:
            return await asyncio.wait_for(
                child.process.wait(), constants.SHUTDOWN_TIMEOUT * 4
            )
        except asyncio.TimeoutError:
            logger.error(f"{child} did not stop, killing it")
            child.process.kill()
            return await child.process.wait()

    async def _expect(
        self, child: Child, kind: str
    ) -> tuple[dict[str, Any], list[int]] | None:
        """
        Wait for a message of a given type from a child, other than the other
        messages which can arrive at any time

        Returns None if the child exits, fails or takes too long.
        """
        try:
            async with asyncio.timeout(constants.HANDOVER_TIMEOUT):
                while True:
                    exited = asyncio.ensure_future(child.process.wait())
                    message = asyncio.ensure_future(child.channel.receive())
                    try:
                        await asyncio.wait(
                            {exited, message}, return_when=asyncio.FIRST_COMPLETED
                        )
                    finally:
                        for future in (exited, message):
                            future.cancel()

                    if not message.done() or message.cancelled():
                        return None
                    received, fds = message.result()
                    if received["type"] == kind:
                        return received, fds
                    if received["type"] in ("failed", "closed"):
                        return None
                    self._handle_message(received, fds)
        except TimeoutError:
            logger.error(f"{child} took too long")
            return None

    async def _hand_over(self):
        """
        Replace the current child with a new one which takes over its connections
        """
        old = self.current
        if not self._target_exists():
            logger.error(f"Not restarting, carrying on with {old}")
            return
        logger.info(f"Restarting, asking {old} to freeze")
        try:
            old.channel.send({"type": "freeze"})
        except OSError:
            logger.error(f"Could not reach {old}")
            return

        # Wait for the old child to freeze its state and connections
        frozen = await self._expect(old, "frozen")
        if frozen is None:
            logger.error(f"{old} could not freeze, not restarting")
            try:
                old.channel.send({"type": "abort"})
            except OSError:
                pass
            return
        message, fds = frozen

        # Start the new child with the frozen state and sockets and wait for it
        sockets = dict(zip(message["names"], fds))
        new = None
        ready = None
        try:
            new = await self._spawn(message["payload"], sockets)
            ready = await self._expect(new, "ready")
        finally:
            for fd in fds:
                os.close(fd)

        # If the new child did not start, kill it and the old child carries on
        if ready is None:
            logger.error(f"{new} did not start, carrying on with {old}")
            if new.process.returncode is None:
                new.process.kill()
            await new.process.wait()
            old.channel.send({"type": "abort"})
            return

        logger.info(f"{new} is ready, stopping {old}")
        old.channel.send({"type": "commit"})
        self.current = new
        try:
            await asyncio.wait_for(old.process.wait(), constants.SHUTDOWN_TIMEOUT)
        except asyncio.TimeoutError:
            logger.error(f"{old} did not exit, killing it")
            old.process.kill()
            await old.process.wait()
        old.channel.close()
