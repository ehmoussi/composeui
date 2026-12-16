"""Tests of `FormDialogView` in the core: OK follows its form's checks."""

from __future__ import annotations

import json
from operator import attrgetter
from typing import TYPE_CHECKING, Any

import attrs
import pytest
from typing_extensions import override

from composeui.core.view import (
    DialogButtonView,
    DialogKind,
    ExpanderView,
    FormDialogView,
    FormView,
    GridView,
    HorizontalView,
    LabelRowInputView,
    LogType,
    SplitterView,
    TabPage,
    TabView,
    TypedFormDialogView,
    VerticalView,
    child,
    define_view,
    grid_cell,
)
from tests.formdialog import EditPipeDialog, PipeMainView

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path


@define_view
class NameForm(FormView):
    name: LabelRowInputView = child(LabelRowInputView, label="Name")

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.name.set_validator(self._check_name, self.name.text_edited)

    def _check_name(self) -> str | None:
        return "A name is mandatory" if self.name.text == "" else None


@define_view
class RangeForm(FormView):
    """A form whose check spans two rows, only in its message."""

    low: LabelRowInputView = child(LabelRowInputView, label="Lowest node", text="8")
    high: LabelRowInputView = child(LabelRowInputView, label="Highest node", text="4")

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.add_validator(self._check_range)  # no rows: only its message fails

    def _check_range(self) -> str | None:
        return "The range is empty" if int(self.low.text) > int(self.high.text) else None


@define_view
class NameRowTab(TabPage):  # a row right in the tab, without a form
    name: LabelRowInputView = child(LabelRowInputView, label="Name")

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.name.set_validator(self._check_name, self.name.text_edited)

    def _check_name(self) -> str | None:
        return "A name is mandatory" if self.name.text == "" else None


@define_view
class OtherTab(TabPage):
    form: NameForm = attrs.Factory(NameForm)


@define_view
class NameFormTab(TabPage):
    form: NameForm = attrs.Factory(NameForm)


@define_view
class FormTabs(TabView):
    other: OtherTab = child(OtherTab, title="General")
    first: NameFormTab = child(NameFormTab, title="Machine")


@define_view
class RowTabs(TabView):
    first: NameRowTab = child(NameRowTab, title="Machine")


@define_view
class NameColumn(VerticalView):
    form: NameForm = attrs.Factory(NameForm)


@define_view
class NameRow(HorizontalView):
    column: NameColumn = attrs.Factory(NameColumn)


@define_view
class NameGrid(GridView):
    form: NameForm = grid_cell((0, 0), NameForm)


@define_view
class NameExpander(ExpanderView):
    form: NameForm = attrs.Factory(NameForm)


@define_view
class NameSplitter(SplitterView):
    form: NameForm = attrs.Factory(NameForm)


@define_view
class TabsForm(FormView):
    box: FormTabs = attrs.Factory(FormTabs)


@define_view
class RangeTab(TabPage):
    form: RangeForm = attrs.Factory(RangeForm)


@define_view
class RangeTabs(TabView):
    other: OtherTab = child(OtherTab, title="General")
    nodes: RangeTab = child(RangeTab, title="Nodes")


@define_view
class RangeTabsForm(FormView):
    box: RangeTabs = attrs.Factory(RangeTabs)


@define_view
class RowTabsForm(FormView):
    box: RowTabs = attrs.Factory(RowTabs)


@define_view
class LayoutsForm(FormView):
    box: NameRow = attrs.Factory(NameRow)


@define_view
class GridForm(FormView):
    box: NameGrid = attrs.Factory(NameGrid)


@define_view
class ExpanderForm(FormView):
    box: NameExpander = attrs.Factory(NameExpander)


@define_view
class SplitterForm(FormView):
    box: NameSplitter = attrs.Factory(NameSplitter)


@define_view
class DialogInForm(FormView):
    """A form whose tab holds a dialog of its own, with a failing check."""

    box: RowTabs = attrs.Factory(RowTabs)
    name_dialog: TypedFormDialogView[NameForm] = attrs.field(
        factory=lambda: TypedFormDialogView(form=NameForm())
    )


@define_view
class CheckingButtonDialog(TypedFormDialogView[TabsForm]):
    form: TabsForm = attrs.Factory(TabsForm)
    apply: DialogButtonView = child(DialogButtonView, text="Apply", checks=True)


@pytest.mark.parametrize(
    ("form_type", "name_path"),
    [
        (TabsForm, "box.first.form.name"),
        (RowTabsForm, "box.first.name"),
        (LayoutsForm, "box.column.form.name"),
        (GridForm, "box.form.name"),
        (ExpanderForm, "box.form.name"),
        (SplitterForm, "box.form.name"),
    ],
)
def test_a_field_in_a_tab_or_a_layout_of_the_form_is_checked_and_ok_follows_it(
    form_type: type[FormView], name_path: str
) -> None:
    dialog = TypedFormDialogView(form=form_type())
    name = attrgetter(name_path)(dialog.form)
    assert isinstance(name, LabelRowInputView)
    for other_name in [row for row in _names(dialog.form) if row is not name]:
        other_name.text = "Cluster"  # only the field under test fails
    accepted: list[bool] = []
    dialog.accepted.connect(lambda: accepted.append(True))
    dialog.open()

    dialog.accept()

    assert dialog.is_visible
    assert accepted == []
    assert name.log_message == "A name is mandatory"
    assert not dialog.form.is_valid
    assert not dialog.is_accept_enabled
    name.text = "Cluster"
    name.text_edited.emit("Cluster")  # as typing does
    assert dialog.is_accept_enabled
    dialog.accept()
    assert accepted == [True]


def _names(view: Any) -> list[LabelRowInputView]:
    """Get the name rows under `view`, wherever they are."""
    if isinstance(view, LabelRowInputView):
        return [view]
    return [name for child_view in view.children_views for name in _names(child_view)]


def test_a_dialog_in_the_form_keeps_its_checks_to_itself() -> None:
    dialog = TypedFormDialogView(form=DialogInForm())
    dialog.form.box.first.name.text = "Cluster"
    dialog.form.name_dialog.open()
    dialog.form.name_dialog.accept()  # its name is empty: its check fails
    assert dialog.form.name_dialog.is_visible
    dialog.open()

    dialog.accept()

    assert not dialog.is_visible


@pytest.mark.parametrize("answer", ["OK", "Apply"])
def test_a_refused_answer_shows_the_tab_of_a_failing_field(answer: str) -> None:
    dialog = CheckingButtonDialog()
    tabs = dialog.form.box
    tabs.other.form.name.text = "Cluster"
    picks: list[int] = []
    tabs.current_changed.connect(picks.append)
    dialog.open()
    assert tabs.current_index == 0  # the failing field is on the tab not shown

    if answer == "OK":
        dialog.accept()
    else:
        dialog.click(dialog.apply)

    assert dialog.is_visible
    assert tabs.current_index == 1
    assert picks == []  # shown by the dialog, not picked by the user


def test_a_refused_answer_shows_the_tab_of_a_failing_check_of_a_form() -> None:
    dialog = TypedFormDialogView(form=RangeTabsForm())
    tabs = dialog.form.box
    tabs.other.form.name.text = "Cluster"
    dialog.open()

    dialog.accept()

    assert dialog.is_visible
    assert tabs.nodes.form.log_view.log_message == "- The range is empty"
    assert tabs.current_index == 1


def test_a_refused_answer_leaves_a_hidden_tab_hidden() -> None:
    dialog = TypedFormDialogView(form=TabsForm())
    tabs = dialog.form.box
    tabs.other.form.name.text = "Cluster"
    tabs.first.is_visible = False  # its name still fails
    dialog.open()

    dialog.accept()

    assert dialog.is_visible
    assert tabs.current_index == 0


def test_a_refused_answer_stays_on_the_tab_whose_field_fails() -> None:
    dialog = TypedFormDialogView(form=TabsForm())
    tabs = dialog.form.box
    tabs.current_index = 1
    dialog.open()

    dialog.accept()  # both names fail: the one shown is enough

    assert dialog.is_visible
    assert tabs.current_index == 1


def test_a_refused_answer_expands_the_section_of_a_failing_field() -> None:
    dialog = TypedFormDialogView(form=ExpanderForm())
    expander = dialog.form.box
    toggles: list[bool] = []
    expander.toggled.connect(toggles.append)
    dialog.open()

    dialog.accept()

    assert dialog.is_visible
    assert expander.is_expanded
    assert toggles == []


@pytest.mark.parametrize(
    "build_dialog", [FormDialogView, lambda: TypedFormDialogView(form=FormView())]
)
def test_default_and_explicit_empty_forms_accept_and_emit_the_answer(
    build_dialog: Callable[[], TypedFormDialogView[FormView]],
) -> None:
    dialog = build_dialog()
    answers: list[bool] = []
    dialog.accepted.connect(lambda: answers.append(True))
    dialog.open()
    assert dialog.is_visible
    assert dialog.is_accept_enabled

    dialog.accept()

    assert not dialog.is_visible
    assert answers == [True]


def test_a_form_dialog_is_always_a_confirmation() -> None:
    # a message's Escape accepts it: it would send a form the user only left
    with pytest.raises(ValueError, match="a form is confirmed"):
        FormDialogView(kind=DialogKind.MESSAGE)
    dialog = FormDialogView()
    with pytest.raises(ValueError, match="a form is confirmed"):
        dialog.kind = DialogKind.MESSAGE
    assert dialog.kind is DialogKind.CONFIRM


def test_ok_can_be_pressed_only_while_every_check_shown_passes() -> None:
    view = PipeMainView()
    dialog = view.edit_dialog
    view.edit.clicked.emit()
    assert dialog.is_visible
    assert dialog.is_accept_enabled

    dialog.form.name.text = ""
    dialog.form.name.text_edited.emit("")  # as typing does
    assert not dialog.is_accept_enabled
    dialog.form.name.text = "Return"
    dialog.form.name.text_edited.emit("Return")
    assert dialog.is_accept_enabled

    dialog.accept()
    assert not dialog.is_visible
    assert view.pipe.text == "Return, 12 m"


def test_accepting_runs_every_check_and_stays_open_while_one_fails() -> None:
    dialog = EditPipeDialog()
    accepted: list[bool] = []
    dialog.accepted.connect(lambda: accepted.append(True))
    dialog.open()
    assert dialog.is_accept_enabled  # no check ran yet

    dialog.accept()

    assert dialog.is_visible
    assert accepted == []
    assert not dialog.is_accept_enabled
    assert dialog.form.name.log_message == "A name is mandatory"
    assert dialog.form.length.log_message == "The length must be positive"


def test_cancel_leaves_the_record_alone_and_the_dialog_is_not_study_data(
    tmp_path: Path,
) -> None:
    view = PipeMainView()
    view.edit.clicked.emit()
    view.edit_dialog.form.name.text = "Return"
    view.edit_dialog.reject()
    assert not view.edit_dialog.is_visible
    assert view.pipe.text == "Main line, 12 m"

    path = tmp_path / "study.pipe"
    view.save_state(path)
    assert "edit_dialog" not in json.loads(path.read_text())


@define_view
class NestedNameForm(FormView):
    pipe: NameForm = attrs.Factory(NameForm)


def test_opening_again_drops_the_errors_of_values_the_app_replaced() -> None:
    dialog = FormDialogView(form=NestedNameForm())
    assert isinstance(dialog.form, NestedNameForm)
    name = dialog.form.pipe.name
    dialog.form.add_validator(lambda: "Taken" if name.text == "" else None, rows=(name,))
    dialog.open()
    dialog.accept()  # refused: the row's own check fails, and the outer form's
    dialog.reject()
    assert not dialog.form.is_valid

    name.text = "Main pipe"  # set by code: no signal runs the checks
    dialog.open()

    assert name.log_message == ""
    assert not dialog.form.log_view.is_visible
    assert not name.is_invalid
    assert dialog.can_accept


def test_opening_again_keeps_the_error_of_a_value_still_wrong_and_runs_no_other_check() -> None:
    dialog = EditPipeDialog()
    dialog.open()
    dialog.form.name.text_edited.emit("")  # the name's check alone runs, and fails
    dialog.reject()

    dialog.open()

    assert dialog.form.name.log_message == "A name is mandatory"
    assert dialog.form.length.log_message == ""  # wrong too, but never checked
    assert not dialog.can_accept


def test_opening_keeps_what_the_app_tells_in_a_row_that_shows_no_error() -> None:
    dialog = EditPipeDialog()
    dialog.form.name.log_type = LogType.INFO
    dialog.form.name.log_message = "Shown in the catalogue"

    dialog.open()

    assert dialog.form.name.log_message == "Shown in the catalogue"
    assert dialog.can_accept
