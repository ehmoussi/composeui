"""Tests for the changes that aren't the user's: a study without unsaved changes stays so.

A job started with the study makes them here; another session's write to a shared database does
the same (`tests/test_shared_database.py`).
"""

from __future__ import annotations

import logging
import threading
from typing import TYPE_CHECKING, Any, Callable, Optional

from hypothesis import example, given
from hypothesis import strategies as st
from typing_extensions import override

from composeui.core.application import ModelApplication
from composeui.core.jobs import starting_study
from composeui.core.model import Model
from composeui.core.reactivity import reactive, set_value, start_reactions
from composeui.core.view import (
    CheckBoxView,
    ComboBoxView,
    FloatInputView,
    InputView,
    LabelView,
    MainView,
    TableView,
    child,
    define_view,
)

if TYPE_CHECKING:
    # for typing only: `_OddView` needs a type that its field can't read at run time
    from decimal import Decimal  # noqa: TC004

    import pytest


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
