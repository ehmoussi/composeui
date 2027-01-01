"""Tests of the numbers and the arrays of NumPy that a study or its database holds."""

from __future__ import annotations

import json
import logging
import subprocess
import sys
from typing import TYPE_CHECKING, Any, Optional, cast

import attrs
import pytest

pytest.importorskip("numpy")

import numpy as np
import numpy.typing as npt

from composeui.core import _json
from composeui.core._views import main as main_module
from composeui.core._views.base import CONVERTER
from composeui.core.model import InvalidStateError
from composeui.core.view import MainView, define_view

if TYPE_CHECKING:
    from pathlib import Path


@define_view
class _MeasuresMainView(MainView):
    best: np.int64 = np.int64(0)
    ratio: Optional[np.float32] = None
    is_valid: np.bool_ = np.bool_(0)
    some_integer: Optional[np.integer[Any]] = None
    values: npt.NDArray[np.float32] = attrs.field(factory=lambda: np.zeros(0, np.float32))
    grid: Optional[npt.NDArray[np.floating[Any]]] = None
    names: Optional[np.ndarray[Any, Any]] = None
    whole: Optional[npt.NDArray[np.int64]] = None
    levels: list[float] = attrs.Factory(list)
    anything: Any = None


def _saved_and_opened(main_view: MainView, path: Path) -> _MeasuresMainView:
    main_view.save_state(path)
    opened = _MeasuresMainView()
    opened.load_state(path)
    return opened


def test_numbers_open_as_the_type_of_their_field(tmp_path: Path) -> None:
    opened = _saved_and_opened(
        _MeasuresMainView(
            best=np.int64(3),
            ratio=np.float32(0.5),
            is_valid=np.bool_(1),
            some_integer=np.int32(7),
        ),
        tmp_path / "study",
    )
    numbers = [opened.best, opened.ratio, opened.is_valid]
    assert numbers == [3, 0.5, True]
    assert [type(number) for number in numbers] == [np.int64, np.float32, np.bool_]
    assert opened.some_integer == 7


def test_arrays_open_as_they_were_saved(tmp_path: Path) -> None:
    grid = np.arange(12.0).reshape(3, 4) / 7
    main_view = _MeasuresMainView(
        values=np.array([1.1, np.nan, -2], np.float32),
        grid=grid,
        names=np.array(["a", "b"]),
        anything={"kept": np.array([1, 2])},
    )
    opened = _saved_and_opened(main_view, tmp_path / "study")
    np.testing.assert_array_equal(opened.values, main_view.values)
    assert opened.values.dtype == np.float32
    assert opened.grid is not None
    assert opened.names is not None
    np.testing.assert_array_equal(opened.grid, grid)
    np.testing.assert_array_equal(opened.names, ["a", "b"])
    assert opened.anything == {"kept": [1, 2]}  # no type says that it was an array


@pytest.mark.parametrize("shape", [(0,), (3, 0), (5,), (7,), (8,), (2, 3), (3, 8), (2, 2, 4)])
def test_an_array_written_in_pieces_is_json_s_lists(
    monkeypatch: pytest.MonkeyPatch, shape: tuple[int, ...]
) -> None:
    monkeypatch.setattr(_json, "_NUMBERS_AT_ONCE", 3)
    array = np.arange(np.prod(shape)).reshape(shape)
    data = {"before": 1, "array": array, np.int64(2): [array, "after"]}
    expected = {"before": 1, "array": array.tolist(), "2": [array.tolist(), "after"]}
    assert json.loads(_json.write_json(data)) == expected


def test_an_array_is_written_in_pieces_that_let_the_window_answer() -> None:
    pieces = list(_json._array_pieces(np.zeros((25_000, 2))))  # noqa: SLF001 (the length of each hold of Python's lock)
    assert max(piece.count(",") for piece in pieces) < 2 * _json._NUMBERS_AT_ONCE  # noqa: SLF001 (same)


def test_a_change_in_an_array_is_an_unsaved_change_and_its_undo_is_none() -> None:
    main_view = _MeasuresMainView(grid=np.zeros((2, 3)))
    main_view._mark_saved()  # noqa: SLF001 (as the app's start does)
    assert main_view.grid is not None
    main_view.grid[1, 2] = 5  # in place
    assert main_view.has_unsaved_changes()
    main_view.grid[1, 2] = 0
    assert not main_view.has_unsaved_changes()
    main_view.grid = np.zeros((3, 2))
    assert main_view.has_unsaved_changes()


def test_what_the_autosave_writes_is_a_copy_of_the_array() -> None:
    main_view = _MeasuresMainView(grid=np.zeros(3))
    data = main_view.state_data()
    assert main_view.grid is not None
    main_view.grid[0] = 5  # by the app, while the autosave's thread writes
    assert data["grid"].tolist() == [0, 0, 0]


@pytest.mark.parametrize(
    "value",
    [
        np.array(["2026-12-31"], "datetime64[D]"),
        np.array([1j]),
        np.array([1], np.longdouble),
        np.array([b"text"]),
        np.array([1, 2]).view(np.ma.MaskedArray),  # its mask would be lost
    ],
)
def test_an_array_that_json_can_t_hold_is_refused(tmp_path: Path, value: Any) -> None:
    main_view = _MeasuresMainView(anything=value)
    with pytest.raises(TypeError, match=r"^anything can't be saved: "):
        main_view.save_state(tmp_path / "study")


@pytest.mark.parametrize(
    ("name", "value", "reason"),
    [
        ("best", np.array([1, 2]), "isn't a number"),
        ("whole", np.array([np.nan]), "cannot convert float NaN to integer"),
        ("levels", np.eye(2), r"expected float @ levels\[0\]"),
    ],
)
def test_an_array_that_its_field_couldn_t_open_isn_t_saved(
    tmp_path: Path, name: str, value: Any, reason: str
) -> None:
    main_view = _MeasuresMainView()
    setattr(main_view, name, value)
    with pytest.raises(TypeError, match=rf"^{name} can't be saved: .*{reason}"):
        main_view.save_state(tmp_path / "study")


def test_an_array_opens_in_a_field_of_another_type_that_takes_it(tmp_path: Path) -> None:
    main_view = _MeasuresMainView(
        whole=cast("Any", np.array([1.0, 2.0])), levels=cast("Any", np.arange(3))
    )
    opened = _saved_and_opened(main_view, tmp_path / "study")
    assert opened.whole is not None
    assert (opened.whole.tolist(), opened.whole.dtype) == ([1, 2], np.int64)
    assert opened.levels == [0.0, 1.0, 2.0]


@pytest.mark.parametrize(("name", "value"), [("best", "x"), ("best", [1]), ("values", "x")])
def test_a_study_with_another_value_for_a_number_or_an_array_doesn_t_open(
    tmp_path: Path, name: str, value: object
) -> None:
    path = tmp_path / "study"
    _MeasuresMainView().save_state(path)
    data = json.loads(path.read_text())
    data["views"][name] = value
    path.write_text(json.dumps(data))
    with pytest.raises(InvalidStateError):
        _MeasuresMainView().load_state(path)


@define_view
class _DatesMainView(MainView):
    dates: Optional[npt.NDArray[np.datetime64]] = None
    day: Optional[np.datetime64] = None
    masked: Optional[np.ma.MaskedArray[Any, Any]] = None


def test_the_start_warns_of_the_values_of_numpy_that_json_can_t_hold(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setattr(main_module, "_WARNED", set())
    caplog.set_level(logging.WARNING)
    for view_cls in (_MeasuresMainView, _DatesMainView):  # as an app's start does
        CONVERTER.get_unstructure_hook(view_cls, cache_result=False)
    assert [record.getMessage().partition(",")[0] for record in caplog.records] == [
        "_DatesMainView.dates can hold a datetime64",
        "_DatesMainView.day can hold a datetime64",
        "_DatesMainView.masked can hold a MaskedArray",
    ]


@pytest.mark.parametrize("dtype", ["float64", "float32", "int64"])
def test_a_list_set_again_with_numpy_s_numbers_is_no_change(dtype: str) -> None:
    """The file would be the same, so New must not ask to discard changes."""
    numbers = np.linspace(0, 1000, 20_000).astype(dtype)
    main_view = _MeasuresMainView(anything=numbers.tolist())
    main_view._mark_saved()  # noqa: SLF001 (as Save does)

    main_view.anything = list(numbers)
    assert not main_view.has_unsaved_changes()

    main_view.anything = [*numbers[:-1], numbers[-1] + 1]
    assert main_view.has_unsaved_changes()


def test_a_number_that_misses_is_the_same_whatever_its_bits() -> None:
    missing = [np.float64("nan"), -np.float64("nan")]
    first, second = (_json.digest_json([1.0] * 10_000 + [number]) for number in missing)
    assert first == second


#: NumPy is imported once a database is open, as an app's job can do
_NUMBERS_IN_SQLITE = """
import sqlite3
import sys
from pathlib import Path
from types import MappingProxyType

from composeui.core.sqlitemodel import (
    DatabaseModel, SqliteDatabase, SqliteTable, per_session, table
)
from composeui.core.study import open_study, save_study
from composeui.core.view import MainView

class Runs(SqliteTable):
    create = "CREATE TABLE run(value);"

class Database(SqliteDatabase):
    runs = table(Runs)

class RunsModel(DatabaseModel):
    study = per_session(Database)

def migrate(db):
    db.execute("INSERT INTO run VALUES (?)", (np.int64(5),))

class NewerDatabase(Database):
    schema_version = 2
    migrations = MappingProxyType({1: migrate})

class NewerModel(DatabaseModel):
    study = per_session(NewerDatabase)

path = Path(sys.argv[1])
model = RunsModel()
save_study(MainView(), model, path)
assert "numpy" not in sys.modules

import numpy as np

sqlite3.register_adapter(np.int16, lambda number: f"the app's {number}")
if sys.argv[2] == "migration":
    newer = NewerModel()
    open_study(MainView(), newer, path)
    print(newer.study.runs.fetch_column("SELECT value FROM run"))
    newer.close()

values = [np.int64(3), np.uint8(3), np.float32(0.5), np.float64(0.25), np.bool_(1), np.int16(7)]
with model.study.connection() as db:
    db.executemany("INSERT INTO run VALUES (?)", [(value,) for value in values])
with model.study.reading() as db:
    print([value for (value,) in db.execute("SELECT value FROM run")])
    print(*db.execute("SELECT count(*) FROM run WHERE value = ?", (np.int32(3),)).fetchone())
model.close()
"""


@pytest.mark.parametrize("first", ["query", "migration"])
def test_a_database_holds_the_numbers_of_numpy_as_numbers(tmp_path: Path, first: str) -> None:
    """SQLite takes the bytes of an ``int64`` without an error, and finds it no more."""
    # in a process of its own: an adapter of `sqlite3` stays for the tests that follow
    run = subprocess.run(  # noqa: S603 (this file's own script)
        [sys.executable, "-c", _NUMBERS_IN_SQLITE, str(tmp_path / "study"), first],
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )

    assert run.returncode == 0, run.stderr
    lines = ['[3, 3, 0.5, 0.25, 1, "the app\'s 7"]', "2"]
    assert run.stdout.splitlines() == (["[5]", *lines] if first == "migration" else lines)
