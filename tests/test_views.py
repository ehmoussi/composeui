"""Tests for views' own behavior, outside any backend: what they accept, refuse and keep."""

from __future__ import annotations

import contextlib
import copy
import datetime
import io
import json
import os
import pickle
import re
import sys
import threading
from collections import defaultdict
from pathlib import Path
from typing import TYPE_CHECKING, Any, ClassVar, Optional, cast

import attrs
import pytest
from attrs import Factory
from hypothesis import example, given, settings
from hypothesis import strategies as st
from pygments.lexer import RegexLexer
from pygments.token import Keyword, Number, Text
from pygments.util import ClassNotFound
from typing_extensions import override

from composeui.core._views.choices import walk_tree
from composeui.core._views.content import TextSearch, follow_match, shown_lines_after
from composeui.core._views.controls import move_handle, pressed_handle
from composeui.core._views.files import DOWNLOAD_CHUNK_SIZE, dropped_files, save_download
from composeui.core._views.inputs import (
    MAX_HIGHLIGHT_SIZE,
    MAX_READ_ONLY_HIGHLIGHT_SIZE,
    highlight_lines,
    parse_decimal,
)
from composeui.core._views.main import load_session_data, session_data
from composeui.core.application import Application
from composeui.core.model import RefusedError
from composeui.core.reactivity import reactive, start_reactions
from composeui.core.view import (
    OMIT,
    SESSION,
    CellKind,
    CellWidget,
    ChartView,
    CheckListView,
    ComboBoxView,
    ConsoleView,
    DownloadedFile,
    DownloadView,
    FilePathInputView,
    FileUploadView,
    FloatInputView,
    FormDialogView,
    FormFilePathInputView,
    FormInputView,
    FormParsedInputView,
    FormView,
    GridPosition,
    GroupFormView,
    InputView,
    LabelView,
    LanguageMenu,
    ListView,
    LogType,
    MainView,
    MapPoint,
    MapView,
    MarkdownView,
    NodeMark,
    PageView,
    PageWidth,
    ParsedInputMixin,
    ParsedInputView,
    PolygonShape,
    PolylineShape,
    QtDialog,
    QtWindow,
    Series,
    SourceTableView,
    StreamContent,
    TableView,
    TextEditorView,
    TextStyle,
    TextualDialog,
    TreeFound,
    TreeView,
    TypedFormDialogView,
    UploadedFile,
    View,
    WebDialog,
    child,
    define_view,
    find_in_lines,
    parse_date,
)
from tests.buildings import SITE, SiteMainView
from tests.console import RunMainView
from tests.containeddialogs import DialogsGrid, DialogsRow, DialogsSplitter
from tests.deck import EXPORT, DeckMainView
from tests.downloading import ReportMainView
from tests.memory import memory_mb, memory_text
from tests.pages import InputsPage
from tests.splitter import StudySplitter
from tests.studyinputs import INPUT_FILE, OUTPUT_FOLDER, PATH, StudyInputsMainView
from tests.tabs import PipeTabs

if TYPE_CHECKING:
    from collections.abc import Callable
    from typing import BinaryIO


def _note(_instance: object, _attribute: object, value: str) -> str:
    return value.strip()


@define_view(on_setattr=_note)
class _OneHookView(LabelView):
    """A view with an `on_setattr` hook of its own."""


@define_view(on_setattr=[_note])
class _HooksView(LabelView):
    """A view with a list of `on_setattr` hooks of its own."""


@pytest.mark.parametrize("view_type", [_OneHookView, _HooksView])
def test_a_view_s_own_on_setattr_hooks_run_before_its_renderer_hears(
    view_type: type[LabelView],
) -> None:
    view = view_type()

    view.text = "  Ready  "

    assert view.text == "Ready"


@define_view
class _NoHookView(View):
    """A field whose hooks its `on_setattr` leaves out."""

    names: list[str] = attrs.field(factory=list, on_setattr=attrs.setters.NO_OP)
    counts: dict[str, int] = attrs.field(factory=dict, on_setattr=attrs.setters.NO_OP)
    runs: list[int] = attrs.field(factory=list, metadata={OMIT: True})

    @reactive
    def follow(self) -> None:
        self.runs = [len(self.names), len(self.counts)]


def test_a_list_or_a_dict_without_hooks_still_changes_by_a_new_one_only() -> None:
    view = _NoHookView()
    start_reactions(view)

    view.names += ["a"]
    view.names += ["b"]
    view.counts |= {"a": 1}
    view.counts |= {"b": 2}

    assert view.runs == [2, 2]  # after each change, not the first only
    with pytest.raises(TypeError, match=r"_NoHookView\.names can't change in place"):
        view.names.append("c")
    with pytest.raises(TypeError, match=r"_NoHookView\.counts can't change in place"):
        view.counts["c"] = 3


def _not_negative(_view: object, _attribute: object, value: int) -> None:
    if value < 0:
        msg = "negative"
        raise ValueError(msg)


def _even(_view: object, _attribute: object, value: int) -> None:
    if value % 2:
        msg = "odd"
        raise ValueError(msg)


def _plus_two(value: int) -> int:
    return value + 2


@define_view
class _SetupView(View):
    """A field of the app's setup: checked, set once, not study data."""

    size: int = attrs.field(
        default=0,
        converter=_plus_two,
        validator=_not_negative,
        on_setattr=attrs.setters.frozen,
        metadata={OMIT: True},
    )


@define_view
class _RedeclaredSetupView(_SetupView):
    """Its field redeclared with another default, a check and a tag of its own."""

    # Pyright types a field with a converter as its descriptor, which `int` doesn't match
    size: int = attrs.field(  # pyright: ignore[reportIncompatibleVariableOverride]
        default=2, validator=_even, metadata={SESSION: True}
    )


@define_view
class _SettableSetupView(_RedeclaredSetupView):
    """Its field declared a third time: settable, and study data again."""

    size: int = attrs.field(default=4, on_setattr=attrs.setters.validate, metadata={OMIT: False})


@define_view
class _SetupMainView(MainView):
    setup: _RedeclaredSetupView = child(_RedeclaredSetupView)
    settable: _SettableSetupView = child(_SettableSetupView)


def test_a_redeclared_field_keeps_the_checks_hooks_and_tags_of_its_base() -> None:
    main_view = _SetupMainView()
    assert main_view.setup.size == 4  # its own default, through its base's converter
    with pytest.raises(ValueError, match="negative"):
        _RedeclaredSetupView(size=-3)  # its base's check first, then its own
    with pytest.raises(ValueError, match="odd"):
        _RedeclaredSetupView(size=3)
    with pytest.raises(attrs.exceptions.FrozenAttributeError):
        main_view.setup.size = 4
    assert "size" not in main_view.state_data()["setup"]  # `OMIT`, its base's
    assert session_data(main_view)["setup.size"] == 4  # `SESSION`, its own


def test_a_field_declared_again_replaces_the_hooks_and_removes_the_tags_that_it_gives() -> None:
    main_view = _SetupMainView()
    main_view.settable.size = 8  # its own hook, in place of `frozen`
    with pytest.raises(ValueError, match="odd"):  # its nearest base's check
        main_view.settable.size = 5
    assert main_view.state_data()["settable"]["size"] == 8  # `OMIT` set to False


@define_view
class _NotesPage(View):
    title: LabelView = child(LabelView, text="Notes")
    body: LabelView = Factory(LabelView)
    footer: LabelView = Factory(LabelView)


@define_view
class _DatedNotesPage(_NotesPage):
    title: LabelView = child(LabelView, text="Diary")
    body: LabelView = child(LabelView, text="Today")
    date: LabelView = Factory(LabelView)


def test_a_redeclared_view_field_keeps_its_place_among_the_views() -> None:
    page = _DatedNotesPage()
    assert page.children_views == [page.title, page.body, page.footer, page.date]


@pytest.mark.parametrize(
    "given", ["Close", lambda _view: "Close", property(str), attrs.field(default="Close")], ids=type
)
def test_a_field_given_again_without_its_type_is_refused(given: Any) -> None:
    message = (
        r"_Close\.text would be ignored: .* in _Close with a type, as its base does: 'text: str'"
    )
    with pytest.raises(TypeError, match=message):

        class _Close(LabelView):
            text = given


def test_a_field_given_again_as_a_class_variable_is_refused() -> None:
    with pytest.raises(TypeError, match=r"_Close\.text would be ignored"):

        class _Close(LabelView):
            text: ClassVar[str] = "Close"  # type: ignore[misc]  # ty: ignore[invalid-attribute-override]


class _PlainView(View):
    pass


class _CloseMixin:
    text = "Close"


class _CloseTrait(View):
    text = "Close"  # no field yet


@define_view
class _TypedCloseView(_CloseMixin, LabelView):
    text: str = "Typed"


def test_a_mixin_that_gives_a_field_is_refused_unless_the_view_types_it() -> None:
    with pytest.raises(TypeError, match=r"_CloseMixin\.text would be ignored: .* in _Close with"):

        class _Close(_CloseMixin, LabelView):
            pass

    with pytest.raises(TypeError, match=r"_CloseMixin\.text would be ignored: .* in _Late with"):

        class _Late(_PlainView, _CloseMixin, LabelView):  # behind a view that has no `text`
            pass

    with pytest.raises(TypeError, match=r"_CloseTrait\.text would be ignored: .* in _Mixed with"):

        class _Mixed(_CloseTrait, LabelView):
            pass

    assert _TypedCloseView().text == "Typed"


@define_view
class _TitledMixin:
    title: str = ""


def test_a_mixin_that_gives_a_field_of_its_base_mixin_without_its_type_is_refused() -> None:
    class _Closed(_TitledMixin):
        title = "Closed"

    with pytest.raises(TypeError, match=r"_Closed\.title would be ignored"):
        define_view(_Closed)


def test_a_new_attrs_field_without_a_type_is_refused() -> None:
    untyped: Any = attrs.field(default=1)

    class _Sized(LabelView):
        size: int = 2
        count = untyped

    # attrs would leave out `size`, the typed field beside it
    with pytest.raises(attrs.exceptions.UnannotatedAttributeError, match="count"):
        define_view(_Sized)


class _UndefinedView(LabelView):
    size: int = 2


def test_a_view_that_gives_fields_a_value_without_define_view_is_refused_as_it_is_built() -> None:
    message = "_UndefinedView needs @define_view above its class: without it, size would be"
    with pytest.raises(TypeError, match=message):
        _UndefinedView()
    with pytest.raises(TypeError, match=message):  # not that `size` is an unknown argument
        cast("Any", _UndefinedView)(size=3)
    with pytest.raises(TypeError, match=message):

        class _Defined(_UndefinedView):
            pass


def test_a_view_that_declares_no_field_needs_no_define_view() -> None:
    class _Shouted(LabelView):
        kind: ClassVar[str] = "shout"
        quoted: "ClassVar[str]" = "loud"  # noqa: UP037 (attrs reads it as without the quotes)
        _heard: list[str]  # for the type checkers alone

        def shout(self) -> str:
            return self.text.upper()

    assert _Shouted(text="ada").shout() == "ADA"


def test_a_language_menu_has_no_action_for_a_language_it_doesn_t_offer() -> None:
    menu = LanguageMenu()
    menu.set_languages(["en", "fr"])

    with pytest.raises(KeyError, match="'de'"):
        menu.action("de")


@define_view
class _CountMainView(MainView):
    app_title = "Count"
    extension = ".count"


def test_closing_a_main_view_not_rendered_drops_its_jobs() -> None:
    view = _CountMainView()
    job = view.jobs.start(lambda job: job.sleep(10))

    view.close()

    assert job.is_canceled
    assert not view.jobs.is_running


def test_an_app_s_own_test_of_its_log_out_runs_without_a_backend() -> None:
    """`log_out` does nothing there, as on Qt and Textual: no login to leave, no error."""
    view = _CountMainView()

    view.on_log_out()

    assert view.renderer is None


def test_a_date_in_a_format_that_isn_t_one_is_read_as_iso() -> None:
    assert parse_date("2026-10-18", "not a format") == datetime.date(2026, 10, 18)


@pytest.mark.parametrize("view_type", [ParsedInputView, FormParsedInputView])
def test_a_parsed_field_reads_its_text_and_writes_it_again_once_editing_ends(
    view_type: type[ParsedInputMixin[int]],
) -> None:
    empty = view_type(parse=memory_mb, format=memory_text)
    assert (empty.text, empty.value) == ("", None)
    field = view_type(parse=memory_mb, format=memory_text, value=4096)
    assert (field.text, field.value) == ("4096 MB", 4096)
    shown: list[str] = []
    field.editing_finished.connect(lambda: shown.append(field.text))

    field.text = "4gb"
    assert (field.text, field.value) == ("4gb", 4000)  # as typed, until editing ends
    field.editing_finished.emit()
    assert shown == ["4 GB"]  # rewritten before the app's callbacks

    field.text = "4 XB"
    field.editing_finished.emit()
    assert (field.text, field.value) == ("4 XB", None)  # kept, for the user to fix

    field.value = 128
    assert field.text == "128 MB"
    field.value = None
    assert (field.text, field.value) == ("", None)


def test_a_splitter_refuses_sizes_not_one_per_pane_and_keeps_its_own_unlaid_out() -> None:
    splitter = StudySplitter()

    with pytest.raises(ValueError, match="3 panes"):
        splitter.sizes = [1, 1]
    with pytest.raises(ValueError, match="3 panes"):
        splitter.sizes = [1, 0, 1]
    assert splitter.shares_of([0, 0, 0]) == splitter.sizes  # not laid out yet
    assert StudySplitter(sizes=[2, 1, 1]).sizes == [2, 1, 1]  # given, not the panes' shares


def test_a_row_a_splitter_and_a_grid_give_their_dialogs_no_share_pane_or_cell() -> None:
    row, splitter, grid = DialogsRow(), DialogsSplitter(), DialogsGrid()  # the grid's need no cell

    assert row.stretched_views == [(row.text, 1)]
    assert (splitter.panes, splitter.sizes) == ([splitter.text], [1])
    with pytest.raises(ValueError, match="1 panes"):
        splitter.sizes = [1, 1, 1]
    assert grid.positioned_views == [(grid.text, GridPosition(0, 0))]


def test_tabs_refuse_to_show_a_tab_they_don_t_have() -> None:
    tabs = PipeTabs()

    with pytest.raises(ValueError, match="tab 3 of PipeTabs: it has 3 tabs"):
        tabs.current_index = 3


def test_a_page_s_icon_is_its_action_s() -> None:
    page = InputsPage()

    page.icon = "run.svg"

    assert (page.icon, page.action.icon) == ("run.svg", "run.svg")


@define_view
class _NamesList(ListView[str]):
    @override
    def build_item(self, item: str) -> LabelView:
        return LabelView(text=item)


def test_a_list_tells_its_records_apart_by_themselves_unless_told_otherwise() -> None:
    names = _NamesList()
    names.items = ["Ada", "Bob"]
    ada = names.item_views[0]

    names.items = ["Ada", "Carol"]

    assert names.item_views[0] is ada  # the same record: its view kept
    assert names.item_key("Ada") == "Ada"


def test_a_tree_has_no_node_where_none_is() -> None:
    tree = TreeView(nodes=SITE)

    with pytest.raises(KeyError):
        tree.node(("Building Z",))


def test_a_tree_s_search_is_kept_with_its_session_not_saved_in_a_study() -> None:
    view = SiteMainView()
    view.site.has_search, view.site.search = True, "lobby"
    woken = SiteMainView()
    woken.site.has_search = True
    load_session_data(woken.site, session_data(view.site))
    assert woken.site.search == "lobby"
    assert "lobby" not in json.dumps(view.state_data())


def test_a_tree_s_search_finds_with_its_field_and_expands_each_node_above_one_found() -> None:
    tree = TreeView(nodes=SITE, search=" 1")  # stripped: "Room 101" holds "1", not " 1"
    without_field = tree.found
    tree.has_search = True

    a, b = ("Building A",), ("Building B",)
    assert (without_field, tree.found) == (
        None,
        TreeFound(
            # all but Parking: Lobby under the Floor 1 found
            shown=frozenset(path for path, _node in walk_tree(SITE) if path != ("Parking",)),
            # Floor 1 of Building A above the rooms found too, not the one of Building B
            opened=frozenset({a, (*a, "Floor 1"), (*a, "Floor 2"), b}),
        ),
    )


@define_view
class _NameGroup(GroupFormView):
    name: FormInputView = Factory(FormInputView)

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.name.set_validator(lambda: "A name is needed" if self.name.text == "" else None)


@define_view
class _OuterForm(FormView):
    group: _NameGroup = Factory(_NameGroup)


@define_view
class _NameDialog(TypedFormDialogView[_OuterForm]):
    form: _OuterForm = Factory(_OuterForm)


def test_a_form_s_check_and_its_dialog_s_ok_follow_its_nested_forms() -> None:
    dialog = _NameDialog()
    name = dialog.form.group.name
    accepted: list[None] = []
    dialog.accepted.connect(lambda: accepted.append(None))

    dialog.accept()  # not open: ignored
    dialog.form.check()  # the nested group's rows too
    shown = name.log_message
    dialog.open()
    refused = dialog.is_accept_enabled
    name.text = "Ada"
    name.run_validator()

    assert (accepted, shown, refused) == ([], "A name is needed", False)
    assert dialog.is_accept_enabled


@define_view
class _RefusingMainView(MainView):
    app_title = "Refusing"
    extension = ".refusing"

    name: LabelView = Factory(LabelView)


def test_a_refusal_shows_in_a_notification_or_raises_outside_an_app() -> None:
    app = Application(build_main_view=_RefusingMainView)
    view = app.main_view.name
    lone = LabelView()

    with view.refusing(view.tr("Can't rename: {error}")):
        raise RefusedError(view.tr("the name is taken"))  # translated already
    taken = "the name is taken"
    with pytest.raises(RefusedError), lone.refusing("Can't rename: {error}"):
        raise RefusedError(taken)  # nowhere to show it

    assert app.main_view.notification.message == "Can't rename: the name is taken"


@pytest.mark.parametrize("view_type", [TableView, TreeView])
def test_a_table_and_a_tree_name_each_mark_by_its_own_text(
    view_type: type[TableView | TreeView],
) -> None:
    view = view_type()
    assert view.mark_text(NodeMark.DONE) == "Done"
    view.running_text = "En cours"  # as the main view's language changes
    view.queued_text = "En attente"
    names = [view.mark_text(mark) for mark in NodeMark]
    assert names == ["Done", "Warning", "Error", "En cours", "En attente"]


def test_a_console_ends_a_line_at_a_newline_and_starts_it_again_at_a_return() -> None:
    console = ConsoleView(max_lines=3)
    console.append("Ready\nStep")
    console.append(" 1\r\n50%\r")
    assert (list(console.lines), console.last_line) == (["Ready", "Step 1"], "50%")
    # a return then text: the progress line again; a return then a newline ends it as it is
    console.append("80%\r")
    console.append("\n")
    assert (list(console.lines), console.last_line) == (["Ready", "Step 1", "80%"], "")

    # the oldest lines go past `max_lines`, counted all the same
    console.append("Done\n")
    assert console.text == "Step 1\n80%\nDone\n"
    assert console.line_count == 4
    console.max_lines = 1
    assert list(console.lines) == ["Done"]

    console.text = "New\nrun"
    assert (list(console.lines), console.last_line) == (["New"], "run")
    console.clear()
    assert console.text == ""


def test_a_console_marks_a_line_by_its_number_until_the_line_goes() -> None:
    console = ConsoleView(max_lines=2)
    console.append("Ready\nStep 1\nStep 2\n50%")  # Ready dropped: lines 1 and 2 kept
    assert (console.first_line, console.line_count) == (1, 3)
    for number in (0, 4):  # dropped, then not written yet
        with pytest.raises(ValueError, match=f"lines 1 to 3, not the line {number}"):
            console.show_line(number)
    assert console.mark is None

    console.show_line(3, LogType.ERROR)  # the line being written
    assert console.mark == (3, LogType.ERROR)
    console.append("\nDone\n")  # it ends, as line 3, then line 1 goes: the mark stays
    assert (list(console.lines), console.first_line) == (["50%", "Done"], 3)
    assert console.mark == (3, LogType.ERROR)
    console.show_line(4)  # a new call moves it, at the default level
    assert console.mark == (4, LogType.INFO)
    console.max_lines = 1  # line 3 goes, not the marked one
    assert console.mark == (4, LogType.INFO)
    console.append("Next\n")  # line 4 goes
    assert console.mark is None

    console.show_line(5)
    console.text = "New run"
    assert console.mark is None


def test_two_consoles_that_mark_the_same_line_are_equal_however_often_each_marked_it() -> None:
    consoles = ConsoleView(), ConsoleView()
    for console, times in zip(consoles, (1, 2)):
        console.append("Ready\n")
        for _ in range(times):
            console.show_line(0)

    assert consoles[0] == consoles[1]


@given(
    labels=st.lists(
        st.sampled_from(["Wall", "wall 2", "WALL 10", "Roof", "Straße", "STRASSE"]), unique=True
    ),
    search=st.sampled_from(["", "wall", " WALL ", "a", "ss", "ß", "x"]),
    max_shown=st.integers(1, 4),
)
def test_a_drop_down_list_s_search_finds_a_check_list_s_choices_and_shows_the_first_ones(
    labels: list[str], search: str, max_shown: int
) -> None:
    def list_of(*, has_search: bool, max_shown: int) -> list[str]:
        view = ComboBoxView[str](
            values={label: label for label in labels},
            has_search=has_search,
            search=search,
            max_shown=max_shown,
            more_text="{count} more",
        )
        more = view.shown.more
        return [label for _key, label in view.shown.options] + ([more] if more != "" else [])

    # the choices that a check list's search finds, the rule of every search of choices
    check_list = CheckListView[str](
        values={label: label for label in labels}, has_search=True, search=search
    )
    found = [label for _key, label in check_list.shown_options]
    # in the order of `values`, the first `max_shown`, then how many more
    more = [f"{len(found) - max_shown} more"] if len(found) > max_shown else []
    assert list_of(has_search=True, max_shown=max_shown) == found[:max_shown] + more
    assert list_of(has_search=False, max_shown=max_shown) == labels  # no search: all of them


def test_a_console_s_search_finds_plain_text_in_any_case_and_follows_its_match() -> None:
    lines = ["Step 1 done", "a.b DONE, done", ""]
    assert find_in_lines(lines, "done") == [(0, 7, 11), (1, 4, 8), (1, 10, 14)]
    assert find_in_lines(lines, "a.b") == [(1, 0, 3)]  # not a pattern
    assert find_in_lines(["axb"], "a.b") == []
    assert find_in_lines(lines, "") == []

    matches = [(0, 0, 1), (3, 2, 3), (5, 0, 1)]
    assert follow_match(matches, 0, None) == 0  # a new search: the first
    assert follow_match(matches, 2, (5, 2)) == 1  # the same, two lines dropped before it
    assert follow_match(matches, 10, (5, 2)) == 0  # gone with them: the next
    assert follow_match(matches, 0, (9, 0)) == 2  # past the last: the last
    assert follow_match([], 0, (1, 1)) == 0


def test_a_text_s_search_steps_around_its_matches_and_starts_from_the_first() -> None:
    matches = [(0, 0, 1), (3, 2, 3), (5, 0, 1)]
    search = TextSearch()
    search.start("a")
    assert search.follow(matches) == 1
    assert search.step(3, is_backwards=True)
    assert search.follow(matches[:2]) == 2  # the third gone since: the last
    search.start("b")
    assert search.follow(matches) == 1

    assert search.step(3, is_backwards=False)
    assert search.follow([]) == 0
    assert not search.step(0, is_backwards=False)
    assert search.follow(matches) == 1  # the second was never shown


@pytest.mark.parametrize(
    ("position", "low", "high", "handle"),
    [
        (4, 2, 8, 0),
        (5, 2, 8, 0),  # as near to both
        (7, 2, 8, 1),
        (4, 6, 6, 0),  # one on the other: the one on the side of the press
        (8, 6, 6, 1),
        (10, 10, 10, 0),  # on them: the one that can leave the nearest end
        (5, 5, 5, 1),
        (4, 4, 4, 1),
        (0, 0, 0, 1),
    ],
)
def test_a_press_on_a_range_slider_takes_the_handle_that_can_go_there(
    position: int, low: int, high: int, handle: int
) -> None:
    assert pressed_handle(position, low, high, 10) == handle


@pytest.mark.parametrize(
    ("handle", "position", "positions"),
    [(0, 9, (6, 6)), (1, 1, (2, 2)), (0, -3, (0, 6)), (1, 14, (2, 10))],
)
def test_a_range_slider_s_handle_stops_on_the_other_and_at_the_ends(
    handle: int, position: int, positions: tuple[int, int]
) -> None:
    assert move_handle(handle, position, 2, 6, 10) == positions


def test_a_console_keeps_its_text_plain_and_the_styles_its_ansi_codes_ask_for() -> None:
    console = ConsoleView(max_lines=2)
    red, green = TextStyle(foreground="#cd3131", is_bold=True), TextStyle(background="#0dbc79")
    console.append("\x1b[1;31mERR\x1b[0mOR <x> \x1b[42mbg\x1b[0m\n\x1b[3")  # cut in the code
    console.append("2mgo\x1b]0;a title\x07\x1b[2K!")  # a title, an erased line: gone
    assert (console.text, console.lines[0]) == ("ERROR <x> bg\ngo!", "ERROR <x> bg")
    assert console.line_styles[0] == ((0, 3, red), (10, 12, green))
    # the style goes on, in one part, until a code changes it
    assert console.last_line_styles == [(0, 3, TextStyle(foreground="#0dbc79"))]

    console.append("\r\x1b[38;5;208;48;2;1;2;300;4mnew\x1b[24;39;49m\x1b x\n")
    orange = TextStyle(foreground="#ff8700", background="#0102ff", is_underlined=True)
    assert (console.lines[-1], console.line_styles[-1]) == ("new x", ((0, 3, orange),))
    console.append("\x1b[3mlast\n")  # the oldest line goes, its styles too
    assert [len(styles) for styles in console.line_styles] == [1, 1]
    assert shown_lines_after(console, 2)[1] == [((0, 4, TextStyle(is_italic=True)),)]

    # a gray of the 256 colors; an unknown kind of color, one cut short, and a code that
    # a console doesn't show (inverse): no change
    console.text = "\x1b[38;5;240mg\x1b[38;9;1;1;1m\x1b[48;2;1;2m\x1b[7mh"
    assert console.last_line_styles == [(0, 2, TextStyle(foreground="#585858"))]

    console.text = "\x1b[1mbold"  # replaced: from the plain style
    assert console.last_line_styles == [(0, 4, TextStyle(is_bold=True))]
    console.text = "plain"
    assert console.last_line_styles == []


#: a process's output, in pieces: text, line ends, ANSI codes (colors, a title, an
#: erased line) and the characters they are made of, which a cut leaves on their own
_OUTPUT_PIECES = [
    # text often: a cut in a styled part must leave it one part
    "a",
    "ab",
    "é",
    "text",
    "\n",
    "\r",
    "\r\n",
    "\x1b[31m",
    "\x1b[1;4m",
    "\x1b[0m",
    "\x1b[38;5;200m",
    "\x1b]0;title\x07",
    "\x1b[2K",
    "\x1b",
    "[",
    "3",
    "m",
    ";",
    "\x07",
]


@st.composite
def _cut_output(draw: st.DrawFn) -> tuple[str, list[int]]:
    """Draw an output, and where its pieces end: anywhere in it."""
    output = "".join(draw(st.lists(st.sampled_from(_OUTPUT_PIECES), max_size=12)))
    return output, sorted(draw(st.sets(st.integers(0, len(output)), max_size=4)))


# cheap examples, many: a style must meet a cut between two of its letters
@settings(max_examples=300)
@given(_cut_output(), st.integers(1, 3), st.booleans())
def test_a_console_shows_its_output_the_same_wherever_it_was_cut(
    cut_output: tuple[str, list[int]], max_lines: int, ansi_colors: bool
) -> None:
    output, ends = cut_output

    def shown(console: ConsoleView) -> tuple[object, ...]:
        return (
            console.text,
            list(console.lines),
            [list(styles) for styles in console.line_styles],
            list(console.last_line_styles),
            console.line_count,
        )

    whole = ConsoleView(max_lines=max_lines, ansi_colors=ansi_colors)
    whole.append(output)
    # as a process writes it: in pieces that end anywhere, an escape code or "\r\n" too
    pieces = ConsoleView(max_lines=max_lines, ansi_colors=ansi_colors)
    for start, end in zip([0, *ends], [*ends, len(output)]):
        pieces.append(output[start:end])

    assert shown(pieces) == shown(whole)


def _is_error(line: str) -> bool:
    return line.startswith("Error")


def test_a_console_s_filter_shows_some_lines_and_keeps_the_others(tmp_path: Path) -> None:
    console = ConsoleView(line_filter=_is_error)
    console.append("Step 1\nError: x\nStep 2\nError: y\nProg")
    assert list(console.shown_numbers) == [1, 3]
    assert console.shown_count == 2
    # kept, and saved: the whole text
    assert console.text == "Step 1\nError: x\nStep 2\nError: y\nProg"
    console.export_text(tmp_path / "run.log")
    assert (tmp_path / "run.log").read_text(encoding="utf-8") == console.text
    console.append("ress\nError: z")

    def broken(_line: str) -> bool:
        msg = "broken filter"
        raise ValueError(msg)

    with pytest.raises(ValueError, match="broken filter"):
        console.line_filter = broken
    assert (console.line_filter, list(console.shown_numbers)) == (_is_error, [1, 3])
    console.line_filter = None  # all the lines, counted as `line_count` counts them
    assert (list(console.shown_numbers), console.shown_count) == ([0, 1, 2, 3, 4], 5)
    console.line_filter = _is_error  # from the lines kept
    assert (list(console.shown_numbers), console.shown_count) == ([1, 3], 2)
    console.text = "Error: new\nStep 1\n"  # shown counted again; lines, on from 5
    assert (list(console.shown_numbers), console.shown_count) == ([5], 1)


#: lines that the filter shows ("a") or hides, many, so that the oldest go
_FILTERED_PIECES = ["a", "b", "ab", "\n", "\n", "\r", "\r\n", "\x1b[31m"]


@given(
    st.lists(st.sampled_from(_FILTERED_PIECES), max_size=20)
    .map("".join)
    .flatmap(
        lambda output: st.tuples(
            st.just(output), st.lists(st.integers(0, len(output)), max_size=4).map(sorted)
        )
    ),
    st.integers(1, 3),
)
@example(("a\nb\na\nb\n", []), 1)  # the lines shown go with the oldest
def test_a_console_s_filter_shows_the_same_lines_as_they_come_or_once_written(
    cut_output: tuple[str, list[int]], max_lines: int
) -> None:
    output, ends = cut_output

    def has_a(line: str) -> bool:
        return "a" in line

    def shown(console: ConsoleView) -> list[str]:
        return shown_lines_after(console, console.first_line)[0]

    # the filter decides as each line ends, the oldest lines dropped
    coming = ConsoleView(max_lines=max_lines, line_filter=has_a)
    for start, end in zip([0, *ends], [*ends, len(output)]):
        coming.append(output[start:end])
    # the filter set once the text is written
    written = ConsoleView(max_lines=max_lines)
    written.append(output)
    written.line_filter = has_a

    assert shown(coming) == shown(written) == [line for line in written.lines if has_a(line)]
    assert list(coming.shown_numbers) == list(written.shown_numbers)
    whole = ConsoleView(max_lines=len(output) + 1)  # no line dropped
    whole.append(output)
    assert coming.shown_count == len([line for line in whole.lines if has_a(line)])


def test_a_console_saves_its_text_and_says_how_it_went(tmp_path: Path) -> None:
    app = Application(build_main_view=RunMainView)
    output, status_bar = app.main_view.output, app.main_view.status_bar

    output.export_text(tmp_path / "run.log")
    assert (tmp_path / "run.log").read_text(encoding="utf-8") == "Ready <ok>\n"
    assert status_bar.message == "Saved the output to run.log."
    output.export_text(tmp_path)  # a folder: not written
    assert app.main_view.notification.message.startswith(f"Can't save to {tmp_path.name}: ")

    with pytest.raises(OSError):  # noqa: PT011 (whichever the system raises)
        ConsoleView().export_text(tmp_path)  # outside a main view


def test_a_text_editor_colors_each_line_of_its_python_a_string_on_each_of_its_lines() -> None:
    text = 'x = LIRE(U=20)  # mesh\ndoc = """a\n\nb"""'

    parts = highlight_lines(text, "python")

    shown = [
        [(line[start:end], kind) for start, end, kind in line_parts]
        for line, line_parts in zip(text.split("\n"), parts)
    ]
    assert shown == [
        [("=", "operator"), ("=", "operator"), ("20", "number"), ("# mesh", "comment")],
        [("=", "operator"), ('"""a', "string")],  # one part: its pieces are one kind
        [],
        [('b"""', "string")],
    ]
    assert highlight_lines(text, None) == [[], [], [], []]
    # a text too long to color again after each edit shows plain
    longest = "1" * MAX_HIGHLIGHT_SIZE
    assert highlight_lines(longest, "python") == [[(0, MAX_HIGHLIGHT_SIZE, "number")]]
    assert highlight_lines(f"{longest}1", "python") == [[]]
    # a read-only text, colored once each time it is set, may be longer
    longer = f"{longest}1"
    assert highlight_lines(longer, "python", is_read_only=True) == [[(0, len(longer), "number")]]
    too_long = "1" * (MAX_READ_ONLY_HIGHLIGHT_SIZE + 1)
    assert highlight_lines(too_long, "python", is_read_only=True) == [[]]


class _ExportLexer(RegexLexer):
    """The lines of a Code_Aster `.export` file: a kind letter, then names and numbers."""

    tokens: ClassVar[dict[str, Any]] = {
        "root": [
            (r"^[PFR]\b", Keyword),
            (r"\b\d+\b", Number),
            (r"\S+", Text),
            (r"\s+", Text),
        ]
    }


def test_a_text_editor_takes_an_app_s_own_lexer_and_refuses_an_unknown_language() -> None:
    editor = TextEditorView(text="P ncpus 2\nF comm study.comm D 1", language=_ExportLexer())

    assert highlight_lines(editor.text, editor.language) == [
        [(0, 1, "keyword"), (8, 9, "number")],
        [(0, 1, "keyword"), (20, 21, "number")],
    ]
    with pytest.raises(ClassNotFound):  # now, not once a backend shows the text
        editor.language = "no such language"


def test_a_text_editor_saves_its_text_and_says_so(tmp_path: Path) -> None:
    app = Application(build_main_view=DeckMainView)

    app.main_view.deck.export_text(tmp_path / "run.export")

    assert (tmp_path / "run.export").read_text(encoding="utf-8") == EXPORT
    assert app.main_view.status_bar.message == "Saved run.export."


def test_a_path_field_reads_a_relative_path_from_its_base_folder_and_shows_one_inside_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    study, elsewhere = tmp_path / "study", tmp_path / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)  # the process started in another folder
    field = FilePathInputView(base_folder=study, text="inputs/model.med")

    assert (field.path, field.start_folder()) == (study / "inputs" / "model.med", study)
    field.text = str(elsewhere / "model.med")
    assert field.path == elsewhere / "model.med"
    # picked: inside the base folder relative to it, else whole
    inside = study / "inputs" / "model.med"
    assert field.path_text(inside) == str(Path("inputs", "model.med"))
    assert field.path_text(elsewhere / "model.med") == str(elsewhere / "model.med")
    # a relative base folder, from the working folder: inside once both are resolved
    field.base_folder = Path("..", "study")
    assert field.path_text(inside) == str(Path("inputs", "model.med"))
    # changed: the text stays, read from the new folder
    field.text = "inputs/model.med"
    field.base_folder = elsewhere
    assert (field.text, field.path) == ("inputs/model.med", elsewhere / "inputs" / "model.med")


def test_a_path_row_with_restrict_to_roots_refuses_a_path_outside_them_with_a_message(
    tmp_path: Path,
) -> None:
    root = tmp_path / "studies"
    root.mkdir()
    row = FormFilePathInputView(server_roots=(root,), text=str(tmp_path / "run.export"))
    checked: list[str] = []

    def check() -> str | None:
        checked.append(row.text)
        return None if row.text.endswith(".export") else "Pick a .export file."

    row.set_validator(check)
    # by default, the user's own machine on Qt and Textual: outside the roots is a path too
    row.editing_finished.emit()
    assert (row.path, row.log_message) == (tmp_path / "run.export", "")

    row.restrict_to_roots = True
    row.editing_finished.emit()
    # the roots' message, and the app's check not run on a path it can't read
    assert (row.path, row.log_message, row.is_invalid) == (None, row.outside_roots_text, True)
    assert checked == [row.text]

    # a Windows path typed under WSL, read as its mount's: the text stays as typed
    row.normalize_text = lambda text: text.replace("C:", str(root)).replace("\\", "/")
    row.text = "C:\\beam\\beam.comm"
    row.path_picked.emit(root / "beam" / "beam.comm")
    assert (row.path, row.log_message) == (root / "beam" / "beam.comm", "Pick a .export file.")
    assert (row.text, checked[-1]) == ("C:\\beam\\beam.comm", row.text)


@define_view
class _StudyRootsMainView(MainView):
    extension = ".roots"

    study: FormFilePathInputView = Factory(lambda: FormFilePathInputView(restrict_to_roots=True))


def test_a_path_row_without_a_check_of_its_own_shows_the_roots_message_alone_once_opened(
    tmp_path: Path,
) -> None:
    root = tmp_path / "studies"
    root.mkdir()
    view = _StudyRootsMainView()
    # no roots: no check to run, and the app's own message stays
    view.study.log_message = "The last run failed."
    view.study.text = str(tmp_path)
    view.study.editing_finished.emit()
    assert view.study.log_message == "The last run failed."
    view.study.server_roots = (root,)
    view.study.editing_finished.emit()
    assert view.study.log_message == view.study.outside_roots_text
    view.save_state(tmp_path / "study.roots")

    opened = _StudyRootsMainView()
    opened.study.server_roots = (root,)
    opened.load_state(tmp_path / "study.roots")
    # the study keeps the row's message; the next check computes it again
    assert opened.study.log_message == opened.study.outside_roots_text
    opened.study.text = str(root)
    opened.study.editing_finished.emit()
    assert (opened.study.log_message, opened.study.is_invalid) == ("", False)


def test_a_path_by_kind_cell_takes_its_row_s_kind_s_widget_and_base_folder(tmp_path: Path) -> None:
    study, own = tmp_path / "study", tmp_path / "own"
    view = StudyInputsMainView()
    view.show_study(study)
    table = view.files
    table.cell_widgets = {
        **table.cell_widgets,
        PATH: CellWidget.path_by(
            1,
            {
                INPUT_FILE: CellWidget.file_path(server_roots=(tmp_path,)),
                OUTPUT_FOLDER: CellWidget.folder_path(base_folder=own),
            },
            base_folder=study,
        ),
    }
    table.rows = [["Mesh", INPUT_FILE, ""], ["Results", OUTPUT_FOLDER, ""], ["Notes", "Text"], []]

    widgets = [table.cell_widget(row, PATH) for row in range(len(table.rows))]

    kinds = [None if widget is None else widget.kind for widget in widgets]
    assert kinds == [CellKind.FILE_PATH, CellKind.FOLDER_PATH, None, None]
    mesh, results = widgets[0], widgets[1]
    assert mesh is not None
    assert results is not None
    # the kind's own base folder, else the column's; a dialog opens there
    assert (mesh.start_folder(), results.start_folder()) == (study, own)
    assert mesh.path("inputs/mesh.med") == study / "inputs" / "mesh.med"
    assert mesh.path_text(study / "inputs" / "mesh.med") == str(Path("inputs", "mesh.med"))
    without_base = CellWidget.file_path(server_roots=(tmp_path,))
    assert (without_base.start_folder(), CellWidget.save_path().start_folder()) == (tmp_path, None)
    # the kinds' texts follow the language
    view.set_language("fr")
    translated = table.cell_widget(1, PATH)
    assert translated is not None
    assert translated.text == "Choisir un dossier"
    with pytest.raises(ValueError, match="with a COMBOBOX cell"):
        CellWidget.path_by(1, {"Notes": CellWidget.combobox()})


def test_a_path_by_kind_cell_s_kinds_keep_to_their_roots_and_normalize_as_the_column_says() -> None:
    def column_s(text: str) -> str:
        return text.replace("C:", "/mnt/c")

    def own(text: str) -> str:
        return text.replace("D:", "/mnt/d")

    column = CellWidget.path_by(
        0,
        {"input": CellWidget.file_path(), "output": CellWidget.folder_path(normalize_text=own)},
        restrict_to_roots=True,
        normalize_text=column_s,
    )

    inputs, outputs = column.for_row(["input"]), column.for_row(["output"])

    assert inputs is not None
    assert outputs is not None
    assert (inputs.restrict_to_roots, inputs.normalize_text) == (True, column_s)
    # a kind's own `normalize_text`
    assert (outputs.restrict_to_roots, outputs.normalize_text) == (True, own)


def test_saving_the_summary_asks_before_replacing_a_file_unless_the_picker_did(
    tmp_path: Path,
) -> None:
    view = StudyInputsMainView()
    view.status_bar.timeout = 0
    view.show_study(tmp_path)
    field, dialog = view.summary.file, view.replace_file
    summary = tmp_path / "summary.txt"

    view.save_summary()  # nowhere yet
    assert view.status_bar.message == "Type or pick where to save the summary."
    written: list[Path] = []
    view.write_file(field, written.append)
    assert written == []  # nothing to write while empty
    field.text = "summary"  # typed, from the study, its extension added
    view.save_summary()  # a new file: at once
    assert (summary.read_text().count("\n"), dialog.is_visible) == (4, False)
    summary.write_text("kept")
    view.save_summary()
    # the field's own texts
    question = (dialog.title, dialog.text, dialog.accept_text)
    assert question == ("Save as", "summary.txt already exists. Replace it?", "Replace")
    assert dialog.is_visible
    dialog.reject()
    assert summary.read_text() == "kept"
    view.save_summary()
    view.files.rows = view.files.rows[:1]  # changed while the user reads the question
    dialog.accept()
    assert summary.read_text().count("\n") == 4  # the rows of the click
    # agreed in the picker: no question again, for that file only, and one still open closes
    view.save_summary()
    field.remember_pick(summary)
    view.save_summary()
    assert (summary.read_text().count("\n"), dialog.is_visible) == (1, False)
    dialog.open()  # by the app itself: nothing to write once answered
    dialog.accept()
    assert summary.read_text().count("\n") == 1
    field.text = "other.txt"
    assert not field.is_replace_agreed
    # a folder there: asked, then the write fails, which a notification says
    (tmp_path / "other.txt").mkdir()
    view.save_summary()
    dialog.accept()
    assert view.notification.message.startswith("Can't save 'other.txt': ")
    # a path rather than a field: asked too, in the main view's language
    view.set_language("fr")
    view.write_file(summary, written.append)
    assert (dialog.text, dialog.accept_text) == (
        "summary.txt existe déjà. Le remplacer ?",
        "Remplacer",
    )
    dialog.accept()
    assert written == [summary]


# a view's lists: set anew, never changed in place

_CHANGES_IN_PLACE: list[Callable[[list[Any]], object]] = [
    lambda items: items.append(["Ada"]),
    lambda items: items.extend([["Ada"]]),
    lambda items: items.insert(0, ["Ada"]),
    lambda items: items.pop(),
    lambda items: items.remove(["Bob"]),
    lambda items: items.clear(),
    lambda items: items.sort(),
    lambda items: items.reverse(),
    lambda items: items.__setitem__(0, ["Ada"]),
    lambda items: items.__setitem__(slice(0, 1), [["Ada"]]),
    lambda items: items.__delitem__(0),
]


@pytest.mark.parametrize("change", _CHANGES_IN_PLACE)
def test_a_view_s_list_and_its_inner_lists_refuse_a_change_in_place(
    change: Callable[[list[Any]], object],
) -> None:
    table = TableView(rows=[["Bob"]])

    with pytest.raises(TypeError, match=r"^TableView\.rows can't change in place"):
        change(table.rows)
    with pytest.raises(TypeError, match=r"^TableView\.rows can't change in place"):
        change(table.rows[0])

    assert table.rows == [["Bob"]]


def test_a_view_s_list_set_again_or_with_plus_equals_refuses_its_changes_too() -> None:
    points = MapView(points=[MapPoint(latitude=48.9, longitude=2.3)])
    shown = points.points

    points.points += [MapPoint(latitude=45.8, longitude=4.8)]
    points.points *= 2
    assert len(points.points) == 4
    assert len(shown) == 1  # set anew: the list read before is as it was
    with pytest.raises(TypeError, match=r"^MapView\.points can't change in place"):
        points.points.append(MapPoint(latitude=0, longitude=0))

    points.points = [MapPoint(latitude=0, longitude=0)]
    with pytest.raises(TypeError, match=r"^MapView\.points can't change in place"):
        points.points.pop()


def test_a_copy_of_a_view_s_list_is_a_plain_list_to_change() -> None:
    table = TableView(rows=[["Bob"]])

    for copied in (
        list(table.rows),
        copy.copy(table.rows),
        copy.deepcopy(table.rows),
        pickle.loads(pickle.dumps(table.rows)),  # noqa: S301 (our own data)
        [*table.rows, ["Ada"]],
    ):
        copied.append(["Eve"])
        assert type(copied) is list
    assert table.rows == [["Bob"]]


# a view's dicts: set anew, never changed in place

_DICT_CHANGES_IN_PLACE: list[Callable[[dict[int, str]], object]] = [
    lambda filters: filters.__setitem__(0, "Ada"),
    lambda filters: filters.__delitem__(0),
    lambda filters: filters.update({0: "Ada"}),
    lambda filters: filters.pop(0),
    lambda filters: filters.popitem(),
    lambda filters: filters.setdefault(1, "Ada"),
    lambda filters: filters.clear(),
]


@pytest.mark.parametrize("change", _DICT_CHANGES_IN_PLACE)
def test_a_view_s_dict_refuses_a_change_in_place(
    change: Callable[[dict[int, str]], object],
) -> None:
    # in place, a filter skipped the check of its column and the table kept its rows
    table = TableView(headers=["Name"], rows=[["Bob"], ["Eve"]], filterable_columns=[0])
    table.filters = {0: "Bob"}

    with pytest.raises(TypeError, match=r"^TableView\.filters can't change in place"):
        change(table.filters)

    assert table.filters == {0: "Bob"}
    assert table.shown_rows == [0]


def test_a_view_s_dict_set_with_or_equals_is_checked_and_shown() -> None:
    table = TableView(headers=["Name"], rows=[["Bob"], ["Eve"]], filterable_columns=[0])
    shown = table.filters

    table.filters |= {0: "Eve"}
    assert table.shown_rows == [1]
    assert shown == {}  # set anew: the dict read before is as it was
    with pytest.raises(ValueError, match="isn't one of its filterable columns"):
        table.filters |= {1: "Eve"}
    with pytest.raises(TypeError, match=r"^TableView\.filters can't change in place"):
        table.filters[0] = "Bob"


def test_a_copy_of_a_view_s_dict_is_a_plain_dict_to_change() -> None:
    table = TableView(headers=["Name"], rows=[["Bob"]], filterable_columns=[0])
    table.filters = {0: "Bob"}

    for copied in (
        dict(table.filters),
        table.filters.copy(),
        copy.copy(table.filters),
        copy.deepcopy(table.filters),
        pickle.loads(pickle.dumps(table.filters)),  # noqa: S301 (our own data)
        table.filters | {},
    ):
        copied[0] = "Eve"
        assert type(copied) is dict
    assert table.filters == {0: "Bob"}


@define_view
class _TagsView(View):
    tags: dict[str, list[str]] = Factory(dict[str, list[str]])
    counts: defaultdict[str, int] = Factory(lambda: defaultdict(int))


def test_a_view_s_dict_refuses_a_change_in_place_of_its_lists_too() -> None:
    view = _TagsView(tags={"Bob": ["admin"]})

    with pytest.raises(TypeError, match=r"^_TagsView\.tags can't change in place"):
        view.tags["Bob"].append("guest")

    view.tags = {"Eve": ["guest"]}
    with pytest.raises(TypeError, match=r"^_TagsView\.tags can't change in place"):
        view.tags["Eve"].clear()
    assert view.tags == {"Eve": ["guest"]}


def test_a_view_s_dict_taken_from_a_frozen_item_names_the_view_s_field() -> None:
    cell = CellWidget.file_path(extensions={"CSV": (".csv",)})
    path = FilePathInputView()

    path.extensions = cell.extensions

    with pytest.raises(
        TypeError, match=r"^FilePathInputView\.extensions can't change in place.*set a new dict"
    ):
        path.extensions["Text"] = (".txt",)


def test_a_view_s_dict_of_another_kind_keeps_what_its_kind_does() -> None:
    # a `FixedDict` in its place raised KeyError where a defaultdict gives its default
    view = _TagsView()
    assert view.counts["Bob"] == 0

    view.counts = defaultdict(lambda: 1)
    assert view.counts["Eve"] == 1


# the lists and dicts of a frozen item that a view holds: in a new item, never changed in place


@pytest.mark.parametrize(
    ("item", "field", "change"),
    [
        (Series.line("Load", [1, 2], [3, 4]), "x", lambda x: x.append(5.0)),
        (Series.line("Load", [1, 2], [3, 4]), "y", lambda y: y.pop()),
        (PolylineShape(points=[(0, 0), (1, 1)]), "points", lambda points: points.clear()),
        (
            PolygonShape(points=[(0, 0), (1, 0), (0, 1)]),
            "points",
            lambda points: points.__setitem__(0, (5.0, 5.0)),
        ),
        (
            CellWidget.file_path(extensions={"CSV": (".csv",)}),
            "extensions",
            lambda extensions: extensions.update({"Text": (".txt",)}),
        ),
        (
            CellWidget.path_by(0, {"input": CellWidget.file_path()}),
            "editors",
            lambda editors: editors.pop("input"),
        ),
    ],
)
def test_a_frozen_item_s_list_or_dict_refuses_a_change_in_place(
    item: object, field: str, change: Callable[[Any], object]
) -> None:
    # in place, a series' x outgrew its y, and the view holding it drew it as it was
    held = getattr(item, field)
    before = held.copy()
    # a series' lists name its base class, whose functions make it
    owner = "Series" if isinstance(item, Series) else type(item).__name__

    with pytest.raises(
        TypeError, match=rf"^{owner}\.{field} can't change in place.*make a new {owner}"
    ):
        change(held)

    assert getattr(item, field) == before


@define_view
class _LoadPage(View):
    chart: ChartView = child(ChartView, series=[Series.line("Load", [1, 2], [3, 4])])
    inputs: TableView = child(
        TableView,
        headers=["Input"],
        cell_widgets={0: CellWidget.file_path(extensions={"CSV": (".csv",)})},
    )


def test_a_frozen_item_copied_for_each_view_built_refuses_a_change_in_place_too() -> None:
    page = _LoadPage()

    with pytest.raises(TypeError, match=r"^Series\.x can't change in place"):
        page.chart.series[0].x.append(5.0)
    with pytest.raises(TypeError, match=r"^CellWidget\.extensions can't change in place"):
        page.inputs.cell_widgets[0].extensions.clear()

    assert page.chart.series[0].x == [1.0, 2.0]
    assert page.inputs.cell_widgets[0].extensions == {"CSV": (".csv",)}


def test_an_uploaded_file_of_a_path_names_the_user_s_file_without_a_copy(tmp_path: Path) -> None:
    path = tmp_path / "notes.unknowntype"
    path.write_bytes(b"12345")
    assert UploadedFile.of_path(path) == UploadedFile("notes.unknowntype", 5, "", path)


def test_a_file_upload_takes_several_files_at_once_only_with_multiple() -> None:
    shapes = UploadedFile("roads.shp", 1, "", Path("roads.shp"))
    table = UploadedFile("roads.dbf", 2, "", Path("roads.dbf"))
    single = FileUploadView()
    with pytest.raises(ValueError, match="multiple"):
        single.take_files((shapes, table))
    assert single.files == ()
    single_given: list[tuple[UploadedFile, ...]] = []
    single.files_uploaded.connect(single_given.append)
    single.take_file(shapes)
    assert (single.file, single_given) == (shapes, [(shapes,)])

    several = FileUploadView(multiple=True)
    uploaded: list[UploadedFile] = []
    given: list[tuple[UploadedFile, ...]] = []
    several.uploaded.connect(uploaded.append)
    several.files_uploaded.connect(given.append)
    several.take_files(iter([shapes, table]))
    several.take_file(table)
    # one callback for a choice, never one per file before the others are there
    assert (given, uploaded) == ([(shapes, table), (table,)], [])
    assert (several.files, several.file) == ((table,), table)
    with pytest.raises(ValueError, match="at least one"):
        several.take_files(())
    several.clear()
    assert (several.files, several.file) == ((), None)


def test_a_drop_gives_a_folder_s_files_of_the_upload_s_types_and_refuses_another_type(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    study = tmp_path / "study"
    for name in ("b.comm", "a.MED", "notes.txt", ".draft.comm", ".cache/c.comm", "mesh/d.med"):
        (study / name).parent.mkdir(parents=True, exist_ok=True)
        (study / name).write_text("1", encoding="utf-8")
    (study / "empty").mkdir()
    # a link back to the folder: walked, it would never end (Windows may refuse to make it)
    with contextlib.suppress(OSError):
        (study / "mesh" / "back").symlink_to(study, target_is_directory=True)
    types = {"Code_Aster": (".comm", ".med")}
    kept = (study / "a.MED", study / "b.comm", study / "mesh" / "d.med")

    # by their names, its folders' after its own; never hidden, nor of another type
    assert dropped_files([study], types, multiple=True) == kept
    assert dropped_files([study / "b.comm", study / "mesh"], types, multiple=True) == (
        study / "b.comm",
        study / "mesh" / "d.med",
    )
    # without types, any file that isn't hidden
    assert dropped_files([study / "mesh"], {}, multiple=False) == (study / "mesh" / "d.med",)
    assert dropped_files([study / "notes.txt"], {}, multiple=False) == (study / "notes.txt",)
    # a file of another type, or what isn't a file, refuses the whole drop, as on the web
    assert dropped_files([study, study / "notes.txt"], types, multiple=True) is None
    assert dropped_files([tmp_path / "gone.comm"], types, multiple=True) is None
    # a folder holding none, or more files than the upload takes
    assert dropped_files([study / "empty"], types, multiple=True) is None
    assert dropped_files([study], types, multiple=False) is None
    assert dropped_files([study / "mesh"], types, multiple=False) == (study / "mesh" / "d.med",)
    # a folder too large to read in a moment: its 7 entries, hidden ones too, then the mesh's
    monkeypatch.setattr("composeui.core._views.files.MAX_DROP_ENTRIES", 7)
    assert dropped_files([study], types, multiple=True) is None
    assert dropped_files([study / "mesh"], types, multiple=True) == (study / "mesh" / "d.med",)


@pytest.mark.skipif(
    sys.platform == "win32" or os.geteuid() == 0,  # posix only
    reason="a folder that its owner can't read: POSIX's permissions, which root passes",
)
def test_a_drop_with_a_folder_that_can_t_be_read_is_refused_as_on_the_web(tmp_path: Path) -> None:
    (tmp_path / "study" / "locked").mkdir(parents=True)
    (tmp_path / "study" / "a.comm").write_text("1", encoding="utf-8")
    (tmp_path / "study" / "locked").chmod(0)
    try:
        assert dropped_files([tmp_path / "study"], {}, multiple=True) is None
    finally:
        (tmp_path / "study" / "locked").chmod(0o700)


def test_a_stream_is_saved_in_a_job_and_a_failure_or_a_cancel_leaves_the_file_as_it_was(
    tmp_path: Path,
) -> None:
    main_view = Application(build_main_view=ReportMainView).main_view
    main_view.status_bar.timeout = 0  # no timer clearing the message after the test
    target = tmp_path / "out.csv"
    rows = [f"{row},row\n" for row in range(100_000)]
    started, go = threading.Event(), threading.Event()

    def fails(sink: BinaryIO) -> None:
        sink.write(b"partial")
        msg = "source gone"
        raise ValueError(msg)

    def waits(sink: BinaryIO) -> None:
        started.set()
        assert go.wait(10)
        sink.write(bytes(DOWNLOAD_CHUNK_SIZE))

    def write(sink: BinaryIO) -> None:
        # closes the file it writes to: ComposeUI's close after it does nothing
        with io.TextIOWrapper(sink, encoding="utf-8", newline="") as text:
            text.writelines(rows)

    save_download(main_view, target, StreamContent(write))
    main_view.jobs.wait()
    saved = main_view.status_bar.message
    save_download(main_view, target, StreamContent(fails))
    main_view.jobs.wait()
    failed = main_view.notification.message
    save_download(main_view, target, StreamContent(waits))
    assert started.wait(10)
    main_view.jobs.cancel()  # as New, Open and closing the app do
    go.set()
    main_view.jobs.wait()

    assert saved == "Saved out.csv."
    assert failed == "Can't save to out.csv: source gone."
    # a cancel says nothing
    assert (main_view.status_bar.message, main_view.notification.message) == (saved, failed)
    assert target.read_text(encoding="utf-8") == "".join(rows)
    assert list(tmp_path.iterdir()) == [target]  # no partial file left


def test_arrow_writes_a_parquet_file_to_a_stream(tmp_path: Path) -> None:
    pa: Any = pytest.importorskip("pyarrow")
    pq: Any = pytest.importorskip("pyarrow.parquet")
    table = pa.table({"id": list(range(100_000)), "name": ["row"] * 100_000})
    main_view = Application(build_main_view=ReportMainView).main_view

    def write(sink: BinaryIO) -> None:
        # in a file that can't seek: Parquet's footer comes last
        with pq.ParquetWriter(sink, table.schema) as writer:
            for batch in table.to_batches(10_000):
                writer.write_batch(batch)

    save_download(main_view, tmp_path / "out.parquet", StreamContent(write))
    main_view.jobs.wait()

    assert pq.read_table(tmp_path / "out.parquet").equals(table)


def test_an_app_s_test_reads_the_files_it_gives_without_a_backend() -> None:
    app = Application(build_main_view=ReportMainView)

    app.main_view.export.clicked.emit()
    app.main_view.later.clicked.emit()
    app.main_view.jobs.wait()  # the job's file then given, on the test's thread

    assert [(file.filename, file.content) for file in app.main_view.downloads] == [
        ("report é.csv", b"a,b\n1,2\n"),  # without the folder
        ("later.csv", b"a,b\n1,2\n"),
    ]


def test_a_download_view_gives_the_name_and_type_its_content_chooses_at_the_click() -> None:
    main_view = Application(build_main_view=ReportMainView).main_view

    # a type that no extension gives: not guessed from the name
    main_view.report = DownloadedFile("runs/run-1.out", b"one", "text/plain")
    main_view.export.clicked.emit()
    main_view.report = DownloadedFile("run-2.out", b"two", "text/plain")
    main_view.later.clicked.emit()
    main_view.jobs.wait()

    assert [(file.filename, file.content, file.media_type) for file in main_view.downloads] == [
        ("run-1.out", b"one", "text/plain"),  # without the folder
        ("run-2.out", b"two", "text/plain"),
    ]


@define_view
class _RunsMainView(MainView):
    """Export gives the selected run's file, made in a job that waits for `gate`."""

    has_file_menu = False

    run: InputView = Factory(InputView)
    export: DownloadView = Factory(
        lambda self: DownloadView(
            filename="run.zip", in_job=True, enabled_if=lambda: bool(self.run.text)
        ),
        takes_self=True,
    )

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.gate = threading.Event()
        self.export.content = self.archive

    def archive(self) -> bytes:
        self.gate.wait(10)
        return b"zip"


@define_view
class _RunsLaterMainView(_RunsMainView):
    """The same Export, given its condition once it is built, as an app's view sets it."""

    export: DownloadView = Factory(lambda: DownloadView(filename="run.zip", in_job=True))

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.export.enabled_if = lambda: bool(self.run.text)


@pytest.mark.parametrize("main_view_type", [_RunsMainView, _RunsLaterMainView])
def test_a_download_view_is_enabled_only_while_its_condition_holds_and_no_file_is_made(
    main_view_type: type[_RunsMainView],
) -> None:
    main_view = Application(build_main_view=main_view_type).main_view
    download = main_view.export
    no_run = download.is_enabled
    main_view.run.text = "run-1"
    selected = download.is_enabled
    try:
        download.clicked.emit()
        making = download.is_enabled
        main_view.run.text = ""
    finally:
        main_view.gate.set()
        main_view.jobs.wait()
    made_without_run = download.is_enabled
    download.enabled_if = lambda: True
    replaced = download.is_enabled

    assert (no_run, selected, making, made_without_run, replaced) == (
        False,
        True,
        False,
        False,  # the job's end doesn't enable it while no run is selected
        True,
    )
    assert [file.content for file in main_view.downloads] == [b"zip"]


@define_view
class _PreparedMainView(MainView):
    """Export names its file after the run, read on the main thread at the click."""

    has_file_menu = False

    run: InputView = Factory(InputView)
    export: DownloadView = Factory(DownloadView)

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.threads: list[str] = []
        self.export.prepare = self.selected_run
        self.export.content = self.archive

    def selected_run(self) -> tuple[str, int]:
        self.threads.append(threading.current_thread().name)
        if not self.run.text:
            msg = "Select a run"
            raise ValueError(msg)
        return self.run.text, 2

    def archive(self, run: str, parts: int) -> DownloadedFile:
        self.threads.append(threading.current_thread().name)
        return DownloadedFile(f"{run}.zip", b"zip" * parts, "application/zip")


@pytest.mark.parametrize("in_job", [False, True])
def test_a_download_view_s_prepare_reads_the_views_on_the_main_thread_for_its_content(
    in_job: bool,
) -> None:
    main_view = Application(build_main_view=_PreparedMainView).main_view
    main_view.export.in_job = in_job
    main_view.run.text = "run-1"

    main_view.export.clicked.emit()
    main_view.jobs.wait()

    assert main_view.threads[0] == threading.main_thread().name
    assert (main_view.threads[1] != main_view.threads[0]) is in_job
    assert [(file.filename, file.content) for file in main_view.downloads] == [
        ("run-1.zip", b"zipzip")
    ]


@pytest.mark.parametrize("error", [ValueError("Select a run"), OSError("Run folder is gone")])
def test_a_download_view_s_prepare_refuses_the_click_with_its_error_as_notification(
    error: Exception,
) -> None:
    main_view = Application(build_main_view=_PreparedMainView).main_view
    main_view.export.in_job = True

    def refuse() -> tuple[str, int]:
        raise error

    main_view.export.prepare = refuse

    main_view.export.clicked.emit()
    main_view.jobs.wait()

    assert main_view.threads == []  # content never ran
    assert main_view.downloads == []
    assert (main_view.notification.message, main_view.notification.kind) == (
        str(error),
        LogType.ERROR,
    )


@pytest.mark.parametrize("in_job", [False, True])
def test_a_download_view_tells_why_its_file_can_t_be_made_with_or_without_a_job(
    in_job: bool,
) -> None:
    main_view = Application(build_main_view=_PreparedMainView).main_view
    main_view.export.in_job = in_job
    main_view.export.prepare = None

    def fail() -> bytes:
        msg = "disk full"
        raise OSError(msg)

    main_view.export.content = fail

    main_view.export.clicked.emit()
    main_view.jobs.wait()

    assert main_view.downloads == []
    assert (main_view.notification.message, main_view.notification.kind) == (
        "Can't make the file: disk full.",
        LogType.ERROR,
    )


def test_a_download_view_without_a_job_lets_a_bug_in_its_content_escape_as_a_job_does() -> None:
    main_view = Application(build_main_view=_PreparedMainView).main_view
    main_view.export.prepare = None

    def broken() -> bytes:
        msg = "can't concat str to bytes"  # as a bug in the app's code raises
        raise TypeError(msg)

    main_view.export.content = broken

    with pytest.raises(TypeError):
        main_view.export.clicked.emit()

    assert main_view.notification.message == ""


@pytest.mark.parametrize(
    ("make", "name"),
    [
        (lambda: TableView(max_height=0), "TableView.max_height"),
        (lambda: SourceTableView(max_height=0), "SourceTableView.max_height"),
        (lambda: TreeView(max_height=0), "TreeView.max_height"),
        (lambda: MarkdownView(max_height=0), "MarkdownView.max_height"),
        (lambda: FormDialogView(max_height=0), "FormDialogView.max_height"),
        (lambda: TextEditorView(height=0), "TextEditorView.height"),
    ],
)
def test_a_view_refuses_a_height_that_is_not_positive(make: Callable[[], View], name: str) -> None:
    with pytest.raises(ValueError, match=rf"{re.escape(name)} to 0: it must be positive"):
        make()


@pytest.mark.parametrize(
    ("text", "number"),
    [("1.5", 1.5), (" 1,5 ", 1.5), ("+1,", 1.0), (",5", 0.5), ("-.5", -0.5), ("1E3", 1000.0)],
)
def test_a_decimal_number_is_read_with_a_point_or_a_comma(text: str, number: float) -> None:
    assert parse_decimal(text) == number


@pytest.mark.parametrize(
    "text",
    [
        *("nan", "-inf", "1e999", "1_000", "\u0661"),  # `float` reads these, an Arabic digit too
        *("", ",", "-", "1e", "e5", "1,2,3", "1 000", "1,000.5", "abc"),
    ],
)
def test_a_text_that_is_no_decimal_number_is_refused(text: str) -> None:
    with pytest.raises(ValueError, match="number"):
        parse_decimal(text)


@define_view
class _CountView(View):
    count: int = attrs.field(default=0, converter=int, validator=_not_negative)


def _rounded(value: Optional[float]) -> Optional[float]:
    return None if value is None else round(value, 1)


@define_view
class _WidthView(FloatInputView):
    value: Optional[float] = attrs.field(default=None, converter=_rounded)


@define_view
class _MaterialsView(CheckListView[str]):
    """Takes oak for wood."""

    selected: list[str] = attrs.field(
        factory=list, converter=lambda names: ["wood" if name == "oak" else name for name in names]
    )


@define_view
class _TotalView(View):
    total: float = attrs.field(converter=lambda values: float(sum(values)))


def test_a_converter_takes_an_array_and_one_new_in_a_subclass_runs_as_code_sets_the_field() -> None:
    np = pytest.importorskip("numpy")
    view = _TotalView(total=[])  # type: ignore[arg-type]
    view.total = np.array([1.5, 2.5])
    assert view.total == 4.0
    width = _WidthView()
    width.value = 1.26
    assert width.value == 1.3
    materials = _MaterialsView(values={"Wood": "wood", "Steel": "steel"}, selected=["steel", "oak"])
    assert materials.selected == ["wood", "steel"]
    materials.selected = ["steel"]
    materials.selected = ["steel", "oak"]
    assert materials.selected == ["wood", "steel"]
    with pytest.raises(ValueError, match="glass"):
        materials.selected = ["glass"]


def _with_next(numbers: list[int]) -> list[int]:
    return sorted({*numbers, max(numbers) + 1}) if numbers else []


@define_view
class _LevelsView(CheckListView[int]):
    """Checks the next level too: its converter changes its own result."""

    selected: list[int] = attrs.field(factory=list, converter=_with_next)


@define_view
class _LevelsMainView(MainView):
    levels: _LevelsView = child(
        _LevelsView, values={str(level): level for level in range(6)}, selected=[1]
    )


def test_a_choice_that_the_view_held_is_not_converted_again(tmp_path: Path) -> None:
    main_view = _LevelsMainView()
    levels = main_view.levels
    assert levels.selected == [1, 2]
    main_view.save_state(tmp_path / "study")
    levels.selected = [3]
    main_view.load_state(tmp_path / "study")
    assert levels.selected == [1, 2]
    levels.selected = [3]
    main_view.reset_state()
    assert levels.selected == [1, 2]
    levels.values = {"1": 1, "4": 4}  # 2 is gone: nothing takes its place
    assert levels.selected == [1]


@define_view
class _StepView(ComboBoxView[int]):
    """Takes the next step, 0 without one: its converter changes its own result."""

    value: Optional[int] = attrs.field(
        default=None, converter=lambda step: 0 if step is None else step + 1
    )


@define_view
class _StepMainView(MainView):
    step: _StepView = child(_StepView, values={str(step): step for step in range(6)}, value=1)


def test_one_choice_that_the_view_held_is_not_converted_again(tmp_path: Path) -> None:
    main_view = _StepMainView()
    step = main_view.step
    assert step.value == 2
    main_view.save_state(tmp_path / "study")
    step.value = 3
    main_view.load_state(tmp_path / "study")
    assert step.value == 2
    step.value = 3
    main_view.reset_state()
    assert step.value == 2
    step.values = {"5": 5}  # 2 is gone: nothing takes its place
    assert step.value is None


def test_a_converter_runs_on_a_value_that_code_sets_before_the_validator() -> None:
    view = _CountView()
    view.count = "7"  # type: ignore[assignment]
    assert view.count == 7
    with pytest.raises(ValueError, match="negative"):
        view.count = "-7"  # type: ignore[assignment]
    assert view.count == 7


@pytest.mark.parametrize("size", [(600, 800), (1200, 400)])
def test_a_window_refuses_to_open_below_its_least_size(size: tuple[int, int]) -> None:
    with pytest.raises(ValueError, match=r"is below minimum_size=\(720, 480\)"):
        QtWindow(size=size)


@pytest.mark.parametrize("size", [(0, 400), (900, -1), (0, None)])
def test_a_dialog_refuses_a_size_that_is_not_positive(size: tuple[int, Optional[int]]) -> None:
    with pytest.raises(ValueError, match="must be a positive width and height"):
        QtDialog(size=size)


def test_a_dialog_refuses_a_number_of_columns_that_is_not_positive() -> None:
    with pytest.raises(ValueError, match="must be a positive number of columns"):
        TextualDialog(width=0)


def test_a_dialog_refuses_a_number_of_pixels_that_is_not_positive() -> None:
    with pytest.raises(ValueError, match="must be a PageWidth or a positive number of pixels"):
        WebDialog(width=0)


@pytest.mark.parametrize(
    ("base", "name", "value", "replacement"),
    [
        (MainView, "width", PageWidth.WIDE, "web = WebPage(width="),
        (PageView, "width", PageWidth.WIDE, "web = WebPage(width="),
        (MainView, "has_card", False, "web = WebPage(has_card="),
        (PageView, "has_card", False, "web = WebPage(has_card="),
        (MainView, "minimum_width", 900, "qt = QtWindow(minimum_size="),
        (MainView, "minimum_height", 600, "qt = QtWindow(minimum_size="),
        (MainView, "max_upload_size", 1024, "web_settings=WebSettings(max_upload_size="),
        (MainView, "max_study_size", 1024, "web_settings=WebSettings(max_study_size="),
        (MainView, "min_free_disk", 0, "web_settings=WebSettings(min_free_disk="),
    ],
)
def test_a_class_that_sets_a_setting_that_moved_is_refused_with_what_replaces_it(
    base: type[View], name: str, value: object, replacement: str
) -> None:
    # without `define_view`, as a mixin's too: no field is new
    with pytest.raises(TypeError, match=re.escape(replacement)):
        type("OldView", (base,), {name: value})()


@define_view
class _OldWindowMainView(MainView):
    minimum_width: int = 900  # with its type, as a field's new default needs


def test_a_field_that_sets_a_setting_that_moved_is_refused_too() -> None:
    with pytest.raises(TypeError, match="sets minimum_width, which changes nothing"):
        _OldWindowMainView()


@define_view
class _WidthPage(PageView):
    width: LabelView = child(LabelView)
    minimum_width: int = 5  # the app's own: a page never had this setting


def test_a_page_can_name_its_own_fields_as_a_setting_that_it_did_not_have() -> None:
    page = _WidthPage()

    assert isinstance(page.width, LabelView)
    assert page.minimum_width == 5


@define_view
class _WebPageOfLinks(PageView):
    web: LabelView = child(LabelView)  # type: ignore[assignment,misc]  # ty: ignore[invalid-attribute-override]


@define_view
class _QtMainView(MainView):
    qt: LabelView = child(LabelView)  # type: ignore[assignment,misc]  # ty: ignore[invalid-attribute-override]


@define_view
class _WebDialogOfLinks(FormDialogView):
    web: LabelView = child(LabelView)  # type: ignore[assignment]  # ty: ignore[invalid-attribute-override]


@define_view
class _QtDialogOfLinks(FormDialogView):
    qt: LabelView = child(LabelView)  # type: ignore[assignment]  # ty: ignore[invalid-attribute-override]


@define_view
class _TextualDialogOfLinks(FormDialogView):
    textual: LabelView = child(LabelView)  # type: ignore[assignment]  # ty: ignore[invalid-attribute-override]


@pytest.mark.parametrize(
    ("view_type", "message"),
    [
        (_WebPageOfLinks, "_WebPageOfLinks.web must be a WebPage"),
        (_QtMainView, "_QtMainView.qt must be a QtWindow"),
        (_WebDialogOfLinks, "'web' must be .*WebDialog"),
        (_QtDialogOfLinks, "'qt' must be .*QtDialog"),
        (_TextualDialogOfLinks, "'textual' must be .*TextualDialog"),
    ],
)
def test_a_view_named_as_a_backend_s_setting_is_refused_as_the_app_builds_it(
    view_type: type[View], message: str
) -> None:
    with pytest.raises(TypeError, match=message):
        view_type()
