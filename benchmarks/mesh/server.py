"""The bytes, the memory, and the CPU time of an app's server, for `measure.py`.

It comes from the measures of the study (`benchmarks/simulation/measure.py`).
"""

from __future__ import annotations

import asyncio
import contextlib
import os
import re
import subprocess
import threading
from pathlib import Path
from typing import Any

TICKS = os.sysconf("SC_CLK_TCK")
MIB = 1024 * 1024


class Proxy:
    """Pass the bytes between the browser and the server, and count them."""

    def __init__(self, port: int) -> None:
        self.server_port, self.port, self.count = port, 0, 0
        ready = threading.Event()
        self._loop = asyncio.new_event_loop()

        async def start() -> None:
            server = await asyncio.start_server(self._connect, "127.0.0.1", 0)
            self.port = server.sockets[0].getsockname()[1]
            ready.set()

        def run() -> None:
            self._loop.run_until_complete(start())
            self._loop.run_forever()

        threading.Thread(target=run, daemon=True).start()
        ready.wait()

    async def _connect(self, reader: Any, writer: Any) -> None:
        to_reader, to_writer = await asyncio.open_connection("localhost", self.server_port)
        await asyncio.gather(self._pass(reader, to_writer), self._pass(to_reader, writer))

    async def _pass(self, reader: Any, writer: Any) -> None:
        with contextlib.suppress(OSError):
            while data := await reader.read(65536):
                self.count += len(data)
                writer.write(data)
                await writer.drain()
        with contextlib.suppress(OSError, RuntimeError):
            writer.close()


# --- The server's processes ---------------------------------------------------------------------


def get_processes(root: int) -> list[int]:
    """Get the server's processes: `root` and all that descend from it."""
    parents = {}
    for folder in Path("/proc").iterdir():
        if folder.name.isdigit():
            with contextlib.suppress(OSError):
                stat = (folder / "stat").read_text().rpartition(")")[2].split()
                parents[int(folder.name)] = int(stat[1])
    found = [root]
    for process in found:
        found += [child for child, parent in parents.items() if parent == process]
    return found


def memory(root: int) -> float:
    """Get the PSS of the server's processes, in MiB."""
    total = 0
    for process in get_processes(root):
        with contextlib.suppress(OSError):
            for line in Path(f"/proc/{process}/smaps_rollup").read_text().splitlines():
                if line.startswith("Pss:"):
                    total += int(line.split()[1]) * 1024
    return total / MIB


def cpu(root: int) -> float:
    """Get the CPU time of the server's processes, in seconds, those that ended included."""
    total = 0
    for process in get_processes(root):
        with contextlib.suppress(OSError):
            stat = Path(f"/proc/{process}/stat").read_text().rpartition(")")[2].split()
            total += sum(int(ticks) for ticks in stat[11:15])  # its own, then its ended children's
    return total / TICKS


def direct_bytes(root: int, port: int) -> int:
    """Count the bytes of the open connections that the page has with other ports than `port`.

    An app can give each session a port, which the proxy doesn't see.
    """
    own = {f"pid={process}," for process in get_processes(root)}
    show = ["ss", "--tcp", "--numeric", "--no-header"]
    listening = subprocess.run(
        [*show, "--listening", "--processes"], capture_output=True, text=True, check=True
    ).stdout.splitlines()
    ports = {
        line.split()[3].rpartition(":")[2]
        for line in listening
        if any(process in line for process in own)
    } - {str(port)}
    if not ports:
        return 0
    lines = subprocess.run(
        [*show, "--info", "--oneline", "state", "established"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.splitlines()
    return sum(
        int(count)
        for line in lines
        if line.split()[2].rpartition(":")[2] in ports  # the server's end of the connection
        for count in re.findall(r"bytes_(?:acked|received):(\d+)", line)
    )
