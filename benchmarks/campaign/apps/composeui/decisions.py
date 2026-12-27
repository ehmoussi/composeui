"""The decisions of the team: a SQLite database that every session shares."""

from __future__ import annotations

import os
import uuid
from pathlib import Path

import attrs
import composeui as cui


DATA = Path(os.environ.get("DATA", "."))


@attrs.frozen
class Decision:
    """What a run was decided, "" for nothing, and the change that decided it."""

    value: str = ""
    change: str = ""


@attrs.frozen
class Step:
    """A decision of a page that changed a run, for its "Undo" and its "Redo"."""

    run: int
    before: Decision
    after: Decision


class Decisions(cui.SqliteTable):
    create = """
        CREATE TABLE decision(
            campaign INTEGER NOT NULL,
            run INTEGER NOT NULL,
            value TEXT NOT NULL CHECK (value IN ('', 'Kept', 'Rejected')),
            change TEXT NOT NULL,
            PRIMARY KEY (campaign, run)
        ) WITHOUT ROWID;
    """

    def of(self, campaign: int) -> dict[int, str]:
        """Get the runs that are kept or rejected."""
        with self.reading() as db:
            query = "SELECT run, value FROM decision WHERE campaign = ? AND value <> ''"
            return dict(db.execute(query, (campaign,)).fetchall())

    def decide(self, campaign: int, run: int, value: str) -> Step | None:
        """Decide on a run; None when it has this decision already."""
        with self.connection():
            before = self._get(campaign, run)
            if before.value == value:
                return None
            step = Step(run, before, Decision(value, uuid.uuid4().hex))
            self._set(campaign, run, step.after)
        return step

    def replace(self, campaign: int, run: int, old: Decision, new: Decision) -> bool:
        """Put `new` in the place of `old`, unless someone changed the run since.

        The change goes back with the value: the step before `old` then finds its own.
        """
        with self.connection():
            if self._get(campaign, run) != old:
                return False
            self._set(campaign, run, new)
        return True

    def _get(self, campaign: int, run: int) -> Decision:
        query = "SELECT value, change FROM decision WHERE campaign = ? AND run = ?"
        return self.fetch_one(Decision, query, (campaign, run)) or Decision()

    def _set(self, campaign: int, run: int, decision: Decision) -> None:
        with self.connection() as db:
            db.execute(
                "INSERT INTO decision(campaign, run, value, change) VALUES (?, ?, ?, ?)"
                " ON CONFLICT DO UPDATE SET value = excluded.value, change = excluded.change",
                (campaign, run, decision.value, decision.change),
            )


class TeamDatabase(cui.SqliteDatabase):
    decisions = cui.table(Decisions)


class ExplorerModel(cui.DatabaseModel):
    team = cui.shared(TeamDatabase, location=lambda: DATA / "decisions.sqlite")
