"""The networks of `SPEC.md`: a relay between the browser and the server, which slows them."""

from __future__ import annotations

import asyncio
import contextlib
import threading
from dataclasses import dataclass


@dataclass(frozen=True)
class Network:
    #: seconds for a message to go and for its answer to come
    round_trip: float = 0.0
    #: bytes per second in each direction, for all the connections together, 0 for no limit
    rate: float = 0.0


NETWORKS = {
    "Local": Network(),
    "Site": Network(0.050, 50e6 / 8),
    "Far": Network(0.150, 10e6 / 8),
}
#: bytes read at once: small, so that two connections share the rate
CHUNK = 16_384


class Relay:
    """Give `url`, which reaches the server on `port` through `network`. One relay for each page."""

    def __init__(self, port: int, network: Network) -> None:
        self.port = port
        self.network = network
        #: the bytes sent to the server, and those that it sent
        self.sent = [0, 0]
        self._free = [0.0, 0.0]
        self._loop = asyncio.new_event_loop()
        self._open = asyncio.Event()
        self._open.set()
        started = threading.Event()
        self._thread = threading.Thread(target=self._run, args=(started,), daemon=True)
        self._thread.start()
        started.wait()

    def _run(self, started: threading.Event) -> None:
        asyncio.set_event_loop(self._loop)
        server = self._loop.run_until_complete(asyncio.start_server(self._join, "127.0.0.1", 0))
        self.url = f"http://localhost:{server.sockets[0].getsockname()[1]}"
        started.set()
        self._loop.run_forever()

    def close(self) -> None:
        asyncio.run_coroutine_threadsafe(self._leave(), self._loop).result()
        self._loop.call_soon_threadsafe(self._loop.stop)
        self._thread.join()

    async def _leave(self) -> None:
        tasks = asyncio.all_tasks() - {asyncio.current_task()}
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    def cut(self, *, off: bool) -> None:
        """Stop the network, as when a cable is out: nothing passes, and no connection closes."""
        self._loop.call_soon_threadsafe(self._open.clear if off else self._open.set)

    async def _join(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        await self._open.wait()
        await asyncio.sleep(self.network.round_trip)  # the connection opens
        try:
            upstream, server = await asyncio.open_connection("127.0.0.1", self.port)
        except OSError:
            writer.close()
            return
        await asyncio.gather(
            self._pass(reader, server, 0), self._pass(upstream, writer, 1), return_exceptions=True
        )

    async def _pass(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter, way: int
    ) -> None:
        """Send what `reader` gives, later. What is on its way does not hold the next bytes."""
        late: asyncio.Queue[tuple[float, bytes]] = asyncio.Queue()

        async def deliver() -> None:
            while True:
                due, content = await late.get()
                await asyncio.sleep(due - self._loop.time())
                await self._open.wait()
                if not content:
                    break
                writer.write(content)
                await writer.drain()

        delivering = asyncio.ensure_future(deliver())
        try:
            while content := await reader.read(CHUNK):
                self.sent[way] += len(content)
                now = self._loop.time()
                if self.network.rate:
                    start = max(now, self._free[way])
                    self._free[way] = now = start + len(content) / self.network.rate
                    await asyncio.sleep(start - self._loop.time())
                late.put_nowait((now + self.network.round_trip / 2, content))
        except OSError:
            pass
        late.put_nowait((self._loop.time() + self.network.round_trip / 2, b""))
        with contextlib.suppress(OSError):
            await delivering
        writer.close()
