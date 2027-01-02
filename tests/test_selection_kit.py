"""The tests that `composeui.testing` gives the author of a widget whose user selects rows."""

from __future__ import annotations

import enum
import sys
from typing import TYPE_CHECKING, Any, ClassVar, Optional

import pytest

pytest.importorskip("qtpy")
pytest.importorskip("textual")
pytest.importorskip("textual_fspicker")
pytest.importorskip("starlette")
pytest.importorskip("httpx2" if sys.version_info >= (3, 11) else "httpx")

import attrs
from markupsafe import Markup
from typing_extensions import override

import composeui as cui
from composeui.testing import SelectionWidgetTests
from composeui.testing.qt import QtTools
from composeui.testing.textual import TextualTools
from composeui.testing.web import Element, WebTools
from composeui.webcore.markup import Html
from composeui.webcore.webrenderer import WebRenderer

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence
    from pathlib import Path

    from composeui.qtcore.widgets.qfiltertable import QFilterTable
    from composeui.textualcore.widgets.composefiltertable import ComposeFilterTable


class _TableOnQt(QtTools):
    @override
    def selected(self, widget: QFilterTable) -> list[str]:
        rows = widget.table.selectionModel().selectedRows()
        return [str(index.data()) for index in rows]

    @override
    async def select(self, widget: QFilterTable, position: int) -> None:
        table = widget.table
        place = table.visualRect(table.model().index(position, 0)).center()
        await self.click(widget, table.viewport().mapTo(widget, place))


class _TableOnTextual(TextualTools):
    @override
    def selected(self, widget: ComposeFilterTable) -> list[str]:
        table = widget.table
        rows = [table.get_row_at(position) for position in range(table.row_count)]
        if len(table.columns) > 1:  # a column of check marks, then the rooms
            return [str(room) for mark, room in rows if str(mark) != ""]
        return [str(rows[table.cursor_row][0])] if table.show_cursor else []

    @override
    async def select(self, widget: ComposeFilterTable, position: int) -> None:
        # below the header's line, past the check marks
        await self.pilot.click(widget.table, offset=(6, position + 1))
        await self.pilot.pause()


class _TableOnWeb(WebTools):
    @override
    def selected(self, widget: Element) -> list[str]:
        return [
            row.text.strip()
            for row in _rows(widget)
            if "true" in (row.attributes.get("aria-current"), row.attributes.get("aria-selected"))
        ]

    @override
    async def select(self, widget: Element, position: int) -> None:
        assert position < len(_rows(widget))
        # what the row's `hx-vals` holds, but while the table is disabled: the server refuses it
        await self.send(event="select", row=str(position))


def _rows(table: Element) -> list[Element]:
    return [part for part in table.descendants if part.tag == "tr"][1:]  # past the headers


class TestTable(SelectionWidgetTests):
    backends: ClassVar = {"qt": _TableOnQt, "textual": _TableOnTextual, "web": _TableOnWeb}
    field = "selected_rows"
    signal = "selection_changed"
    rows = "rows"
    other_rows: ClassVar = [["Attic"], ["Bedroom"], ["Hall"]]
    also_set: ClassVar = {"headers": ["Place"]}

    @override
    def build(self) -> cui.TableView:
        return cui.TableView(
            headers=["Room"],
            rows=[["Hall"], ["Kitchen"], ["Attic"]],
            selected_rows=[0],
            selection_mode=(
                cui.SelectionMode.MULTIPLE if self.selects_several else cui.SelectionMode.SINGLE
            ),
        )

    @override
    def text_of(self, view: Any, position: int) -> str:
        text: str = view.rows[position][0]
        return text


class TestTableSelectingSeveral(TestTable):
    selects_several = True


class _Defect(enum.Enum):
    """What the picker below does wrong."""

    ADDS_TO_THE_ROW = enum.auto()
    REPLACES_THE_ROWS = enum.auto()
    NEVER_REMOVES = enum.auto()
    FORGETS_THE_APP_S = enum.auto()
    LOOKS_UP_THE_OLD_ROWS = enum.auto()
    SHOWS_THE_OLD_ROWS = enum.auto()
    REPORTS_THE_OLD_ROW = enum.auto()
    REPORTS_TWICE = enum.auto()
    REPORTS_NO_EMPTY_SELECTION = enum.auto()
    IS_SILENT_AFTER_THE_APP = enum.auto()
    WORKS_TWICE = enum.auto()
    KEEPS_THE_OLD_ROW_MARKED = enum.auto()
    SHOWS_ONE_ROW_OF_THE_APP = enum.auto()
    IGNORES_AN_EMPTY_SELECTION_OF_THE_APP = enum.auto()
    REPORTS_NEW_ROWS = enum.auto()
    FORGETS_ITS_SELECTION = enum.auto()
    WORKS_WHILE_DISABLED = enum.auto()


@cui.define_view(renderer_key="tests_kit.picker", web="tests.test_selection_kit:_Picker")
class _PickerView(cui.View):
    defect: Optional[_Defect] = attrs.field(default=None, on_setattr=attrs.setters.NO_OP)
    selects_several: bool = False
    rooms: list[str] = attrs.field(factory=list)
    chosen: list[str] = attrs.field(factory=list)
    picked: cui.Signal[list[str]] = attrs.field(factory=cui.Signal)


class _Picker(WebRenderer[_PickerView]):
    """Rooms, which a click picks by their position."""

    _role = "picker"

    def __init__(self, view: _PickerView) -> None:
        super().__init__(view)
        self._first_rooms = list(view.rooms)
        self._last_picked = list(view.chosen)
        self._shown = list(view.chosen)
        self._clicks = 0
        self._is_clicked = self._is_silent = False
        self._refresh_dispatcher.update({"rooms": self._show_rooms, "chosen": self._show_chosen})

    def _show_rooms(self, view: _PickerView, widget: str, rooms: list[str]) -> None:
        self._mark_dirty(view, widget, rooms)
        if view.defect is _Defect.REPORTS_NEW_ROWS:
            view.picked.emit(view.chosen)
        if view.defect is _Defect.FORGETS_ITS_SELECTION:  # as the `clear` of a list of Qt
            self._shown = []

    def _show_chosen(self, view: _PickerView, widget: str, chosen: list[str]) -> None:
        if view.defect is _Defect.KEEPS_THE_OLD_ROW_MARKED:
            self._shown = [*self._shown, *chosen]
        elif view.defect is _Defect.SHOWS_ONE_ROW_OF_THE_APP and not self._is_clicked:
            self._shown = chosen[-1:]
        elif view.defect is _Defect.IGNORES_AN_EMPTY_SELECTION_OF_THE_APP and not self._is_clicked:
            self._shown = list(chosen) or self._shown
        else:
            self._shown = list(chosen)
        if view.defect is _Defect.IS_SILENT_AFTER_THE_APP and not self._is_clicked:
            self._is_silent = True
        self._mark_dirty(view, widget, chosen)

    @property
    @override
    def takes_events(self) -> bool:
        return self._view.defect is _Defect.WORKS_WHILE_DISABLED or super().takes_events

    @override
    def to_html(self, *, oob: bool = False) -> Markup:
        shows_old = self._view.defect is _Defect.SHOWS_THE_OLD_ROWS
        texts = self._first_rooms if shows_old else self._view.rooms
        rows = [
            Html('<li aria-selected="{}">{}</li>').format(
                "true" if room in self._shown else "false", text
            )
            for room, text in zip(self._view.rooms, texts)
        ]
        return Html("<ul {}>{}</ul>").format(self._root_attributes(oob=oob), Markup("").join(rows))

    @override
    def dispatch(self, event: str, form: Mapping[str, str]) -> None:
        view, defect = self._view, self._view.defect
        looks_up_old = defect is _Defect.LOOKS_UP_THE_OLD_ROWS
        room = (self._first_rooms if looks_up_old else view.rooms)[int(form["row"])]
        before = self._last_picked if defect is _Defect.FORGETS_THE_APP_S else view.chosen
        adds = view.selects_several or defect is _Defect.ADDS_TO_THE_ROW
        if not adds or defect is _Defect.REPLACES_THE_ROWS:
            picked = [room]
        elif room in before and defect is not _Defect.NEVER_REMOVES:
            picked = [name for name in before if name != room]
        else:
            picked = [*before, room]
        self._clicks += 1
        if picked == before or (defect is _Defect.WORKS_TWICE and self._clicks > 2):
            return
        self._last_picked = picked
        self._is_clicked = True
        with self.giving_back():
            view.chosen = picked
        self._is_clicked = False
        if self._is_silent or (defect is _Defect.REPORTS_NO_EMPTY_SELECTION and picked == []):
            return
        if defect is _Defect.REPORTS_THE_OLD_ROW:
            view.picked.emit([self._first_rooms[int(form["row"])]])
            return
        view.picked.emit(view.chosen)
        if defect is _Defect.REPORTS_TWICE:
            view.picked.emit(view.chosen)


class _PickerOnWeb(WebTools):
    @override
    def selected(self, widget: Element) -> list[str]:
        rows = widget.descendants
        return [row.text for row in rows if row.attributes["aria-selected"] == "true"]

    @override
    async def select(self, widget: Element, position: int) -> None:
        await self.send(event="click", row=str(position))


class _PickerRules(SelectionWidgetTests):
    field = "chosen"
    signal = "picked"
    rows = "rooms"
    other_rows: ClassVar = ["Attic", "Bedroom", "Hall"]
    also_set: ClassVar = {"rooms": ["Hall", "Cellar"]}

    def __init__(self, defect: _Defect | None = None) -> None:
        self._defect = defect

    @override
    def build(self) -> _PickerView:
        return _PickerView(
            defect=self._defect,
            selects_several=self.selects_several,
            rooms=["Hall", "Kitchen", "Attic"],
            chosen=["Hall"],
        )

    @override
    def selection_of(self, view: Any, positions: Sequence[int]) -> list[str]:
        return [view.rooms[position] for position in positions]


class _SeveralRules(_PickerRules):
    selects_several = True


class _OneNameRules(_PickerRules):
    """The rules of a field that takes one row, no longer there once the app gave other rows."""

    other_rows: ClassVar = ["Attic", "Bedroom"]

    @override
    def selection_of(self, view: Any, positions: Sequence[int]) -> list[str]:
        (position,) = positions
        return [view.rooms[position]]


_DISABLED = "test_it_takes_no_change_while_disabled"
_EACH_CLICK = "test_each_click_takes_the_place_of_the_row_selected_or_adds_and_removes_it"
_OTHER_ROWS = "test_a_click_selects_the_row_shown_there_once_the_app_gave_other_rows"
_STUDY = "test_it_shows_the_value_of_a_study_that_the_user_opens"


async def _run(
    rules: SelectionWidgetTests, rule: str, request: pytest.FixtureRequest, tmp_path: Path
) -> None:
    test, tools = getattr(rules, rule), _PickerOnWeb(request)
    await (test(tools, tmp_path) if rule == _STUDY else test(tools))


@pytest.mark.asyncio
@pytest.mark.parametrize("rules", [_PickerRules, _SeveralRules, _OneNameRules])
@pytest.mark.parametrize(
    "rule", [name for name in dir(SelectionWidgetTests) if name.startswith("test_")]
)
async def test_a_widget_without_a_defect_passes_each_rule(
    rule: str, rules: type[_PickerRules], request: pytest.FixtureRequest, tmp_path: Path
) -> None:
    await _run(rules(), rule, request, tmp_path)


_HOLDS = "the view holds another value"
_SHOWS = "look selected aren't the view's"
_ONCE = "each click isn't reported once"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("rules", "rule", "message"),
    [
        (_PickerRules(_Defect.ADDS_TO_THE_ROW), _EACH_CLICK, _HOLDS),
        (_SeveralRules(_Defect.REPLACES_THE_ROWS), _EACH_CLICK, _HOLDS),
        (_SeveralRules(_Defect.NEVER_REMOVES), _EACH_CLICK, _HOLDS),
        (_PickerRules(_Defect.FORGETS_THE_APP_S), _EACH_CLICK, _HOLDS),
        (_SeveralRules(_Defect.FORGETS_THE_APP_S), _EACH_CLICK, _HOLDS),
        (_PickerRules(_Defect.LOOKS_UP_THE_OLD_ROWS), _OTHER_ROWS, _HOLDS),
        (_PickerRules(_Defect.SHOWS_THE_OLD_ROWS), _OTHER_ROWS, _SHOWS),
        (_PickerRules(_Defect.REPORTS_THE_OLD_ROW), _OTHER_ROWS, "reported isn't the one shown"),
        (_PickerRules(_Defect.REPORTS_TWICE), _EACH_CLICK, _ONCE),
        (_SeveralRules(_Defect.REPORTS_NO_EMPTY_SELECTION), _EACH_CLICK, _ONCE),
        (_PickerRules(_Defect.IS_SILENT_AFTER_THE_APP), _EACH_CLICK, "after the app's selection"),
        (_PickerRules(_Defect.WORKS_TWICE), _EACH_CLICK, _HOLDS),
        (_PickerRules(_Defect.KEEPS_THE_OLD_ROW_MARKED), _EACH_CLICK, _SHOWS),
        (_SeveralRules(_Defect.SHOWS_ONE_ROW_OF_THE_APP), _EACH_CLICK, _SHOWS),
        (_SeveralRules(_Defect.IGNORES_AN_EMPTY_SELECTION_OF_THE_APP), _EACH_CLICK, _SHOWS),
        (_PickerRules(_Defect.REPORTS_NEW_ROWS), _OTHER_ROWS, "new rows are reported"),
        (_PickerRules(_Defect.FORGETS_ITS_SELECTION), _OTHER_ROWS, _SHOWS),
        (_PickerRules(_Defect.WORKS_WHILE_DISABLED), _DISABLED, "the app's answer"),
    ],
)
async def test_a_rule_catches_its_defect(
    rules: _PickerRules,
    rule: str,
    message: str,
    request: pytest.FixtureRequest,
    tmp_path: Path,
) -> None:
    with pytest.raises(AssertionError, match=message):
        await _run(rules, rule, request, tmp_path)


class _ManyRooms(_SeveralRules):
    calls = 0

    @override
    def build(self) -> _PickerView:
        view = super().build()
        view.rooms = [*view.rooms, *(f"Room {number}" for number in range(200))]
        return view

    @override
    def selection_of(self, view: Any, positions: Sequence[int]) -> list[str]:
        self.calls += 1
        return super().selection_of(view, positions)


@pytest.mark.asyncio
async def test_many_rows_take_no_try_of_each_group_of_them(
    request: pytest.FixtureRequest, tmp_path: Path
) -> None:
    rules = _ManyRooms()
    await _run(rules, _EACH_CLICK, request, tmp_path)  # it empties the selection: no row matches
    assert rules.calls < 3000  # a million for each group of three


class _NoSelection(_PickerRules):
    @override
    def build(self) -> _PickerView:
        return _PickerView(rooms=["Hall", "Kitchen", "Attic"])


class _TwoRooms(_PickerRules):
    @override
    def build(self) -> _PickerView:
        return _PickerView(rooms=["Hall", "Kitchen"], chosen=["Hall"])


class _SameRoom(_PickerRules):
    other_rows: ClassVar = ["Attic", "Kitchen", "Hall"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("rules", "message"),
    [
        (_NoSelection, r"`build` selects \[\], and `selection_of` gives \['Hall'\]"),
        (_TwoRooms, "fewer than three rows"),
        (_SameRoom, "`other_rows` has 'Kitchen' at the same place"),
    ],
)
async def test_a_mistake_in_the_description_of_a_widget_is_told(
    rules: type[_PickerRules], message: str, request: pytest.FixtureRequest, tmp_path: Path
) -> None:
    with pytest.raises(AssertionError, match=message):
        await _run(rules(), _OTHER_ROWS, request, tmp_path)
