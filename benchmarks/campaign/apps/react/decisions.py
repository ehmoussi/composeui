"""The decisions of a team on the runs of a campaign: kept in a file, and told to every page."""

from __future__ import annotations

import asyncio
import sqlite3
from typing import TYPE_CHECKING, Literal, NamedTuple

from fastapi import WebSocketDisconnect, status
from pydantic import BaseModel, TypeAdapter, ValidationError

if TYPE_CHECKING:
    from pathlib import Path
    from typing import Self

    from fastapi import WebSocket

Decision = Literal["", "Kept", "Rejected"]

#: seconds between two messages to a page: what changes meanwhile goes in one message
PACE = 0.1
#: seconds without a change before a message that is empty: a page that gets none for longer knows
#: that the network is cut, which closes no connection
HEARTBEAT = 2.0

SCHEMA = """
CREATE TABLE IF NOT EXISTS decisions (
    campaign INTEGER, run INTEGER, decision TEXT NOT NULL, stamp TEXT NOT NULL,
    PRIMARY KEY (campaign, run)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS pages (page TEXT PRIMARY KEY, received INTEGER NOT NULL) WITHOUT ROWID;
"""


class Mark(NamedTuple):
    """What a run has. The stamp names the change that gave it, and `Undo` gives it back."""

    decision: Decision = ""
    stamp: str = ""


class Change(BaseModel):
    """A change that a page asks for, with its number in this page, from 1."""

    number: int
    run: int
    decision: Decision
    stamp: str
    #: for `Undo`: the stamp that the run must still have
    expected: str | None = None


class Message(BaseModel):
    """What a page learns."""

    #: the run, its decision, and its stamp
    marks: list[tuple[int, str, str]]
    #: the number of the last change of this page that the server has
    received: int
    #: the numbers of the changes that were refused, as another page had changed their run
    refused: list[int]
    #: what each run had before the change of this number
    previous: dict[int, Mark]


CHANGES = TypeAdapter(list[Change])


class DecisionStore:
    """The file of the decisions. A write takes well under a millisecond: no thread is needed."""

    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self._database = sqlite3.connect(path)
        self._database.execute("PRAGMA journal_mode = WAL")
        self._database.execute("PRAGMA synchronous = NORMAL")
        self._database.executescript(SCHEMA)

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_: object) -> None:
        self._database.close()

    def read_marks(self, campaign: int) -> dict[int, Mark]:
        rows = self._database.execute(
            "SELECT run, decision, stamp FROM decisions WHERE campaign = ?", (campaign,)
        )
        return {run: Mark(decision, stamp) for run, decision, stamp in rows}

    def read_received(self, page: str) -> int:
        row = self._database.execute("SELECT received FROM pages WHERE page = ?", (page,))
        return next(row, (0,))[0]

    def write(self, campaign: int, marks: dict[int, Mark], page: str, received: int) -> None:
        with self._database:
            self._database.executemany(
                "INSERT OR REPLACE INTO decisions VALUES (?, ?, ?, ?)",
                [(campaign, run, *mark) for run, mark in marks.items()],
            )
            self._database.execute("INSERT OR REPLACE INTO pages VALUES (?, ?)", (page, received))


class Member:
    """A page that is connected, and what it does not know yet."""

    def __init__(self, page: str, received: int, runs: set[int]) -> None:
        self.page = page
        self.received = received
        self.runs = runs
        self.refused: list[int] = []
        self.previous: dict[int, Mark] = {}
        self.has_news = asyncio.Event()

    def tell(self, runs: set[int]) -> None:
        self.runs |= runs
        self.has_news.set()

    def take_message(self, marks: dict[int, Mark]) -> Message:
        """Get the news. They hold the last decision of each run, whatever came in between."""
        message = Message(
            marks=[(run, *marks[run]) for run in self.runs],
            received=self.received,
            refused=self.refused,
            previous=self.previous,
        )
        self.runs, self.refused, self.previous = set(), [], {}
        self.has_news.clear()
        return message


class Team:
    """The pages open on a campaign. It lives in the memory of the only process of the server."""

    def __init__(self, store: DecisionStore, campaign: int) -> None:
        self._store = store
        self._campaign = campaign
        self._marks = store.read_marks(campaign)
        self._members: set[Member] = set()

    async def serve(self, websocket: WebSocket, page: str) -> None:
        """Talk with a page until it leaves."""
        await websocket.accept()
        member = Member(page, self._store.read_received(page), set(self._marks))
        self._members.add(member)
        try:
            async with asyncio.TaskGroup() as tasks:
                telling = tasks.create_task(self._tell(websocket, member))
                await self._listen(websocket, member)
                telling.cancel()
        except* WebSocketDisconnect:
            pass  # it left while the server was writing to it
        finally:
            self._members.discard(member)

    async def _tell(self, websocket: WebSocket, member: Member) -> None:
        while True:
            await websocket.send_text(member.take_message(self._marks).model_dump_json())
            await asyncio.sleep(PACE)
            try:
                async with asyncio.timeout(HEARTBEAT):
                    await member.has_news.wait()
            except TimeoutError:
                pass

    async def _listen(self, websocket: WebSocket, member: Member) -> None:
        async for text in websocket.iter_text():
            try:
                self._apply(CHANGES.validate_json(text), member)
            except ValidationError:
                await websocket.close(status.WS_1007_INVALID_FRAME_PAYLOAD_DATA)

    def _apply(self, changes: list[Change], member: Member) -> None:
        """Apply the changes in their order. The last one on a run wins, whoever asks for it."""
        written: dict[int, Mark] = {}
        # a page sends again what it is not sure of: another connection of its own can have
        # brought these changes since this one opened
        received = max(member.received, self._store.read_received(member.page))
        for change in changes:
            if change.number <= received or not 1 <= change.run <= self._campaign:
                continue
            received = change.number
            before = written.get(change.run) or self._marks.get(change.run, Mark())
            if change.expected is not None and change.expected != before.stamp:
                member.refused.append(change.number)
                continue
            member.previous[change.number] = before
            written[change.run] = Mark(change.decision, change.stamp)
        self._store.write(self._campaign, written, member.page, received)
        self._marks |= written
        member.received = received
        for one in self._members:
            if one is member or written:
                one.tell(set(written))
