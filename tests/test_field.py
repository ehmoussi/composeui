"""`field`, which declares a child view with the options that its parent reads."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any

import attrs
import pytest

from composeui.core._views.base import FilledView, filled_view, filled_views
from composeui.core.view import (
    ConsoleView,
    Fill,
    HorizontalView,
    InputView,
    MainView,
    RecordTableView,
    child,
    define_view,
    field,
    grid_cell,
)

if TYPE_CHECKING:
    from pathlib import Path


@attrs.define
class _Run:
    name: str = ""


@define_view
class _RunRow(HorizontalView):
    note: InputView = field(InputView)
    log: ConsoleView = field(
        child(ConsoleView, max_lines=5), fill=Fill(minimum_height=600), stretch=3, omit=True
    )
    runs: RecordTableView[_Run] = field(RecordTableView[_Run], stretch=2)


@define_view
class _RunView(MainView):
    row: _RunRow = field(_RunRow, fill=True)
    draft: InputView = field(InputView, omit=True)


@define_view
class _SavedDraftView(_RunView):
    draft: InputView = field(child(InputView, text="Draft"), omit=False)


@define_view
class _StillOmittedView(_RunView):
    draft: InputView = field(child(InputView, text="Draft"))


def _saved(view: MainView, folder: Path) -> str:
    path = folder / "study.json"
    view.save_state(path)
    return path.read_text(encoding="utf-8")


def _fields(saved: str) -> dict[str, Any]:
    """Get every object of `saved` that holds a field of `_RunView`, merged."""
    found: dict[str, Any] = {}

    def keep(item: dict[str, Any]) -> dict[str, Any]:
        found.update(item)
        return item

    json.loads(saved, object_hook=keep)
    return found


def test_the_options_of_a_field_work_together(tmp_path: Path) -> None:
    view = _RunView()
    row = view.row

    assert filled_view(view) == FilledView(row, None)
    assert filled_views(row) == [FilledView(row.log, 600)]
    assert row.stretched_views == [(row.note, 1), (row.log, 3), (row.runs, 2)]
    assert row.log.max_lines == 5
    fields = _fields(_saved(view, tmp_path))
    assert "note" in fields
    assert "log" not in fields


def test_each_parent_builds_its_own_view() -> None:
    first, second = _RunView(), _RunView()

    assert first.draft is not second.draft
    assert first.row.log is not second.row.log


def test_a_field_given_again_keeps_the_options_that_it_leaves_out(tmp_path: Path) -> None:
    assert "draft" not in _fields(_saved(_StillOmittedView(), tmp_path))
    assert "draft" in _fields(_saved(_SavedDraftView(), tmp_path))


@pytest.mark.parametrize(
    "given",
    [InputView(), grid_cell((0, 0), InputView)],
    ids=["a view already built", "another field"],
)
def test_a_field_refuses_what_builds_no_view(given: InputView) -> None:
    with pytest.raises(TypeError, match=rf"needs a view class .* not a {type(given).__name__}"):
        field(given, stretch=2)
