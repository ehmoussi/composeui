"""Tests for the changes that aren't the user's: a study without unsaved changes stays so.

A job started with the study makes them here; another session's write to a shared database does
the same (`tests/test_shared_database.py`).
"""

from __future__ import annotations

import itertools
import json
import logging
import re
import threading
from abc import ABC, abstractmethod
from datetime import date
from typing import TYPE_CHECKING, Any, Callable, NamedTuple, Optional, Protocol, cast

import attrs
import pytest
from attrs import Factory
from hypothesis import example, given
from hypothesis import strategies as st
from typing_extensions import override

from composeui.core._views import main as main_module
from composeui.core._views.base import CONVERTER
from composeui.core.application import Application, ModelApplication
from composeui.core.jobs import starting_study
from composeui.core.model import InvalidStateError, Model
from composeui.core.reactivity import reactive, set_value, start_reactions
from composeui.core.study import UNSAVABLE_MESSAGE
from composeui.core.view import (
    OMIT,
    CheckBoxView,
    ComboBoxView,
    FloatInputView,
    InputView,
    LabelView,
    MainView,
    RecordTableView,
    SliderView,
    TableView,
    TreeView,
    VerticalView,
    child,
    define_view,
)

if TYPE_CHECKING:
    # for typing only: `_OddView` needs a type that its field can't read at run time
    from decimal import Decimal  # noqa: TC004
    from pathlib import Path


@define_view
class _StudyMainView(MainView):
    """A study of one field per kind, which counts how many times it's read whole."""

    reads = 0

    name: InputView = child(InputView)
    size: FloatInputView = child(FloatInputView, value=0.0)
    kind: ComboBoxView[str] = child(ComboBoxView[str], values={"a": "A", "b": "B"})
    rows: TableView = child(TableView, headers=["Text"])
    checked: CheckBoxView = child(CheckBoxView)
    status: LabelView = child(LabelView)  # not in the study

    @override
    def state_data(self) -> Any:
        type(self).reads += 1
        return super().state_data()


def _saved_main_view(name: str = "") -> _StudyMainView:
    main_view = _StudyMainView()
    main_view.name.text = name
    main_view._mark_saved()  # noqa: SLF001 (as Save and the app's start do)
    _StudyMainView.reads = 0
    return main_view


def _change(main_view: MainView, change: Callable[[], None]) -> None:
    """Call `change` as the callback of a job started with the study."""
    with starting_study(main_view.jobs):
        job = main_view.jobs.start(lambda _job: None)
    job.finished.connect(lambda _result: change())
    main_view.jobs.wait()


def test_a_callback_that_leaves_the_study_s_fields_as_they_are_doesn_t_read_it() -> None:
    """Reading it takes as long as it's large, and other sessions can write all the time."""
    main_view = _saved_main_view("Ada")

    def change() -> None:
        main_view.status.text = "3 runs"
        main_view.name.text = main_view.name.text.swapcase().swapcase()  # an equal text

    _change(main_view, change)

    assert main_view.status.text == "3 runs"
    assert _StudyMainView.reads == 0
    assert not main_view.has_unsaved_changes()
    _StudyMainView.reads = 0
    main_view.name.text = "Alice"  # the user's, later: no change is watched any more
    assert _StudyMainView.reads == 0


def test_another_thread_s_changes_don_t_read_the_study() -> None:
    """E.g. another web session, whose request changes its own views meanwhile."""
    main_view, other = _saved_main_view(), _saved_main_view()

    def change_other() -> None:
        thread = threading.Thread(target=setattr, args=(other.name, "text", "Bob"))
        thread.start()
        thread.join()

    _change(main_view, change_other)

    assert other.name.text == "Bob"
    assert _StudyMainView.reads == 0


def test_the_user_s_change_stays_unsaved_once_the_app_changes_another_field() -> None:
    main_view = _saved_main_view()
    main_view.name.text = "Alice"

    _change(main_view, lambda: setattr(main_view.kind, "value", "B"))

    assert main_view.has_unsaved_changes()


#: the ways to change the study: some through a field's hooks, one without them
_CHANGES: dict[str, Callable[[_StudyMainView, int], None]] = {
    "name": lambda view, n: setattr(view.name, "text", "xyz"[n]),
    "size": lambda view, n: setattr(view.size, "value", (0.0, -0.0, 1.0)[n]),
    "kind": lambda view, n: setattr(view.kind, "value", (None, "A", "B")[n]),
    "rows": lambda view, n: setattr(view.rows, "rows", [["x"]] * n),
    "checked": lambda view, n: set_value(view.checked, "is_checked", n > 0),
    "status": lambda view, n: setattr(view.status, "text", "xyz"[n]),
}
_some_changes = st.lists(
    st.tuples(st.sampled_from(sorted(_CHANGES)), st.integers(0, 2)), max_size=3
)


@given(user=_some_changes, app=_some_changes)
@example(user=[], app=[("size", 1)])  # 0.0, then -0.0: equal, but saved as other texts
@example(user=[], app=[("checked", 1)])  # set without the field's hooks
def test_the_app_s_changes_leave_the_study_saved_or_not_as_the_user_left_it(
    user: list[tuple[str, int]], app: list[tuple[str, int]]
) -> None:
    main_view = _saved_main_view()
    saved = main_view.state_data()
    for name, value in user:
        _CHANGES[name](main_view, value)
    was_unsaved = main_view.has_unsaved_changes()

    def change() -> None:
        for name, value in app:
            _CHANGES[name](main_view, value)

    _change(main_view, change)

    # the app can also set back what the user changed: nothing is left to save then. As texts:
    # 0.0 and -0.0 are equal
    is_as_saved = repr(main_view.state_data()) == repr(saved)
    assert main_view.has_unsaved_changes() == (was_unsaved and not is_as_saved)


def test_the_app_s_change_of_the_data_alone_leaves_the_study_saved() -> None:
    class CountedModel(Model):
        version = 0

        @property
        @override
        def data_version(self) -> int:
            return self.version

    app = ModelApplication(build_main_view=_StudyMainView, build_model=CountedModel)
    main_view, model = app.main_view, app.model
    main_view._mark_saved()  # noqa: SLF001 (as the app's start does)

    _change(main_view, lambda: setattr(model, "version", 1))
    assert not main_view.has_unsaved_changes()

    model.version = 2  # the user's
    _change(main_view, lambda: setattr(model, "version", 3))
    assert main_view.has_unsaved_changes()


def test_a_callback_that_waits_for_another_job_of_the_study_leaves_it_saved() -> None:
    main_view = _saved_main_view()

    def wait_for_another() -> None:
        _change(main_view, lambda: setattr(main_view.name, "text", "from the second"))
        main_view.kind.value = "B"

    _change(main_view, wait_for_another)

    assert main_view.name.text == "from the second"
    assert not main_view.has_unsaved_changes()


@define_view
class _FollowingMainView(_StudyMainView):
    runs = 0

    @reactive
    def follow(self) -> None:
        type(self).runs += 1
        set_value(self.checked, "is_checked", len(self.status.text) > 0)


def test_the_read_of_the_study_gives_a_reactive_method_no_input() -> None:
    main_view = _FollowingMainView()
    start_reactions(main_view)
    main_view._mark_saved()  # noqa: SLF001 (as the app's start does)
    _FollowingMainView.runs = 0

    # the method's change is the first of the study: it's read while the method runs
    _change(main_view, lambda: setattr(main_view.status, "text", "x"))

    assert main_view.checked.is_checked
    # again if the field that it set, which the read of the study read, were its input
    assert _FollowingMainView.runs == 1
    assert not main_view.has_unsaved_changes()


@define_view
class _OddView(LabelView):
    """A view outside the study, whose field's type can't be read at run time."""

    price: Optional[Decimal] = None


def test_a_callback_sets_a_view_whose_types_can_t_be_read() -> None:
    main_view, odd = _saved_main_view(), _OddView()

    def change() -> None:
        odd.price = None
        odd.text = "free"
        main_view.name.text = "x"

    _change(main_view, change)

    assert (odd.text, main_view.name.text) == ("free", "x")
    assert not main_view.has_unsaved_changes()


def test_a_study_that_can_t_be_read_counts_as_changed_and_lets_the_callback_go_on(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    main_view = _saved_main_view()

    def fail(_self: _StudyMainView) -> Any:
        msg = "no state"
        raise ValueError(msg)

    def change() -> None:
        main_view.name.text = "x"
        main_view.kind.value = "B"

    with monkeypatch.context() as patch, caplog.at_level(logging.ERROR):
        patch.setattr(_StudyMainView, "state_data", fail)
        _change(main_view, change)

    assert (main_view.name.text, main_view.kind.value) == ("x", "B")
    assert [record.getMessage() for record in caplog.records] == [
        "Reading the study before a change failed: it counts as changed"
    ]
    assert main_view.has_unsaved_changes()


@define_view
class _DayView(VerticalView):
    day: Optional[date] = None


@define_view
class _ChoiceMainView(MainView):
    start: _DayView = child(_DayView)
    best: SliderView = child(SliderView)
    tags: Any = None
    day: Optional[date] = None


def test_a_number_of_numpy_saves_and_opens_as_python_s(tmp_path: Path) -> None:
    np = pytest.importorskip("numpy")
    main_view = _ChoiceMainView()
    main_view._mark_saved()  # noqa: SLF001 (as the app's start does)
    main_view.best.value = np.argmax([1, 5, 2])
    assert main_view.has_unsaved_changes()

    main_view.save_state(tmp_path / "study")
    opened = _ChoiceMainView()
    opened.load_state(tmp_path / "study")
    assert (opened.best.value, type(opened.best.value)) == (1, int)


def test_a_study_that_can_t_be_saved_counts_as_changed_and_keeps_its_file(tmp_path: Path) -> None:
    main_view = _ChoiceMainView()
    main_view.save_state(tmp_path / "study")
    before = (tmp_path / "study").read_bytes()
    main_view._mark_saved()  # noqa: SLF001 (as Save does)

    main_view.tags = b"ab"
    assert main_view.has_unsaved_changes()
    with pytest.raises(TypeError, match=r"^tags can't be saved: bytes isn't"):
        main_view.save_state(tmp_path / "study")
    assert (tmp_path / "study").read_bytes() == before
    assert [file.name for file in tmp_path.iterdir()] == ["study"]


@pytest.mark.parametrize(
    ("name", "value"), [("day", "2026-12-31"), ("tags", {(1, 2): 3}), ("start.day", "2027")]
)
def test_a_value_that_the_study_s_converter_refuses_is_named(
    tmp_path: Path, name: str, value: Any
) -> None:
    main_view = _ChoiceMainView()
    main_view._mark_saved()  # noqa: SLF001 (as the app's start does)
    view = main_view.start if name == "start.day" else main_view
    setattr(view, name.rpartition(".")[2], value)
    assert main_view.has_unsaved_changes()
    with pytest.raises(TypeError, match=rf"^{re.escape(name)} can't be saved: "):
        main_view.save_state(tmp_path / "study")


def test_a_failure_of_the_app_s_own_state_data_is_told_as_the_study_s(tmp_path: Path) -> None:
    class _OwnStateMainView(MainView):
        @override
        def state_data(self) -> Any:
            msg = "no license"
            raise ValueError(msg)

    with pytest.raises(TypeError, match=r"^the study can't be saved: no license"):
        _OwnStateMainView().save_state(tmp_path / "study")


def test_save_tells_the_user_simply_and_the_log_which_field_can_t_be_saved(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    main_view = Application(build_main_view=_ChoiceMainView).main_view
    main_view.state_filepath = tmp_path / "study"
    main_view.tags = b"a"
    saved: list[bool] = []
    main_view.saved.connect(lambda: saved.append(True))
    main_view.file_menu.save.triggered.emit()
    assert main_view.notification.message == UNSAVABLE_MESSAGE
    assert "tags can't be saved: bytes isn't a type of JSON" in caplog.text
    assert saved == []
    assert not (tmp_path / "study").exists()


@attrs.frozen
class _Pipe:
    size: float = 0.0


@define_view
class _PipeForm(VerticalView):
    diameters: list[float] = Factory(list)
    counts: dict[int, int] = Factory(dict)
    grid: list[list[float]] = Factory(list)
    pipes: RecordTableView[_Pipe] = child(RecordTableView[_Pipe])


@define_view
class _PipeMainView(MainView):
    form: _PipeForm = child(_PipeForm)
    kind: ComboBoxView[str] = child(ComboBoxView[str], values={"a": "A"})
    tree: TreeView = child(TreeView)


_GRID: Any = [[10.0, 20.0], [30.0, 40.0]]


def test_a_study_that_open_would_refuse_isn_t_saved_and_its_field_is_named(tmp_path: Path) -> None:
    main_view = _PipeMainView()
    main_view.form.diameters = [10.0]
    main_view.save_state(tmp_path / "study")
    before = (tmp_path / "study").read_bytes()

    main_view.form.diameters = _GRID
    with pytest.raises(
        TypeError, match=r"^form\.diameters can't be saved: .* form\.diameters\[0\]"
    ):
        main_view.save_state(tmp_path / "study")
    assert (tmp_path / "study").read_bytes() == before

    main_view.form.diameters = [20.0]
    main_view.form.pipes.records = [_Pipe(), _Pipe(size=cast("Any", [1]))]
    with pytest.raises(TypeError, match=r"^form\.pipes\.records can't be saved: .*\[1\]\.size"):
        main_view.save_state(tmp_path / "study")


def test_a_grid_with_a_number_of_another_type_isn_t_saved(tmp_path: Path) -> None:
    main_view = _PipeMainView()
    main_view.form.grid = [[1.0], [2.0, 3.0]]
    main_view.save_state(tmp_path / "study")
    main_view.form.grid = cast("Any", [[1.0], [[2.0]]])
    with pytest.raises(TypeError, match=r"^form\.grid can't be saved: .* form\.grid\[1\]"):
        main_view.save_state(tmp_path / "study")


def test_a_table_whose_records_aren_t_its_type_s_is_named(tmp_path: Path) -> None:
    main_view = _PipeMainView()
    main_view.form.pipes.records = cast("Any", [1.0])
    with pytest.raises(TypeError, match=r"^form\.pipes can't be saved: 'float' object has no"):
        main_view.save_state(tmp_path / "study")


def test_a_value_of_another_type_that_open_takes_is_saved(tmp_path: Path) -> None:
    main_view = _PipeMainView()
    main_view.form.diameters = cast("Any", (10, "20"))
    main_view.form.counts = {1: 2}  # whose key is a text in the file
    main_view.save_state(tmp_path / "study")
    opened = _PipeMainView()
    opened.load_state(tmp_path / "study")
    assert (opened.form.diameters, opened.form.counts) == ([10.0, 20.0], {1: 2})


@define_view
class _OwnMainView(_PipeMainView):
    @override
    def load_state_data(self, data: Any) -> None:
        data["form"]["diameters"] = [*itertools.chain(*data["form"]["diameters"])]
        super().load_state_data(data)


def test_an_app_that_reads_its_studies_in_its_own_way_saves_them_all(tmp_path: Path) -> None:
    main_view = _OwnMainView()
    main_view.form.diameters = _GRID
    main_view.save_state(tmp_path / "study")
    opened = _OwnMainView()
    opened.load_state(tmp_path / "study")
    assert opened.form.diameters == [10.0, 20.0, 30.0, 40.0]


@define_view
class _OwnFileMainView(_PipeMainView):
    """A view that a test gives a method of its own."""


@pytest.mark.parametrize("method", ["load_state", "state_data_from_file"])
def test_an_app_that_reads_its_files_in_its_own_way_saves_them_all(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, method: str
) -> None:
    monkeypatch.setattr(_OwnFileMainView, method, lambda _view, data: data, raising=False)
    main_view = _OwnFileMainView()
    main_view.form.diameters = _GRID
    main_view.save_state(tmp_path / "study")
    views = json.loads((tmp_path / "study").read_text())["views"]
    assert views["form"]["diameters"] == _GRID


@define_view
class _ListMainView(_PipeMainView):
    @override
    def state_data(self) -> Any:
        return ["form"]  # no value by its field's name


def test_a_state_of_the_app_s_own_form_is_saved(tmp_path: Path) -> None:
    _ListMainView().save_state(tmp_path / "study")
    assert json.loads((tmp_path / "study").read_text())["views"] == ["form"]


class _Unread:
    """A value that the study writes, and whose reader fails."""


def _fail(_value: Any, _type: Any) -> Any:
    msg = "the license server is away"
    raise RuntimeError(msg)


CONVERTER.register_unstructure_hook(_Unread, lambda _value: "unread")
CONVERTER.register_structure_hook(_Unread, _fail)


@define_view
class _UnreadMainView(MainView):
    unread: _Unread = Factory(_Unread)


def test_a_field_whose_reader_fails_otherwise_doesn_t_stop_save(tmp_path: Path) -> None:
    """Only a value that Open tells the user it refuses stops Save."""
    _UnreadMainView().save_state(tmp_path / "study")
    assert json.loads((tmp_path / "study").read_text())["views"]["unread"] == "unread"


@pytest.mark.parametrize(
    ("path", "value", "reason"),
    [
        ("form.diameters", _GRID, r"expected float @ form\.diameters\[0\]"),
        (
            "form.pipes.records",
            [{"size": [1]}],
            r"expected float @ form\.pipes\.records\[0\]\.size",
        ),
        ("kind.value", ["a"], "unhashable type: 'list'"),
        ("form.counts", {"x\n" * 400: 1}, r"expected int @ .{1,300}…$"),
    ],
)
def test_open_tells_the_user_simply_and_the_log_which_field_doesn_t_fit(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, path: str, value: Any, reason: str
) -> None:
    study = tmp_path / "pipes"
    _PipeMainView().save_state(study)
    data = json.loads(study.read_text())
    *views, name = path.split(".")
    held = data["views"]
    for view in views:
        held = held[view]
    held[name] = value
    study.write_text(json.dumps(data))

    with pytest.raises(InvalidStateError, match=r"^it doesn't match this application$"):
        _PipeMainView().load_state(study)
    (record,) = caplog.records
    assert re.search(rf" {re.escape(path)} can't be opened: .*{reason}", record.getMessage())
    assert len(record.getMessage()) < 400


@attrs.frozen
class _Tag:
    name: str


@define_view
class _SetsMainView(MainView):
    names: set[str] = Factory(set)
    tags: frozenset[_Tag] = frozenset()
    anything: Any = None


def test_a_set_is_saved_as_a_list_and_opens_as_its_field_s_type(tmp_path: Path) -> None:
    main_view = _SetsMainView(names={"b", "a", "c"}, tags=frozenset({_Tag("x")}), anything={9, 10})
    main_view.save_state(tmp_path / "study")
    views = json.loads((tmp_path / "study").read_text())["views"]
    assert (views["names"], views["anything"]) == (["a", "b", "c"], [10, 9])
    opened = _SetsMainView()
    opened.load_state(tmp_path / "study")
    assert (opened.names, opened.tags) == (main_view.names, main_view.tags)

    opened._mark_saved()  # noqa: SLF001 (as Open does)
    opened.names = {"c", "b", "a"}  # the same, in the order of another set
    assert not opened.has_unsaved_changes()


class _Plain:
    pass


class _Shape(ABC):
    @abstractmethod
    def area(self) -> float: ...


class _Point(NamedTuple):
    x: float


class _Named(Protocol):
    name: str


@define_view
class _HeldView(VerticalView):
    data: Optional[bytes] = None
    parts: dict[str, list[_Plain]] = Factory(dict)
    compute: Optional[Callable[[bytes], int]] = None
    kind: Optional[type[int]] = None
    cache: Optional[bytes] = attrs.field(default=None, metadata={OMIT: True})
    shape: Optional[_Shape] = None
    named: Optional[_Named] = None
    thing: Optional[object] = None
    points: list[_Point] = Factory(list)
    tag: Optional[_Tag] = None
    rows: RecordTableView[_Tag] = child(RecordTableView[_Tag])


@define_view
class _HeldMainView(MainView):
    held: _HeldView = child(_HeldView)


def test_the_start_warns_once_of_each_field_whose_type_a_study_can_t_hold(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setattr(main_module, "_WARNED", set())
    for _ in range(2):  # as an app's start does, which keeps the hook
        CONVERTER.get_unstructure_hook(_HeldMainView, cache_result=False)
    warned = [record.getMessage().partition(", which")[0] for record in caplog.records]
    assert warned == [
        "_HeldView.data can hold a bytes",
        "_HeldView.parts can hold a _Plain",
        "_HeldView.compute can hold a Callable",
        "_HeldView.kind can hold a type",
    ]


def test_an_app_that_starts_with_a_value_a_study_can_t_hold_warns_and_counts_as_changed(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setattr(main_module, "_WARNED", set())
    for _ in range(2):  # as two sessions of the web
        main_view = _ChoiceMainView(tags=b"a")
        main_view._mark_saved()  # noqa: SLF001 (as the app's start does)
        assert main_view.has_unsaved_changes()
    assert [record.getMessage() for record in caplog.records] == [
        "The study of _ChoiceMainView can't be saved:"
        " tags can't be saved: bytes isn't a type of JSON"
    ]


@define_view
class _MeasuresMainView(MainView):
    levels: list[float] = attrs.Factory(list)
    names: list[str] = attrs.Factory(list)


def test_a_list_of_numbers_opens_as_the_type_of_its_field() -> None:
    """Also when the file holds a whole number among decimals, as an app's own script writes it."""
    view = _MeasuresMainView()
    view.load_state_data({"levels": [0.5, 1], "names": ["a", "b"]})
    assert [type(level) for level in view.levels] == [float, float]
    assert (view.levels, view.names) == ([0.5, 1.0], ["a", "b"])
    with pytest.raises(TypeError, match=r"_MeasuresMainView\.names can't change in place"):
        view.names.append("c")
