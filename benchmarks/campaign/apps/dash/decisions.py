"""The decisions of the team, in a SQLite file: each change is a row, and the last one wins."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from typing import TYPE_CHECKING, TypedDict

if TYPE_CHECKING:
    from pathlib import Path

_SCHEMA = """
CREATE TABLE IF NOT EXISTS changes (
    version INTEGER PRIMARY KEY AUTOINCREMENT,
    size TEXT NOT NULL,
    run INTEGER NOT NULL,
    decision TEXT NOT NULL CHECK (decision IN ('Kept', 'Rejected', '')),
    page TEXT NOT NULL,
    number INTEGER NOT NULL,
    UNIQUE (page, number)
);
CREATE INDEX IF NOT EXISTS changes_of_a_run ON changes (size, run, version);
"""
#: the last change of each run after a version, so that a new page gets one row for each run
_SINCE = """
SELECT max(version) AS version, size, run, decision, page, number FROM changes
WHERE version > ? GROUP BY size, run ORDER BY version
"""
_IS_SAVED = "SELECT 1 FROM changes WHERE page = ? AND number = ?"
_IS_CHANGED_BY_OTHERS = """
SELECT 1 FROM changes WHERE size = ? AND run = ? AND page != ?
AND version > (SELECT version FROM changes WHERE page = ? AND number = ?)
"""


class Request(TypedDict):
    """A decision that a page asks for. Its number grows with each one of the page."""

    number: int
    size: str
    run: int
    decision: str
    #: for "Undo", the number of the decision that it takes back
    undoes: int | None


class Change(TypedDict):
    """A decision that the server has taken. The versions grow with the time."""

    version: int
    size: str
    run: int
    decision: str
    page: str
    number: int


class Decisions:
    """The decisions of a file, for any number of threads and of processes."""

    def __init__(self, path: Path) -> None:
        self._path = path
        with closing(self._connect()) as connection:
            connection.execute("PRAGMA journal_mode = WAL")
            connection.executescript(_SCHEMA)

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self._path, timeout=10, isolation_level=None)
        connection.row_factory = sqlite3.Row
        return connection

    def since(self, version: int) -> list[Change]:
        """Get the last change of each run that changed after `version`."""
        with closing(self._connect()) as connection:
            return [dict(row) for row in connection.execute(_SINCE, (version,))]  # type: ignore[misc]

    def save(self, page: str, requests: list[Request]) -> list[int]:
        """Save the decisions of a page in their order, and give the numbers of those refused.

        A page sends a decision again until it gets the answer: the second time changes nothing.
        "Undo" is refused when another page has changed the run since the decision to take back.
        """
        refused = []
        with closing(self._connect()) as connection:
            connection.execute("BEGIN IMMEDIATE")
            for request in requests:
                if connection.execute(_IS_SAVED, (page, request["number"])).fetchone():
                    continue
                run = (request["size"], request["run"])
                undone = (page, page, request["undoes"])
                if connection.execute(_IS_CHANGED_BY_OTHERS, (*run, *undone)).fetchone():
                    refused.append(request["number"])
                    continue
                connection.execute(
                    "INSERT INTO changes (size, run, decision, page, number)"
                    " VALUES (?, ?, ?, ?, ?)",
                    (*run, request["decision"], page, request["number"]),
                )
            connection.execute("COMMIT")
        return refused
