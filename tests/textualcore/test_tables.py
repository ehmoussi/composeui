"""Tests of the Textual tables and their filter bars."""

from __future__ import annotations

import pytest

pytest.importorskip("textual")
pytest.importorskip("textual_fspicker")

from pathlib import Path
from typing import TYPE_CHECKING, Any, ClassVar, Optional

from attrs import Factory
from rich.color import Color
from rich.style import Style
from textual.app import App
from textual.binding import Binding
from textual.containers import VerticalScroll
from textual.coordinate import Coordinate
from textual.events import Click
from textual.render import measure
from textual.screen import ModalScreen
from textual.widgets import (
    DataTable,
    Footer,
    Input,
)
from textual_fspicker.parts import DirectoryNavigation
from typing_extensions import override

from composeui.core.application import _add_reference_to_signals
from composeui.core.registry import RendererType
from composeui.core.view import (
    ButtonView,
    CellStyle,
    CellWidget,
    Column,
    ContentDialogView,
    ListSource,
    MainView,
    NodeMark,
    Orientation,
    PageView,
    Router,
    SelectionMode,
    SourceTableView,
    SplitterView,
    T,
    TableView,
    VerticalView,
    View,
    child,
    define_view,
    replace_cell,
)
from composeui.textualcore._renderers.navigation import TextualMainRenderer
from composeui.textualcore.textualrenderer import PIXELS_PER_ROW, TextualWidgetRenderer
from composeui.textualcore.widgets.composefilepathinput import (
    ReplaceFileScreen,
)
from composeui.textualcore.widgets.composefiltertable import (
    ComposeFilterBar,
    ComposeFilterChip,
    ComposeFilterTable,
)
from composeui.textualcore.widgets.composeformdialog import ComposeFormDialog
from composeui.textualcore.widgets.composemenubutton import ComposeMenuPopup
from composeui.textualcore.widgets.composesourcetable import (
    ComposeDataFilterTable,
    ComposeSourceTable,
)
from composeui.textualcore.widgets.composetable import (
    ComposeOptionPicker,
    ComposeRowEditor,
    ComposeTable,
)
from tests.horizontal import HorizontalMainView
from tests.links import LinksMainView
from tests.pipeform import PipeMainView
from tests.studyfiles import StudyFilesTableMainView, StudyPathsMainView
from tests.studyinputs import KIND, PATH, StudyInputsMainView
from tests.tables import (
    CAPPED_HEIGHT,
    ORDERS,
    CappedSourceTableMainView,
    CappedTableMainView,
    CellWidgetsMainView,
    DataFilesTableMainView,
    EditableTableMainView,
    GatedMainView,
    GatedSource,
    MillionRowsMainView,
    MillionSource,
    Order,
    OrderMenusMainView,
    OrdersMainView,
    PartsTableView,
    RequiredOptionsMainView,
    Room,
    RoomsDataMainView,
    SortedRoomsMainView,
    StyledTablesMainView,
)

if TYPE_CHECKING:
    from collections.abc import Callable

    from rich.console import Console, RenderableType
    from textual.app import ComposeResult
    from textual.binding import BindingType
    from textual.pilot import Pilot
    from textual.screen import Screen

from tests.growth import growth
from tests.textualcore.support import (
    _app_of,
    _click_laid_out,
    _field_widget,
    _names,
    _set_search_delay,
    _wait_until,
    _widget,
)


@pytest.mark.asyncio
async def test_the_summary_table_shows_each_edit_as_plain_text() -> None:
    view = PipeMainView()
    view.render(RendererType.TEXTUAL)
    assert isinstance(view.renderer, TextualMainRenderer)
    app = view.renderer.app
    assert app is not None

    async with app.run_test(size=(100, 60)) as pilot:
        await pilot.pause()
        assert isinstance(view.pages.results.summary.renderer, TextualWidgetRenderer)
        box = view.pages.results.summary.renderer.widget
        assert isinstance(box, ComposeFilterTable)
        table = box.table

        def lines() -> list[str]:
            return [table.render_line(y).text.strip() for y in range(table.size.height)]

        radius = _field_widget(view.pages.inputs.pipe_form.main_pipe.radius.renderer)
        radius.focus()
        await pilot.press("end", *["backspace"] * 10, *"35", "tab")
        view.pages.navigate("results")
        # the field focused leaves as its page hides: its editing finished writes the summary
        # again, after the next refresh
        await _wait_until(pilot, lambda: app.focused is None)
        assert lines()[1].split() == ["Main", "Pipe", "35", "20", "200"]

        # shown as typed, not read as Rich markup (which would drop "[red]")
        view.pages.results.summary.rows = [["[red]", "1", "2", "3"]]
        await pilot.pause()
        assert lines()[1].split() == ["[red]", "1", "2", "3"]


@pytest.mark.asyncio
async def test_the_arrow_keys_select_a_table_s_row() -> None:
    view = HorizontalMainView()
    view.render(RendererType.TEXTUAL)
    assert isinstance(view.renderer, TextualMainRenderer)
    app = view.renderer.app
    assert app is not None
    assert isinstance(view.tables.narrow.renderer, TextualWidgetRenderer)
    box = view.tables.narrow.renderer.widget
    assert isinstance(box, ComposeFilterTable)
    table = box.table
    emitted: list[list[int]] = []
    view.tables.narrow.selection_changed.connect(emitted.append)

    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.pause()
        assert not table.show_cursor  # nothing selected yet

        table.focus()
        view.tables.narrow.selected_rows = [1]
        await pilot.pause()
        await pilot.press("down")
        await pilot.pause()
        assert view.tables.narrow.selected_rows == [2]
        assert emitted == [[2]]


@pytest.mark.asyncio
async def test_enter_selects_the_cursor_s_row_then_activates_it() -> None:
    view = EditableTableMainView()
    # sorted by place, the harbour shows first: the table emits its index in `rows`
    view.places.sortable_columns = [0]
    view.places.sort_column = 0
    view.render(RendererType.TEXTUAL)
    assert isinstance(view.renderer, TextualMainRenderer)
    app = view.renderer.app
    assert app is not None
    assert isinstance(view.places.renderer, TextualWidgetRenderer)
    box = view.places.renderer.widget
    assert isinstance(box, ComposeFilterTable)
    table = box.table
    emitted: list[tuple[str, object]] = []
    view.places.selection_changed.connect(lambda rows: emitted.append(("selected", rows)))
    view.places.row_activated.connect(lambda row: emitted.append(("activated", row)))

    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.pause()
        # nothing selected yet: Enter selects the cursor's row, then activates it
        table.focus()
        await pilot.press("enter")
        await pilot.pause()
        assert emitted == [("selected", [1]), ("activated", 1)]


@pytest.mark.asyncio
async def test_a_click_with_ctrl_only_selects_its_row_with_activates_on_click() -> None:
    view = EditableTableMainView()
    view.places.activates_on_click = True
    app = _app_of(view)
    activated: list[int] = []
    view.places.row_activated.connect(activated.append)

    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.pause()
        await pilot.click(ComposeTable, offset=(2, 1), control=True)
        await pilot.pause()
        assert view.places.selected_rows == [0]
        assert activated == []


@pytest.mark.asyncio
async def test_shift_and_space_select_the_rows_up_to_the_cursor_of_a_small_table() -> None:
    view = EditableTableMainView()
    places = view.places
    places.rows = [["Lake", "Calm"], ["Harbour", "Busy"], ["Bay", "Windy"]]
    places.selection_mode = SelectionMode.MULTIPLE
    view.render(RendererType.TEXTUAL)
    assert isinstance(view.renderer, TextualMainRenderer)
    app = view.renderer.app
    assert app is not None

    async with app.run_test(size=(80, 30)) as pilot:
        app.query_one(ComposeTable).focus()
        await pilot.press("shift+space")  # no cursor yet: nothing to select
        assert places.selected_rows == []
        await pilot.press("enter")  # shows the cursor
        await pilot.press("enter", "down", "down", "shift+space")
        assert places.selected_rows == [0, 1, 2]
        await pilot.press("enter", "up", "shift+space")  # the bay deselected, then up from it
        assert places.selected_rows == [0]


@pytest.mark.asyncio
async def test_a_range_measures_no_column_for_each_of_its_rows(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    view = EditableTableMainView()
    places = view.places
    places.rows = [[f"Place {row}", "Calm"] for row in range(200)]
    places.selection_mode = SelectionMode.MULTIPLE
    view.render(RendererType.TEXTUAL)
    assert isinstance(view.renderer, TextualMainRenderer)
    app = view.renderer.app
    assert app is not None
    measured: list[object] = []

    def count(console: Console, cell: RenderableType, default: int) -> int:
        measured.append(cell)
        return measure(console, cell, default)

    monkeypatch.setattr("textual.widgets._data_table.measure", count)
    async with app.run_test(size=(80, 30)) as pilot:
        await pilot.click(ComposeTable, offset=(6, 2))
        await pilot.pause()
        # `count` counts, not each new row's cells: their widths were compared without Rich
        assert 0 < len(measured) < len(places.rows)
        measured.clear()
        await pilot.click(ComposeTable, offset=(6, 5), shift=True)
        await pilot.pause()
        assert places.selected_rows == [1, 2, 3, 4]
        # no row was selected as the column was made: it still has room for the check
        assert "✓" in app.query_one(ComposeTable).render_line(3).text
        # Textual measures the cells changed as it goes idle: not all of a column for each,
        # 40,000 cells, which freezes an app of 1,000 rows for seconds
        assert len(measured) <= 2 * 2 * len(places.rows)


@pytest.mark.asyncio
async def test_enter_opens_nothing_once_its_selection_gave_new_rows_selecting_several() -> None:
    view = EditableTableMainView()
    places = view.places
    places.rows = [["Lake", "Calm"], ["Harbour", "Busy"], ["Bay", "Windy"]]
    places.selection_mode = SelectionMode.MULTIPLE
    view.render(RendererType.TEXTUAL)
    assert isinstance(view.renderer, TextualMainRenderer)
    app = view.renderer.app
    assert app is not None
    opened: list[str] = []
    places.row_activated.connect(lambda row: opened.append(places.rows[row][0]))

    def reverse() -> None:
        places.rows = list(reversed(places.rows))

    places.selection_changed.connect(reverse)

    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.pause()
        app.query_one(ComposeTable).focus()
        await pilot.press("enter")  # the cursor shows on the lake, selecting nothing yet
        await pilot.pause()
        assert opened == ["Lake"]
        # selects the lake, which moves it to the end: nothing says which row it meant
        await pilot.press("enter")
        await pilot.pause()
        assert [places.rows[row][0] for row in places.selected_rows] == ["Lake"]
        assert opened == ["Lake"]


@pytest.mark.asyncio
async def test_enter_adds_or_removes_the_cursor_s_row_in_a_table_selecting_several() -> None:
    view = HorizontalMainView()
    table_view = view.tables.narrow
    table_view.selection_mode = SelectionMode.MULTIPLE
    view.render(RendererType.TEXTUAL)
    assert isinstance(view.renderer, TextualMainRenderer)
    app = view.renderer.app
    assert app is not None
    assert isinstance(table_view.renderer, TextualWidgetRenderer)
    box = table_view.renderer.widget
    assert isinstance(box, ComposeFilterTable)
    table = box.table
    emitted: list[list[int]] = []
    table_view.selection_changed.connect(emitted.append)

    def checked() -> list[str]:
        return [str(table.get_cell_at(Coordinate(row, 0))) for row in range(table.row_count)]

    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.pause()
        # the header, then the rows: South is the second
        await pilot.click(table, offset=(2, 2))
        await pilot.pause()
        # the cursor only moves: Enter adds its row
        await pilot.press("down", "enter")
        await pilot.pause()
        assert table_view.selected_rows == [1, 2]
        assert checked() == ["", "✓", "✓"]
        await pilot.press("enter")
        await pilot.pause()
        assert table_view.selected_rows == [1]
        assert emitted == [[1], [1, 2], [1]]


@pytest.mark.asyncio
async def test_a_double_click_s_second_click_on_another_row_selects_the_row_that_it_opens() -> None:
    view = EditableTableMainView()
    places = view.places
    places.selection_mode = SelectionMode.MULTIPLE
    app = _app_of(view)
    opened: list[int] = []
    places.row_activated.connect(opened.append)

    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.pause()
        table = app.query_one(ComposeTable)
        await pilot.click(table, offset=(2, 2))  # the harbour's row
        # the lake's row comes under the pointer, as when the table moves down: the second click
        # of the double click is on it
        x, y = 2, 1
        screen_x, screen_y = table.region.x + x, table.region.y + y
        style = app.screen.get_style_at(screen_x, screen_y)
        table.post_message(
            Click(
                table,
                x=x,
                y=y,
                delta_x=0,
                delta_y=0,
                button=1,
                shift=False,
                meta=False,
                ctrl=False,
                screen_x=screen_x,
                screen_y=screen_y,
                style=style,
                chain=2,
            )
        )
        await pilot.pause()

        assert opened == [0]
        assert places.selected_rows == [0, 1]


@pytest.mark.asyncio
async def test_selecting_every_row_of_a_table_takes_a_time_that_grows_with_its_rows() -> None:
    view = StyledTablesMainView()
    for table_view in (view.numbers, view.runs):
        table_view.selection_mode = SelectionMode.MULTIPLE
    view.render(RendererType.TEXTUAL)
    assert isinstance(view.renderer, TextualMainRenderer)
    app = view.renderer.app
    assert app is not None

    async with app.run_test(size=(120, 40)) as pilot:
        # a table each: each size its own rows
        sizes = {4000: view.numbers, 16_000: view.runs}
        for size, table_view in sizes.items():
            table_view.row_headers = []
            table_view.headers = ["Run", "State"]
            table_view.rows = [[f"Run {row}", "Done"] for row in range(size)]
            # as tall as its rows: a table asked to draw again for each of its rows notes each
            # of its lines each time
            table_view.max_height = 2 * size * PIXELS_PER_ROW
        # its height is known once Textual is idle
        await pilot.pause()

        def select_all(size: int) -> Callable[[], object]:
            table_view = sizes[size]
            every = list(range(size))
            assert isinstance(table_view.renderer, TextualWidgetRenderer)
            box = table_view.renderer.widget
            assert isinstance(box, ComposeFilterTable)
            assert box.table.size.height > size
            # selected before the first run too: else its `[]` changes nothing, and it does
            # half the work of the others, which `growth` can compare with a whole one
            table_view.selected_rows = every

            def select() -> None:
                table_view.selected_rows = []
                table_view.selected_rows = every
                assert str(box.table.get_cell_at(Coordinate(size - 1, 0))) == "✓"

            return select

        # each row's check looking itself up in the selected rows, or drawing the table again,
        # grows with their square: about 13 here. Work that grows with the rows gave up to
        # 6.2 on a busy CI machine.
        assert growth(select_all, 4000) < 9


@pytest.mark.asyncio
async def test_f2_edits_a_row_from_its_first_editable_cell_and_escape_leaves_it_as_it_was() -> None:
    view = EditableTableMainView()
    app = _app_of(view)

    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.pause()
        await pilot.click(ComposeTable, offset=(2, 1))  # the lake's row
        await pilot.press("f2")
        await pilot.pause()
        assert isinstance(app.screen, ComposeRowEditor)
        assert app.focused is app.screen.inputs[1]  # the only editable cell, the note
        await pilot.press("ctrl+a", *"Windy", "escape")
        await pilot.pause()
        assert not isinstance(app.screen, ComposeRowEditor)
        assert view.places.rows == [["Lake", "Calm"], ["Harbour"]]


@pytest.mark.asyncio
async def test_a_table_s_cells_and_headers_look_as_the_view_says() -> None:
    view = StyledTablesMainView()
    view.render(RendererType.TEXTUAL)
    assert isinstance(view.renderer, TextualMainRenderer)
    app = view.renderer.app
    assert app is not None

    table, numbers = _table_of(view.points), _table_of(view.numbers)

    def x(column: int) -> int:
        return sum(each.get_render_width(table) for each in list(table.columns.values())[:column])

    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.pause()
        # the group's text over its first column's header
        labels = [str(column.label) for column in table.columns.values()]
        assert labels[1:4] == ["\nPoint", "Coordinates\nStandard space", "\nPhysical space"]
        assert table.header_height == 2
        # the group's cell shows its text once, in its first row
        rows = [table.get_row_at(row) for row in range(3)]
        assert [str(cells[0]) for cells in rows] == ["A", "", "B"]
        # NaN on red, its text white; a warning marked before its text; a disabled cell dim
        assert [str(span.style) for span in rows[1][2].spans] == ["#ffffff on #dc2626"]
        assert str(rows[2][3]) == "! 40.0"
        assert any("dim" in str(span.style) for span in rows[1][1].spans)
        # a running mark stands still, even as the app animates: no timer draws the table again
        runs = _table_of(view.runs)
        assert app.animation_level == "full"
        assert [str(runs.get_row_at(row)[1])[0] for row in range(2)] == ["◌", "◷"]
        assert runs.auto_refresh is None
        # each run's state in a badge of its role's color; a check box with none
        assert [str(span.style) for span in runs.get_row_at(0)[1].spans][-1] == (
            "black on dodger_blue1"
        )
        assert str(runs.get_row_at(0)[1]).endswith(" Since 10:02 ")
        assert not any("green3" in str(span.style) for span in rows[0][4].spans)
        # a mark and a badge keep their colors on a background
        warning = rows[2][3].get_style_at_offset(app.console, 0)
        assert (warning.color, warning.bgcolor) == (Color.parse("orange1"), Color.parse("#fde68a"))
        # a click on a box toggles it, unless disabled
        await pilot.click(table, offset=(x(4) + 1, 2))
        await pilot.click(table, offset=(x(4) + 1, 3))
        await pilot.pause()
        assert [row[4] for row in view.points.rows] == ["False", "False", "True"]
        # the key/value table's keys head its rows
        assert [str(row.label) for row in numbers.rows.values()] == ["Number of calls", "Time (s)"]

        # new looks show at once, in place of the old ones
        view.points.cell_styles = {(0, 2): CellStyle(background="#dc2626")}
        view.numbers.row_headers = ["Calls", "Time (s)"]
        await pilot.pause()
        assert [str(span.style) for span in table.get_row_at(0)[2].spans] == ["#ffffff on #dc2626"]
        assert table.get_row_at(1)[2].spans == []
        assert [str(row.label) for row in numbers.rows.values()] == ["Calls", "Time (s)"]


@pytest.mark.asyncio
async def test_a_double_click_opens_no_row_once_its_first_click_disabled_the_link() -> None:
    view = CellWidgetsMainView()
    variables = view.variables
    variables.selected_rows = [0]
    view.render(RendererType.TEXTUAL)
    assert isinstance(view.renderer, TextualMainRenderer)
    app = view.renderer.app
    assert app is not None
    assert isinstance(variables.renderer, TextualWidgetRenderer)
    box = variables.renderer.widget
    assert isinstance(box, ComposeFilterTable)
    activated: list[int] = []
    clicked: list[int] = []
    variables.row_activated.connect(activated.append)

    def disable(row: int, column: int) -> None:
        clicked.append(row)
        variables.cell_styles = {(row, column): CellStyle(is_enabled=False)}
        variables.rows = [variables.rows[0], ["false", "Stress", "Output", "Started", "doc"]]

    variables.cell_clicked.connect(disable)
    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.pause()
        link = box.table.render_line(0).text.index("Help")
        await pilot.double_click(box.table, offset=(link, 2))
        await pilot.pause()

    assert (clicked, activated, variables.selected_rows) == ([1], [], [0])


@pytest.mark.asyncio
async def test_space_toggles_a_cell_s_box_and_a_double_click_clicks_a_link_once() -> None:
    view = CellWidgetsMainView()
    view.render(RendererType.TEXTUAL)
    assert isinstance(view.renderer, TextualMainRenderer)
    app = view.renderer.app
    assert app is not None
    assert isinstance(view.variables.renderer, TextualWidgetRenderer)
    box = view.variables.renderer.widget
    assert isinstance(box, ComposeFilterTable)
    table = box.table
    events: list[tuple[int, ...] | tuple[int, int, str]] = []
    view.variables.cell_edited.connect(lambda row, column, text: events.append((row, column, text)))
    view.variables.cell_clicked.connect(lambda row, column: events.append((row, column)))
    view.variables.row_activated.connect(lambda row: events.append((row,)))

    def x(column: int) -> int:
        """Get the offset of a column's first character."""
        return sum(each.get_render_width(table) for each in list(table.columns.values())[:column])

    def cells(row: int) -> list[str]:
        return [str(cell) for cell in table.get_row_at(row)]

    def header() -> str:
        return str(next(iter(table.columns.values())).label)

    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.pause()
        assert cells(0) == ["\u2611", "Length", "Input \u25be", "Normal [\u2026]", "doc"]
        assert header() == "\u25a3 Keep"  # some rows checked

        await pilot.click(table, offset=(x(1) + 1, 2))
        # Space toggles the cursor row's box
        await pilot.press("space")
        await pilot.pause()
        assert view.variables.rows[1][0] == "True"
        assert (cells(1)[0], header()) == ("\u2611", "\u2611 Keep")

        # a double click clicks a link once, opening no row
        await pilot.double_click(table, offset=(x(4) + 1, 1))
        await pilot.pause()
        assert events == [(1, 0, "True"), (0, 4)]


@pytest.mark.asyncio
async def test_a_table_s_file_path_picker_opens_in_its_first_server_root(tmp_path: Path) -> None:
    (tmp_path / "studies").mkdir()
    view = StudyFilesTableMainView()
    view.inputs.cell_widgets = {1: CellWidget.file_path(server_roots=(tmp_path / "studies",))}
    app = _app_of(view)
    box = _widget(view.inputs)
    assert isinstance(box, ComposeFilterTable)
    table = box.table

    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.pause()
        x = next(iter(table.columns.values())).get_render_width(table) + 1
        await pilot.click(table, offset=(x, 1))
        await pilot.pause()
        location = app.screen.query_one(DirectoryNavigation).location
        app.screen.dismiss(tmp_path / "elsewhere.export")  # as the picker's Open does
        await pilot.pause()

    assert Path(location) == tmp_path / "studies"
    # the app's own machine: a file outside the roots is the cell's path too
    assert view.inputs.rows[0] == ["Mesh", str(tmp_path / "elsewhere.export")]


@pytest.mark.asyncio
async def test_a_table_s_file_path_picked_outside_its_server_roots_is_refused_if_restricted(
    tmp_path: Path,
) -> None:
    root, share = tmp_path / "studies", tmp_path / "share"
    root.mkdir()
    view = StudyFilesTableMainView()
    view.inputs.cell_widgets = {
        1: CellWidget.file_path(
            server_roots=(root,),
            restrict_to_roots=True,
            normalize_text=lambda text: text.replace(str(share), str(root)),
        )
    }
    _add_reference_to_signals(view, None)  # as the app does: the refusal's notification
    app = _app_of(view)
    box = _widget(view.inputs)
    assert isinstance(box, ComposeFilterTable)
    table = box.table

    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.pause()
        x = next(iter(table.columns.values())).get_render_width(table) + 1

        async def pick(path: Path) -> None:
            await pilot.click(table, offset=(x, 1))
            await pilot.pause()
            app.screen.dismiss(path)  # as the picker's Open does
            await pilot.pause()

        await pick(tmp_path / "elsewhere.export")
        # the cell shows its text again, not the path picked
        assert (view.inputs.rows[0], table.get_row_at(0)[1].plain) == (["Mesh", ""], " [\u2026]")
        assert view.notification.message == (
            f"Can't take {tmp_path / 'elsewhere.export'}: it isn't in the folders this column"
            " lists."
        )
        await pick(share / "beam.export")
        # the cell shows the text `normalize_text` gives, not the path picked
        taken = str(root / "beam.export")
        assert view.inputs.rows[0] == ["Mesh", taken]
        assert table.get_row_at(0)[1].plain == f"{taken} [\u2026]"


@pytest.mark.asyncio
async def test_a_table_s_path_by_kind_opens_the_picker_of_each_row_s_kind_from_the_study(
    tmp_path: Path,
) -> None:
    study = tmp_path / "study"
    (study / "inputs" / "materials").mkdir(parents=True)
    (study / "summary.txt").write_text("")
    view = StudyInputsMainView()
    view.show_study(study)
    # a kind without a path widget: its path is typed only
    view.files.cell_widgets = {
        **view.files.cell_widgets,
        KIND: CellWidget.combobox([*view.files.cell_widgets[KIND].options, "Notes"]),
    }
    view.render(RendererType.TEXTUAL)
    assert isinstance(view.renderer, TextualMainRenderer)
    app = view.renderer.app
    assert app is not None
    assert isinstance(view.files.renderer, TextualWidgetRenderer)
    box = view.files.renderer.widget
    assert isinstance(box, ComposeFilterTable)
    table = box.table
    opened: list[tuple[str, Path]] = []

    async with app.run_test(size=(140, 40)) as pilot:
        await pilot.pause()
        widths = [column.get_render_width(table) for column in table.columns.values()]

        async def browse(row: int, picked: Path | None) -> Screen[Any]:
            await pilot.click(table, offset=(sum(widths[:PATH]) + 1, row + 1))
            await pilot.pause()
            location = app.screen.query_one(DirectoryNavigation).location
            opened.append((type(app.screen).__name__, Path(location)))
            app.screen.dismiss(picked)  # as the picker's Open, Select or Save does
            await pilot.pause()
            return app.screen

        await browse(0, study / "inputs" / "beam.med")
        await browse(1, None)
        question = await browse(2, study / "summary")  # exists, its extension added
        assert isinstance(question, ReplaceFileScreen)
        await pilot.press("escape")  # kept
        await pilot.pause()
        assert view.files.rows[2][PATH] == "report.txt"
        question = await browse(2, study / "summary")
        assert isinstance(question, ReplaceFileScreen)
        await _click_laid_out(pilot, question.replace_button)
        await pilot.pause()
        # the last row's kind picked: its path's picker follows
        await pilot.click(table, offset=(widths[0] + 1, 4))
        await pilot.pause()
        assert isinstance(app.screen, ComposeOptionPicker)
        await pilot.press("up", "enter")
        await pilot.pause()
        await browse(3, study / "totals")  # a new file: at once
        # a kind without a widget: the path cell, drawn again, has no button
        await pilot.click(table, offset=(widths[0] + 1, 4))
        await pilot.pause()
        await pilot.press("down", "down", "enter")
        await pilot.pause()
        assert (view.files.rows[3][KIND], str(table.get_cell_at(Coordinate(3, PATH)))) == (
            "Notes",
            "totals.txt",
        )

    assert opened == [
        ("FileOpen", study / "inputs"),
        ("SelectDirectory", study / "inputs" / "materials"),
        ("FileSave", study),
        ("FileSave", study),
        ("FileSave", study),
    ]
    paths = [cells[PATH] for cells in view.files.rows]
    assert paths == [
        str(Path("inputs", "beam.med")),
        "inputs/materials",
        "summary.txt",
        "totals.txt",
    ]


@pytest.mark.asyncio
async def test_space_toggles_the_box_that_cell_widget_gives_the_cursor_row_only() -> None:
    view = RequiredOptionsMainView()
    app = _app_of(view)
    assert isinstance(view.options.renderer, TextualWidgetRenderer)
    box = view.options.renderer.widget
    assert isinstance(box, ComposeFilterTable)
    table = box.table

    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.pause()
        width = next(iter(table.columns.values())).get_render_width(table)
        await pilot.click(table, offset=(width + 1, 2))  # the report's name: the cursor's row
        await pilot.pause()
        await pilot.press("space")
        await pilot.pause()
        # the mesh's row has no box: Space leaves it
        await pilot.press("up", "space")
        await pilot.pause()
        assert view.options.rows == [["True", "Mesh"], ["True", "Report"]]
        # no row left, the cursor still shown, as it stays when selecting several
        view.options.selection_mode = SelectionMode.MULTIPLE
        view.options.rows = []
        await pilot.pause()
        assert table.show_cursor
        await pilot.press("space")
        await pilot.pause()


@pytest.mark.asyncio
async def test_a_table_s_cell_widget_of_each_row_opens_its_own_picker(tmp_path: Path) -> None:
    view = StudyPathsMainView()
    view.inputs.show_paths(view.inputs.rows, folders=[1], roots=[tmp_path])
    view.render(RendererType.TEXTUAL)
    assert isinstance(view.renderer, TextualMainRenderer)
    app = view.renderer.app
    assert app is not None
    assert isinstance(view.inputs.renderer, TextualWidgetRenderer)
    box = view.inputs.renderer.widget
    assert isinstance(box, ComposeFilterTable)
    table = box.table
    picks = [("FileOpen", tmp_path / "beam.med"), ("SelectDirectory", tmp_path / "mat")]

    async with app.run_test(size=(140, 40)) as pilot:
        await pilot.pause()
        width = next(iter(table.columns.values())).get_render_width(table)
        for row, (picker, picked) in enumerate(picks):
            await pilot.click(table, offset=(width + 1, row + 1))
            await pilot.pause()
            # the rows are named alike: only the table's `cell_widget` tells them apart
            assert type(app.screen).__name__ == picker
            app.screen.dismiss(picked)  # as the picker's Open or Select does
            await pilot.pause()

    assert view.inputs.rows == [
        ["Mesh", str(tmp_path / "beam.med")],
        ["Mesh", str(tmp_path / "mat")],
    ]


@pytest.mark.asyncio
async def test_a_table_s_file_path_is_picked_in_the_file_picker_or_typed(tmp_path: Path) -> None:
    (tmp_path / "flows.csv").write_text("1,2", encoding="utf-8")
    view = DataFilesTableMainView()
    view.render(RendererType.TEXTUAL)
    assert isinstance(view.renderer, TextualMainRenderer)
    app = view.renderer.app
    assert app is not None
    assert isinstance(view.inputs.renderer, TextualWidgetRenderer)
    box = view.inputs.renderer.widget
    assert isinstance(box, ComposeFilterTable)
    table = box.table
    edits: list[tuple[int, int, str]] = []
    view.inputs.cell_edited.connect(lambda row, column, text: edits.append((row, column, text)))

    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.pause()
        # the offset of the path's column
        x = next(iter(table.columns.values())).get_render_width(table) + 1
        assert [str(cell) for cell in table.get_row_at(0)] == ["Flows", " [\u2026]"]
        # a click opens the picker, the cell taking the file picked; Escape picks none
        await pilot.click(table, offset=(x, 1))
        await pilot.pause()
        assert [type(s).__name__ for s in app.screen_stack] == ["Screen", "FileOpen"]
        await pilot.press("escape")
        await pilot.pause()
        assert (len(app.screen_stack), edits) == (1, [])
        await pilot.click(table, offset=(x, 1))
        await pilot.pause()
        file_input = app.screen.query_one(Input)
        file_input.focus()
        file_input.value = str(tmp_path / "flows.csv")
        await pilot.pause()
        await pilot.press("enter")
        for _ in range(4):
            await pilot.pause()
        assert len(app.screen_stack) == 1
        assert view.inputs.rows[0] == ["Flows", str(tmp_path / "flows.csv")]
        # or F2's editor types it
        await pilot.click(table, offset=(1, 2))
        await pilot.press("f2")
        await pilot.pause()
        assert isinstance(app.screen, ComposeRowEditor)
        await pilot.press(*"/data/levels.csv", "enter")
        await pilot.pause()
        assert edits == [(0, 1, str(tmp_path / "flows.csv")), (1, 1, "/data/levels.csv")]
        # not editable, a click opens nothing
        view.inputs.editable_columns = []
        await pilot.click(table, offset=(x, 1))
        await pilot.pause()
        assert len(app.screen_stack) == 1


def _sorted_rooms(
    view: Optional[SortedRoomsMainView] = None,
) -> tuple[SortedRoomsMainView, App[Any], ComposeFilterTable]:
    """Render the rooms (`view`, or new ones): set them up before, the app not yet running."""
    view = SortedRoomsMainView() if view is None else view
    view.render(RendererType.TEXTUAL)
    assert isinstance(view.renderer, TextualMainRenderer)
    app = view.renderer.app
    assert app is not None
    assert isinstance(view.rooms.renderer, TextualWidgetRenderer)
    box = view.rooms.renderer.widget
    assert isinstance(box, ComposeFilterTable)
    return view, app, box


def _table_of(table_view: TableView) -> ComposeTable:
    assert isinstance(table_view.renderer, TextualWidgetRenderer)
    box = table_view.renderer.widget
    assert isinstance(box, ComposeFilterTable)
    return box.table


def _shown_column(table: ComposeTable, column: int) -> list[str]:
    return [str(table.get_row_at(row)[column]) for row in range(table.row_count)]


@pytest.mark.asyncio
async def test_a_header_s_click_builds_the_table_once_with_its_order(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    view, app, box = _sorted_rooms()
    table = box.table
    cleared: list[DataTable[Any]] = []
    clear = DataTable.clear

    def count(self: DataTable[Any], *, columns: bool) -> DataTable[Any]:
        cleared.append(self)
        return clear(self, columns=columns)

    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.pause()
        monkeypatch.setattr(DataTable, "clear", count)

        async def click(column: int) -> list[str]:
            columns = list(table.columns.values())
            x = sum(each.get_render_width(table) for each in columns[:column]) + 1
            cleared.clear()
            await pilot.click(table, offset=(x, 0))
            await pilot.pause()
            assert cleared == [table]
            return [str(each.label) for each in table.columns.values()][:3]

        assert await click(2) == ["Room", "Temperature", "Occupants ▲"]
        assert await click(2) == ["Room", "Temperature", "Occupants ▼"]
        # another column, from a descending one: ascending
        assert await click(0) == ["Room ▲", "Temperature", "Occupants"]
        assert await click(0) == ["Room ▼", "Temperature", "Occupants"]
        assert await click(0) == ["Room", "Temperature", "Occupants"]
        assert view.rooms.sort_column is None


@pytest.mark.asyncio
async def test_a_table_builds_its_rows_once_as_it_first_shows(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    view = StyledTablesMainView()
    view.points.selection_mode = SelectionMode.MULTIPLE
    view.points.selected_rows = [2]
    app = _app_of(view)
    points, numbers = _table_of(view.points), _table_of(view.numbers)
    added: list[DataTable[Any]] = []
    add_row = DataTable.add_row

    def count(self: DataTable[Any], *cells: object, **options: Any) -> object:
        added.append(self)
        return add_row(self, *cells, **options)

    monkeypatch.setattr(DataTable, "add_row", count)
    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.pause()
        assert added.count(points) == len(view.points.rows)
        assert added.count(numbers) == len(view.numbers.rows)
        # with all that the fields say of them
        assert _shown_column(points, 0) == ["", "", "✓"]
        assert points.show_cursor  # a key such as Space acts at once
        assert "Coordinates" in points.render_line(0).text
        assert _shown_column(points, 5) == ["☑", "☐", "☑"]
        assert [str(row.label) for row in numbers.rows.values()] == ["Number of calls", "Time (s)"]


@pytest.mark.asyncio
async def test_a_table_s_columns_are_as_wide_as_their_widest_cell_in_any_row() -> None:
    view = StyledTablesMainView()
    table_view = view.runs
    table_view.cell_styles = {}
    table_view.headers = ["Run", "State", "Note"]
    # the widest of each column in a row of its own: two columns per ideogram, a line of a
    # cell of two, and a mark that widens a cell
    table_view.rows = [
        ["1", "Done", ""],
        ["実行実行", "Done", "ok"],
        ["12345", "Waiting", "ok"],
        ["2", "Done", "short\na longer line"],
        ["3", "Started", "ok"],
        ["4", "Done", "ok"],
    ]
    table_view.row_headers = ["a", "b", "c", "d", "e", "the last"]
    table_view.cell_styles = {(4, 1): CellStyle(mark=NodeMark.WARNING)}
    app = _app_of(view)

    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.pause()
        table = _table_of(table_view)
        assert [column.content_width for column in table.columns.values()] == [8, 9, 13]
        # the header's text ends where the first column starts
        assert "the last  4 " in table.render_line(6).text
        # narrower rows take the widths back
        table_view.row_headers = []
        table_view.rows = [["1", "Done", ""]]
        await pilot.pause()
        assert [column.content_width for column in table.columns.values()] == [3, 5, 4]
        # the same beside the checks' column
        table_view.selection_mode = SelectionMode.MULTIPLE
        await pilot.pause()
        assert [column.content_width for column in table.columns.values()][1:] == [3, 5, 4]


@pytest.mark.asyncio
async def test_a_row_s_edit_answered_with_new_rows_leaves_room_for_the_other_rows_cells() -> None:
    view = EditableTableMainView()
    places = view.places
    places.editable_columns = [0, 1]
    places.rows = [["pump", "a very long note to shorten"], ["valve", "a middle note"]]
    app = _app_of(view)

    def answer(row: int, column: int, text: str) -> None:
        if column == 0:  # new rows, then the edit of the next cell before Textual is idle
            places.rows = [*replace_cell(places.rows, row, column, text), ["tank", "ok"]]

    places.cell_edited.connect(answer)

    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.pause()
        table = _table_of(places)
        await pilot.click(table, offset=(2, 1))
        await pilot.press("f2")
        await pilot.pause()
        await pilot.press("ctrl+u", *"motor", "tab", "ctrl+u", *"short", "enter")
        await pilot.pause()

        assert places.rows == [["motor", "short"], ["valve", "a middle note"], ["tank", "ok"]]
        assert "a middle note" in table.render_line(2).text


@pytest.mark.asyncio
async def test_a_sort_answering_a_search_shows_its_arrow(monkeypatch: pytest.MonkeyPatch) -> None:
    view, app, box = _sorted_rooms()
    view.rooms.selected_rows = [0]  # the hall, which the search hides
    view.rooms.selection_changed.connect(lambda: view.rooms.sort_by(0))
    _set_search_delay(monkeypatch, 10)

    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.pause()
        await pilot.click(box.bar.search)
        await pilot.press("o")
        await _wait_until(pilot, lambda: _shown_column(box.table, 0) == ["Bedroom"])

        assert str(box.table.ordered_columns[0].label) == "Room ▲"


@pytest.mark.asyncio
async def test_a_table_that_filters_by_no_column_shows_no_bar() -> None:
    view, app, box = _sorted_rooms()

    async with app.run_test(size=(160, 40)) as pilot:
        await pilot.pause()
        notes = _widget(view.notes)
        assert isinstance(notes, ComposeFilterTable)
        assert not notes.bar.display
        assert box.bar.display


async def _add_filter(pilot: Pilot[Any], bar: ComposeFilterBar, option: int, text: str) -> None:
    """Add a filter through the bar's editor, on the column at `option` in its picker."""
    if not bar.is_editing():
        await pilot.click(bar.add_filter)
        await pilot.pause()
    # the column picker's options: a blank one, then the columns
    await pilot.click(bar.column)
    await pilot.pause()
    await pilot.press("home", *["down"] * (option + 1), "enter")
    await pilot.click(bar.value)
    await pilot.press("end", *["backspace"] * len(bar.value.value), *text, "enter")
    await pilot.pause()


@pytest.mark.asyncio
async def test_the_filter_bar_waits_for_the_typing_and_focuses_a_new_filter_s_chip(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    view, app, box = _sorted_rooms()
    bar, table = box.bar, box.table

    async with app.run_test(size=(160, 40)) as pilot:
        await pilot.pause()
        await pilot.click(bar.search)
        _set_search_delay(monkeypatch, 60_000)  # the keys come within it, on a slow machine too
        await pilot.press(*"ROO")
        await pilot.pause()
        assert view.rooms.search == ""  # once the user stops typing: one search, not four
        _set_search_delay(monkeypatch, 10)
        await pilot.press("M")
        await _wait_until(pilot, lambda: _shown_column(table, 0) == ["Bedroom"])
        view.rooms.search = ""
        await pilot.pause()

        # a value that doesn't parse: the field is marked, its placeholder an example
        await _add_filter(pilot, bar, 1, "warm")  # the temperature
        assert bar.value.has_class("-invalid")
        assert bar.value.placeholder == ">=20, 18..24"
        await _add_filter(pilot, bar, 1, ">=20")
        assert not bar.is_editing()
        (chip,) = bar.chips.query(ComposeFilterChip)
        assert str(chip.open_button.label) == "Temperature: >=20 \u270e"
        assert str(chip.open_button.tooltip) == "Edit the filter on Temperature"
        # its chip has the focus, after the next refresh: Enter opens it again
        await _wait_until(pilot, lambda: app.focused is chip.open_button)
        await pilot.press("enter")
        await pilot.pause()
        assert bar.value.value == ">=20"
        # Escape closes the editor, adding nothing
        await pilot.press(*"=", "escape")
        await pilot.pause()
        assert not bar.is_editing()
        assert view.rooms.filters == {1: ">=20"}


@pytest.mark.asyncio
async def test_the_filter_editor_offers_a_regular_expression_for_text_only() -> None:
    _view, app, box = _sorted_rooms()
    bar = box.bar

    async with app.run_test(size=(160, 40)) as pilot:
        await pilot.pause()
        await pilot.click(bar.add_filter)
        await pilot.pause()
        # only for text, the first column: a number column takes comparisons
        assert bar.pattern.display
        await pilot.click(bar.pattern)
        await pilot.pause()
        assert bar.value.placeholder == "a regular expression, as Room [1-3]"
        await pilot.press("escape")
        await _add_filter(pilot, bar, 1, ">=20")  # the temperature
        await pilot.press("enter")  # its chip, opened again
        await pilot.pause()
        assert bar.is_editing()
        assert not bar.pattern.display


@pytest.mark.asyncio
async def test_a_large_table_s_headers_stay_on_top_and_its_cursor_on_a_row_left() -> None:
    view = MillionRowsMainView()
    view.render(RendererType.TEXTUAL)
    assert isinstance(view.renderer, TextualMainRenderer)
    app = view.renderer.app
    assert app is not None
    source = view.table.source
    assert isinstance(source, MillionSource)

    async with app.run_test(size=(80, 30)) as pilot:
        table = app.query_one(ComposeSourceTable)
        assert table.virtual_size.height == 1_000_001  # the headers' line, then the rows'
        assert table.render_line(0).text.split() == ["Value", "Half"]
        table.scroll_to(y=500_000, animate=False)
        await pilot.pause()
        assert table.render_line(0).text.split() == ["Value", "Half"]  # still on top

        table.focus()
        await pilot.press("home", "down", "down")
        for size, cursor in ((3, 2), (2, 1)):  # at its position, or on the last row
            source.size = size
            source.changed.emit()
            await pilot.pause()
            assert table.virtual_size.height == size + 1
            assert table.cursor == cursor


@pytest.mark.asyncio
async def test_a_click_on_a_large_table_s_row_numbers_or_rows_sorts_nothing() -> None:
    view = MillionRowsMainView()
    view.render(RendererType.TEXTUAL)
    assert isinstance(view.renderer, TextualMainRenderer)
    app = view.renderer.app
    assert app is not None

    async with app.run_test(size=(80, 30)) as pilot:
        await pilot.click(ComposeSourceTable, offset=(3, 0))  # over the positions: nothing
        await pilot.click(ComposeSourceTable, offset=(15, 2))  # on a row: nothing
        assert view.table.sort_column is None

        view.table.shows_row_numbers = False  # the first column takes their place
        await pilot.click(ComposeSourceTable, offset=(3, 0))
        assert view.table.sort_column == "value"


@pytest.mark.asyncio
async def test_the_keys_select_a_large_table_s_rows_activate_one_and_reach_its_ends() -> None:
    view = MillionRowsMainView()
    view.table.selection_mode = SelectionMode.MULTIPLE
    view.render(RendererType.TEXTUAL)
    assert isinstance(view.renderer, TextualMainRenderer)
    app = view.renderer.app
    assert app is not None
    activated: list[Any] = []
    view.table.row_activated.connect(activated.append)

    async with app.run_test(size=(80, 30)) as pilot:
        table = app.query_one(ComposeSourceTable)
        table.focus()
        await pilot.press("down", "down", "space", "down", "down", "shift+space", "enter")
        assert view.table.selected_ids == [2, 3, 4]
        assert activated == [4]

        await pilot.press("end")
        assert table.cursor == 999_999
        last = table.scrollable_content_region.height - 1
        assert table.render_line(last).text.split()[0] == "1,000,000"
        await pilot.press("home")  # back up: scrolled to the first row
        assert table.render_line(1).text.split()[0] == "1"


@pytest.mark.asyncio
async def test_a_large_source_s_rows_show_loading_while_a_job_orders_them() -> None:
    view = GatedMainView()
    view.render(RendererType.TEXTUAL)
    _add_reference_to_signals(view, None)  # as the app does: the table finds the jobs
    assert isinstance(view.renderer, TextualMainRenderer)
    app = view.renderer.app
    assert app is not None
    source = view.table.source
    assert isinstance(source, GatedSource)

    async with app.run_test(size=(80, 30)) as pilot:
        table = app.query_one(ComposeSourceTable)
        source.gate.clear()
        view.table.sort_by("value")
        view.table.sort_by("value")  # descending, while the job orders
        await pilot.pause()
        assert table.loading

        source.gate.set()
        for _ in range(100):
            await pilot.pause(0.05)
            if not view.table.is_ordering:
                break
        assert not table.loading
        assert view.table.rows(0, 1) == [(source.size - 1, [str(source.size - 1)])]


@pytest.mark.asyncio
async def test_a_large_table_s_cell_shows_on_its_row_s_line_its_breaks_as_spaces() -> None:
    view = RoomsDataMainView()
    view.rooms.source = ListSource(
        Room, {"name": T("Room"), "temperature": T("Temperature")}, [Room("Hall\tway\nB", 18.0)]
    )
    view.render(RendererType.TEXTUAL)
    assert isinstance(view.renderer, TextualMainRenderer)
    app = view.renderer.app
    assert app is not None

    async with app.run_test(size=(80, 30)) as pilot:
        await pilot.pause()
        line = app.query_one(ComposeSourceTable).render_line(1).text

    assert "Hall way B" in line
    assert line.split() == ["1", "Hall", "way", "B", "18.0"]


@pytest.mark.asyncio
@pytest.mark.parametrize("is_cancelled", [False, True])
async def test_a_large_table_s_key_exports_its_rows_as_csv(
    is_cancelled: bool,
    tmp_path: Path,
) -> None:
    view = RoomsDataMainView()
    view.rooms.sort_column = "temperature"
    view.render(RendererType.TEXTUAL)
    assert isinstance(view.renderer, TextualMainRenderer)
    app = view.renderer.app
    assert app is not None

    async with app.run_test(size=(80, 30)) as pilot:
        app.query_one(ComposeSourceTable).focus()
        await pilot.pause()
        footer = [binding.description for (_, binding, *_rest) in app.active_bindings.values()]
        assert "Export CSV" in footer

        await pilot.press("e")
        await pilot.pause()
        assert [type(screen).__name__ for screen in app.screen_stack] == ["Screen", "FileSave"]
        # as the dialog's Save button does, or Cancel
        app.screen.dismiss(None if is_cancelled else tmp_path / "rooms")
        await pilot.pause()

    if is_cancelled:
        assert _names(tmp_path) == []
        return
    assert (tmp_path / "rooms.csv").read_text(encoding="utf-8").splitlines() == [
        "Room,Temperature,Occupants",
        "Hall,18.0,",
        "Bedroom,19.5,1",
        "Kitchen,21.5,2",
    ]


@pytest.mark.asyncio
async def test_a_large_table_without_an_export_filename_has_no_export_key(
    tmp_path: Path,
) -> None:
    view = RoomsDataMainView()
    view.rooms.export_filename = None
    view.render(RendererType.TEXTUAL)
    assert isinstance(view.renderer, TextualMainRenderer)
    app = view.renderer.app
    assert app is not None

    def footer() -> list[object]:
        """Read the keys that the app's footer shows."""
        return [getattr(key, "description", None) for key in pilot.app.query_one(Footer).children]

    async with app.run_test(size=(80, 30)) as pilot:
        app.query_one(ComposeSourceTable).focus()
        await pilot.pause()
        assert "Export CSV" not in footer()
        await pilot.press("e")
        await pilot.pause()
        assert [type(screen).__name__ for screen in app.screen_stack] == ["Screen"]

        view.rooms.export_filename = "rooms.csv"
        for _ in range(100):  # the footer builds its keys again after a refresh
            await pilot.pause()
            if "Export CSV" in footer():
                break
        assert "Export CSV" in footer()

        await pilot.press("e")
        await pilot.pause()
        view.rooms.export_filename = None  # e.g. a job's callback, while the dialog is open
        app.screen.dismiss(tmp_path / "rooms.csv")  # as the dialog's Save button does
        for _ in range(100):  # an export writes in a job
            await pilot.pause(0.05)
            if not view.jobs.is_running:
                break

    assert _names(tmp_path) == []


@pytest.mark.asyncio
async def test_a_check_box_column_leaves_its_header_and_cells_once_a_plain_one() -> None:
    view = CellWidgetsMainView()
    view.render(RendererType.TEXTUAL)
    assert isinstance(view.renderer, TextualMainRenderer)
    app = view.renderer.app
    assert app is not None
    assert isinstance(view.variables.renderer, TextualWidgetRenderer)
    box = view.variables.renderer.widget
    assert isinstance(box, ComposeFilterTable)

    def header() -> str:
        return str(next(iter(box.table.columns.values())).label)

    def first_cell() -> str:
        return str(box.table.get_cell_at(Coordinate(0, 0)))

    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.pause()
        boxed = (header(), first_cell())
        view.variables.cell_widgets = {2: CellWidget.combobox(["Input", "Output"])}
        await pilot.pause()

        # its cells too: drawn with the widgets the view holds
        assert [boxed, (header(), first_cell())] == [("▣ Keep", "☑"), ("Keep", "True")]


class _EscapeApp(App[None]):
    """A filter bar in an app counting the Escapes that reach it."""

    BINDINGS: ClassVar[list[BindingType]] = [Binding("escape", "escaped")]

    def __init__(self) -> None:
        super().__init__()
        self.bar = ComposeFilterBar()
        self.escapes = 0

    @override
    def compose(self) -> ComposeResult:
        yield self.bar

    def action_escaped(self) -> None:
        self.escapes += 1


@pytest.mark.asyncio
async def test_the_search_s_button_or_escape_empties_it_then_escape_goes_on() -> None:
    app = _EscapeApp()
    bar = app.bar
    searched: list[str] = []
    bar.search_edited.connect(searched.append)

    async with app.run_test() as pilot:
        assert not bar.clear_search.display
        await pilot.click(bar.search)
        await pilot.press(*"kit")
        assert bar.clear_search.display
        # the search is empty at once, not after the delay of typing, the focus kept
        await _click_laid_out(pilot, bar.clear_search)  # shown: laid out after a refresh
        assert (bar.search.value, searched[-1:], bar.clear_search.display) == ("", [""], False)
        assert app.focused is bar.search

        searched.clear()
        await pilot.press(*"kit", "escape")
        assert (bar.search.value, searched[-1:], app.escapes) == ("", [""], 0)
        await pilot.press("escape")
        assert app.escapes == 1


@pytest.mark.asyncio
async def test_the_search_s_button_shows_a_search_the_app_sets_before_a_user_s_edit_arrives() -> (
    None
):
    view, app, box = _sorted_rooms()
    bar = box.bar

    async with app.run_test(size=(160, 40)) as pilot:
        await pilot.click(bar.search)
        await pilot.press(*"kit", "enter")
        # the user empties the search, as its button does: Textual reports it later, after
        # the app sets another search
        bar.search.value = ""
        view.rooms.search = "hall"
        await pilot.pause()

        assert (bar.search.value, view.rooms.search) == ("hall", "hall")
        assert bar.clear_search.display


@pytest.mark.asyncio
async def test_a_table_s_picker_closes_on_escape_and_a_disabled_box_ignores_space() -> None:
    view = CellWidgetsMainView()
    view.variables.cell_styles = {(0, 0): CellStyle(is_enabled=False)}
    app = _app_of(view)
    box = _widget(view.variables)
    assert isinstance(box, ComposeFilterTable)
    table = box.table
    edits: list[tuple[int, int, str]] = []
    view.variables.cell_edited.connect(lambda row, column, text: edits.append((row, column, text)))

    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.pause()
        first = next(iter(table.columns.values())).get_render_width(table)
        await pilot.click(table, offset=(first + 1, 1))  # the first row's name
        await pilot.press("space")  # its box, disabled
        await pilot.press("f2")  # no field typed in: the role's picker
        await pilot.pause()
        picked = isinstance(app.screen, ComposeOptionPicker)
        await pilot.press("escape")
        await pilot.pause()
        await pilot.press("f2")
        await pilot.pause()
        await pilot.press("enter")  # the role it has
        await pilot.pause()

        assert picked
        assert not isinstance(app.screen, ComposeOptionPicker)
        assert edits == []
        assert view.variables.rows[0][:3] == ["True", "Length", "Input"]


@pytest.mark.asyncio
async def test_a_large_table_without_rows_answers_no_key_or_click() -> None:
    view = RoomsDataMainView()
    view.rooms.filters = {"temperature": ">30"}
    activated: list[Any] = []
    view.rooms.row_activated.connect(activated.append)
    app = _app_of(view)

    # 81 columns: the rows' numbers' 2, then 26 a header, one left over past the last
    async with app.run_test(size=(81, 30)) as pilot:
        table = app.query_one(ComposeSourceTable)
        table.focus()
        await pilot.press("space", "enter")
        await pilot.click(ComposeSourceTable, offset=(15, 1))
        await pilot.click(ComposeSourceTable, offset=(80, 0))
        await pilot.pause()

        assert (view.rooms.selected_ids, activated, view.rooms.sort_column) == ([], [], None)


@define_view
class _EmptyDataMainView(MainView):
    app_title = "Empty"
    extension = ".empty"

    table: SourceTableView = Factory(SourceTableView)  # no source: no column


@pytest.mark.asyncio
async def test_a_large_table_without_columns_draws_its_lines_empty() -> None:
    app = _app_of(_EmptyDataMainView())

    async with app.run_test(size=(80, 20)) as pilot:
        await pilot.pause()
        table = app.query_one(ComposeSourceTable)

        assert table.render_line(0).text.strip() == ""


@pytest.mark.asyncio
async def test_a_table_emptied_under_its_cursor_answers_no_key() -> None:
    view = CellWidgetsMainView()
    app = _app_of(view)
    places_view = EditableTableMainView()
    places_app = _app_of(places_view)
    edits: list[tuple[int, int, str]] = []
    view.variables.cell_edited.connect(lambda row, column, text: edits.append((row, column, text)))

    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.pause()
        table = _widget(view.variables)
        assert isinstance(table, ComposeFilterTable)
        name = next(iter(table.table.columns.values())).get_render_width(table.table) + 1
        await pilot.click(table.table, offset=(name, 1))  # the cursor shown, on the first row
        view.variables.rows = []  # e.g. its records deleted
        await pilot.pause()
        await pilot.press("space", "f2")
        await pilot.pause()
        assert not isinstance(app.screen, ComposeOptionPicker)
    async with places_app.run_test(size=(120, 40)) as pilot:
        await pilot.pause()
        places = _widget(places_view.places)
        assert isinstance(places, ComposeFilterTable)
        await pilot.click(places.table, offset=(2, 1))
        places_view.places.rows = []
        await pilot.pause()
        await pilot.press("f2")
        await pilot.pause()
        assert not isinstance(places_app.screen, ComposeRowEditor)

    assert edits == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("removes", "expected"),
    [(False, [["b", "2"], ["za", "91"]]), (True, [["b", "2"]])],
)
async def test_a_row_s_edit_of_several_cells_stays_on_its_record(
    *, removes: bool, expected: list[list[str]]
) -> None:
    view = EditableTableMainView()
    view.places.editable_columns = [0, 1]
    view.places.rows = [["a", "1"], ["b", "2"]]
    app = _app_of(view)

    def answer(row: int, column: int, text: str) -> None:
        rows = replace_cell(view.places.rows, row, column, text)
        view.places.rows = [*rows[:row], *rows[row + 1 :]] if removes else sorted(rows)

    view.places.cell_edited.connect(answer)

    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.pause()
        table = _widget(view.places)
        assert isinstance(table, ComposeFilterTable)
        await pilot.click(table.table, offset=(2, 1))
        await pilot.press("f2")
        await pilot.pause()
        await pilot.press("ctrl+a", "z", "tab", "ctrl+a", "9", "enter")
        await pilot.pause()

    assert view.places.rows == expected


@pytest.mark.asyncio
async def test_an_edit_whose_answer_empties_the_table_leaves_its_other_cells() -> None:
    view = EditableTableMainView()
    view.places.editable_columns = [0, 1]
    app = _app_of(view)
    edits: list[tuple[int, int, str]] = []

    def answer(row: int, column: int, text: str) -> None:
        edits.append((row, column, text))
        view.places.rows = []  # e.g. the edit deletes its record

    view.places.cell_edited.connect(answer)

    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.pause()
        table = _widget(view.places)
        assert isinstance(table, ComposeFilterTable)
        await pilot.click(table.table, offset=(2, 1))
        await pilot.press("f2")
        await pilot.pause()
        await pilot.press("end", *"side", "tab", "end", *"er", "enter")
        await pilot.pause()

        assert edits == [(0, 0, "Lakeside")]  # the note's edit had no row left
        assert view.places.rows == []


@pytest.mark.asyncio
async def test_a_table_selecting_several_shows_its_cursor_first_and_checks_none_by_its_header() -> (
    None
):
    view = HorizontalMainView()
    table_view = view.tables.narrow
    table_view.selection_mode = SelectionMode.MULTIPLE
    app = _app_of(view)
    emitted: list[list[int]] = []
    table_view.selection_changed.connect(emitted.append)

    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.pause()
        box = _widget(table_view)
        assert isinstance(box, ComposeFilterTable)
        await pilot.click(box.table, offset=(1, 0))  # the header of the selection's column
        box.table.focus()
        await pilot.press("enter")  # the cursor shows, selecting nothing yet
        await pilot.pause()
        shown = box.table.show_cursor
        table_view.rows = []
        await pilot.pause()
        await pilot.press("enter")  # no row under the cursor
        await pilot.pause()

        assert shown
        assert emitted == []


@pytest.mark.asyncio
async def test_the_filter_bar_offers_the_columns_set_before_the_app_runs_and_adds_by_button() -> (
    None
):
    view, app, box = _sorted_rooms()
    view.rooms.filterable_columns = [1, 2]  # the temperature and the occupants
    bar = box.bar

    async with app.run_test(size=(160, 40)) as pilot:
        await pilot.pause()
        await pilot.click(bar.search)
        await pilot.press("enter")  # nothing typed since: no search
        await pilot.click(bar.add_filter)
        await pilot.pause()
        await pilot.click(bar.column)
        await pilot.pause()
        await pilot.press("home", "enter")  # the blank option: no column
        await pilot.pause()
        blank_placeholder = bar.value.placeholder
        await pilot.click(bar.add)  # nothing to add without a column
        await pilot.pause()
        await _add_filter(pilot, bar, 1, ">5")  # the second offered: the occupants

        assert blank_placeholder == ""
        assert view.rooms.search == ""
        assert view.rooms.filters == {2: ">5"}


@pytest.mark.asyncio
async def test_f2_on_a_row_whose_editable_cells_are_disabled_opens_nothing() -> None:
    view = CellWidgetsMainView()
    view.variables.cell_styles = {(0, 2): CellStyle(is_enabled=False)}  # its role
    app = _app_of(view)

    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.pause()
        box = _widget(view.variables)
        assert isinstance(box, ComposeFilterTable)
        name = next(iter(box.table.columns.values())).get_render_width(box.table) + 1
        await pilot.click(box.table, offset=(name, 1))  # the first row
        await pilot.press("f2")
        await pilot.pause()

        assert not isinstance(app.screen, (ComposeOptionPicker, ComposeRowEditor))


def _detail_titles(box: ComposeFilterTable) -> list[str]:
    """Get the titles of the details shown under `box`'s table, in order."""
    return [
        str(title.render())
        for title in box.details.query(".detail-title")
        if title.parent is not None and title.parent.display
    ]


@pytest.mark.asyncio
async def test_a_row_s_arrow_shows_its_detail_under_the_table_without_selecting_the_row() -> None:
    view = OrdersMainView()
    app = _app_of(view)
    orders = view.orders
    events: list[tuple[str, list[int]]] = []
    orders.expanded_changed.connect(lambda rows: events.append(("expanded", rows)))
    orders.selection_changed.connect(lambda rows: events.append(("selected", rows)))

    async with app.run_test(size=(80, 40)) as pilot:
        await pilot.pause()
        box = _widget(orders)
        assert isinstance(box, ComposeFilterTable)
        table = box.table

        def arrows() -> list[str]:
            return [table.render_line(y).text.split()[0] for y in range(1, 4)]

        assert arrows() == ["▸", "102", "▸"]
        await pilot.click(table, offset=(1, 1))  # the first row's arrow
        await pilot.pause()
        assert events == [("expanded", [0])]
        assert arrows() == ["▾", "102", "▸"]
        detail = orders.detail_view(0)
        assert isinstance(detail, PartsTableView)
        parts = _widget(detail)
        assert isinstance(parts, ComposeFilterTable)
        await _wait_until(pilot, lambda: parts.table.row_count == 2)
        assert _detail_titles(box) == ["▾ 101  Martin  Martin"]

        # + and - on the cursor's row; the details in the rows' order
        orders.selected_rows = [2]
        table.focus()
        await pilot.press("plus")
        await pilot.pause()
        assert _detail_titles(box) == ["▾ 101  Martin  Martin", "▾ 103  Bernard  Bernard"]
        await pilot.press("plus")  # already expanded
        assert orders.expanded_rows == [0, 2]
        await pilot.press("minus")
        await pilot.pause()
        assert orders.expanded_rows == [0]
        # the cursor shown on another row, which the arrow's click leaves selected
        await pilot.click(table, offset=(1, 1))
        await pilot.pause()
        assert orders.selected_rows == [2]
        # from code: shown, not the user's doing
        orders.expanded_rows = [2, 0]
        await pilot.pause()
        assert _detail_titles(box) == ["▾ 101  Martin  Martin", "▾ 103  Bernard  Bernard"]
        assert events == [
            ("expanded", [0]),
            ("expanded", [0, 2]),
            ("expanded", [0]),
            ("expanded", []),
        ]

        orders.search = "Bernard"  # the first row hidden, with its detail
        await pilot.pause()
        assert _detail_titles(box) == ["▾ 103  Bernard  Bernard"]
        orders.search = ""
        orders.records = [ORDERS[2], ORDERS[0]]  # their details follow their rows
        await pilot.pause()
        assert _detail_titles(box) == ["▾ 103  Bernard  Bernard", "▾ 101  Martin  Martin"]
        orders.records = list(ORDERS[1:])  # its record gone, its widget goes too
        await _wait_until(pilot, lambda: not parts.is_attached)
        assert _detail_titles(box) == ["▾ 103  Bernard  Bernard"]


@pytest.mark.asyncio
async def test_a_click_with_ctrl_expands_no_row_and_enter_opens_it() -> None:
    view = OrdersMainView()
    orders = view.orders
    orders.expands_on_click = True
    app = _app_of(view)
    events: list[tuple[str, object]] = []
    orders.selection_changed.connect(lambda rows: events.append(("selected", rows)))
    orders.expanded_changed.connect(lambda rows: events.append(("expanded", rows)))
    orders.row_activated.connect(lambda row: events.append(("activated", row)))
    orders.cell_clicked.connect(lambda row, _column: events.append(("clicked", row)))

    async with app.run_test(size=(80, 40)) as pilot:
        await pilot.pause()
        box = _widget(orders)
        assert isinstance(box, ComposeFilterTable)
        table = box.table
        line = table.render_line(1).text
        client = line.index("Martin")

        await pilot.click(table, offset=(client, 1), control=True)
        await pilot.pause()
        assert events == [("selected", [0])]
        table.focus()
        await pilot.press("enter")
        await pilot.pause()
        assert events[1:] == [("activated", 0)]
        assert orders.expanded_rows == []


@pytest.mark.asyncio
async def test_a_row_expanded_before_the_app_starts_shows_its_detail() -> None:
    view = OrdersMainView()
    view.orders.expanded_rows = [0, 2]
    app = _app_of(view)
    async with app.run_test(size=(80, 40)) as pilot:
        box = _widget(view.orders)
        assert isinstance(box, ComposeFilterTable)
        shown = view.orders.detail_view(2)
        assert shown is not None
        detail = _widget(shown)
        assert isinstance(detail, ComposeFilterTable)
        await _wait_until(pilot, lambda: detail.table.row_count == 1)
        assert _detail_titles(box) == ["▾ 101  Martin  Martin", "▾ 103  Bernard  Bernard"]


@pytest.mark.asyncio
async def test_a_row_menu_covered_as_its_row_goes_stays_and_refuses_its_entries() -> None:
    view = OrderMenusMainView()
    app = _app_of(view)
    orders = view.orders
    picked: list[Optional[int]] = []
    orders.order_menu.open_order.triggered.connect(lambda: picked.append(orders.menu_row))

    async with app.run_test() as pilot:
        await pilot.pause()
        box = _widget(orders)
        assert isinstance(box, ComposeFilterTable)
        app.screen.set_focus(box.table)
        await pilot.pause()
        await pilot.press("shift+f10")  # no row selected: the cursor shows none
        await pilot.pause()
        assert not isinstance(app.screen, ComposeMenuPopup)
        orders.selected_rows = [2]
        await pilot.pause()
        await pilot.press("shift+f10")
        await pilot.pause()
        popup = app.screen
        assert isinstance(popup, ComposeMenuPopup)
        await pilot.press("escape")  # closed, nothing picked
        await pilot.pause()
        assert app.screen is not popup
        await pilot.press("shift+f10")
        await pilot.pause()
        popup = app.screen
        assert isinstance(popup, ComposeMenuPopup)

        # e.g. a job's callback showing a dialog: the popup isn't on top as its row goes
        cover: ModalScreen[None] = ModalScreen()
        await app.push_screen(cover)
        orders.records = list(ORDERS[:2])
        await pilot.pause()
        assert app.screen is cover  # not dismissed in place of the popup
        cover.dismiss()
        await pilot.pause()
        assert app.screen is popup
        await pilot.press("enter")  # Open, its row gone
        await pilot.pause()
        assert app.screen is not popup
        assert picked == []


@pytest.mark.asyncio
async def test_a_row_menu_s_entry_acts_only_from_the_list_of_an_enabled_table() -> None:
    view = OrderMenusMainView()
    app = _app_of(view)
    orders = view.orders
    picked: list[Optional[int]] = []
    orders.order_menu.open_order.triggered.connect(lambda: picked.append(orders.menu_row))
    # its key would act on the row of the menu opened last: unbound, as on Qt and the web
    orders.order_menu.open_order.shortcut = "Ctrl+d"

    async with app.run_test() as pilot:
        await pilot.pause()
        box = _widget(orders)
        assert isinstance(box, ComposeFilterTable)
        orders.selected_rows = [2]
        app.screen.set_focus(box.table)
        await pilot.pause()
        await pilot.press("shift+f10")
        await pilot.pause()
        assert isinstance(app.screen, ComposeMenuPopup)
        await pilot.press("escape")  # closed: `menu_row` stays the row of its last
        await pilot.pause()
        assert orders.menu_row == 2
        await pilot.press("ctrl+d")
        orders.order_menu.open_order.shortcut = "Ctrl+e"  # set once the app runs
        await pilot.pause()
        await pilot.press("ctrl+e")
        await pilot.pause()
        assert picked == []

        await pilot.press("shift+f10")
        await pilot.pause()
        assert isinstance(app.screen, ComposeMenuPopup)
        # e.g. a job that disables the table while its row's menu is open
        orders.is_enabled = False
        await pilot.pause()
        await pilot.press("enter")  # Open, its table disabled
        await pilot.pause()
        assert picked == []
        orders.is_enabled = True
        await pilot.pause()
        app.screen.set_focus(box.table)  # a disabled table lost the focus
        await pilot.pause()
        await pilot.press("shift+f10")
        await pilot.pause()
        await pilot.press("enter")  # Open, from the list of an enabled table
        await pilot.pause()
        assert picked == [2]


@pytest.mark.asyncio
async def test_a_link_cell_has_a_link_s_color_in_each_theme() -> None:
    view = LinksMainView()
    view.render(RendererType.TEXTUAL)
    assert isinstance(view.renderer, TextualMainRenderer)
    app = view.renderer.app
    assert app is not None
    box = _widget(view.router.runs.runs)
    assert isinstance(box, ComposeFilterTable)
    link = _widget(view.router.runs.latest)

    def cell_and_link_colors() -> tuple[Optional[Color], Optional[Color]]:
        cell = box.table.get_row_at(0)[1]
        assert isinstance(cell.style, Style)
        assert cell.style.underline
        return cell.style.color, link.rich_style.color

    async with app.run_test() as pilot:
        # filled before the table was styled: drawn again in the theme's color
        await _wait_until(pilot, lambda: len(set(cell_and_link_colors())) == 1)
        dark, _ = cell_and_link_colors()
        assert dark is not None
        box.table.cursor_coordinate = Coordinate(1, 1)
        app.theme = "textual-light"  # another primary color
        await _wait_until(pilot, lambda: cell_and_link_colors() != (dark, dark))
        light, shown = cell_and_link_colors()
        assert light == shown
        assert box.table.cursor_coordinate == Coordinate(1, 1)  # not drawn from scratch


def _long_table() -> TableView:
    """Get a table of more rows than a terminal has lines, that the user can enlarge."""
    return TableView(can_enlarge=True, headers=["Run"], rows=[[f"run {row}"] for row in range(200)])


def _long_source_table() -> SourceTableView:
    """Get a large table of more rows than a terminal has lines, that the user can enlarge."""
    return SourceTableView(
        can_enlarge=True,
        source=ListSource(
            Room, {"name": "Room"}, [Room(f"room {row}", 20.0) for row in range(200)]
        ),
    )


#: a table of each kind, each drawn by its own widget
_LONG_TABLES = pytest.mark.parametrize("make_table", [_long_table, _long_source_table])


@define_view
class _TableColumn(VerticalView):
    table: View = Factory(TableView)
    cancel: ButtonView = child(ButtonView, text="Cancel")


@define_view
class _RunsPage(PageView):
    route = "runs"
    page_title = "Runs"

    runs: _TableColumn = Factory(_TableColumn)
    details: ButtonView = child(ButtonView, text="Details")


@define_view
class _RunsRouter(Router):
    runs: _RunsPage = Factory(_RunsPage)


@define_view
class _RunsMainView(MainView):
    router: _RunsRouter = Factory(_RunsRouter)


@define_view
class _TableAloneMainView(MainView):
    table: View = Factory(TableView)


@define_view
class _TableOverButton(SplitterView):
    orientation = Orientation.VERTICAL

    table: View = Factory(TableView)
    run: ButtonView = child(ButtonView, text="Run")


@define_view
class _SplitterMainView(MainView):
    splitter: _TableOverButton = Factory(_TableOverButton)


@pytest.mark.asyncio
@_LONG_TABLES
async def test_a_page_scrolls_to_the_view_under_a_long_table_in_a_column(
    make_table: Callable[[], View],
) -> None:
    view = _RunsMainView(router=_RunsRouter(runs=_RunsPage(runs=_TableColumn(table=make_table()))))
    app = _app_of(view)
    table = _widget(view.router.runs.runs.table)
    details = _widget(view.router.runs.details)
    async with app.run_test(size=(80, 30)) as pilot:
        scroll = app.screen.query_one(VerticalScroll)
        # laid out with its rows: the end to scroll to is the page's whole height
        await _wait_until(pilot, lambda: table.region.height >= scroll.region.height)
        scroll.scroll_end(animate=False)
        await _wait_until(pilot, lambda: scroll.region.contains_region(details.region))


@pytest.mark.asyncio
@_LONG_TABLES
async def test_a_long_table_alone_in_the_window_takes_the_window_s_height(
    make_table: Callable[[], View],
) -> None:
    view = _TableAloneMainView(table=make_table())
    app = _app_of(view)
    table = _widget(view.table)
    async with app.run_test(size=(80, 30)) as pilot:
        scroll = app.screen.query_one(VerticalScroll)
        await _wait_until(pilot, lambda: table.region.height == scroll.region.height)


def _long_filtered_table() -> TableView:
    table = _long_table()
    table.filterable_columns = [0]
    return table


def _long_filtered_source_table() -> SourceTableView:
    table = _long_source_table()
    table.filterable_columns = ["name"]
    return table


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("make_table", "in_page"),
    [
        (_long_filtered_table, False),
        (_long_filtered_table, True),
        (_long_filtered_source_table, True),
    ],
)
async def test_a_long_table_and_its_filter_bar_fit_the_window_at_each_size(
    make_table: Callable[[], View], *, in_page: bool
) -> None:
    table = make_table()
    view: MainView = (
        _RunsMainView(router=_RunsRouter(runs=_RunsPage(runs=_TableColumn(table=table))))
        if in_page
        else _TableAloneMainView(table=table)
    )
    app = _app_of(view)
    widget = _widget(table)
    assert isinstance(widget, (ComposeFilterTable, ComposeDataFilterTable))
    async with app.run_test(size=(80, 30)) as pilot:
        scroll = app.screen.query_one(VerticalScroll)

        def fits() -> bool:
            bar = widget.bar.outer_size.height + 1  # the empty line under it
            return (
                scroll.size.height > 0
                and widget.region.height == scroll.size.height
                and widget.table.region.height == scroll.size.height - bar
            )

        await _wait_until(pilot, fits)
        for height in (40, 20):
            await pilot.resize_terminal(80, height)
            await _wait_until(pilot, lambda: app.size.height == height and fits())  # noqa: B023 (called in its turn)


@pytest.mark.asyncio
async def test_the_page_scrolls_to_the_detail_under_a_long_table_alone_in_the_window() -> None:
    view = OrdersMainView()
    view.orders.columns = [Column("number", "Order")]  # no filter bar
    view.orders.records = [Order(number, "Martin", ORDERS[0].parts) for number in range(60)]
    app = _app_of(view)
    box = _widget(view.orders)
    assert isinstance(box, ComposeFilterTable)
    async with app.run_test(size=(80, 20)) as pilot:
        scroll = app.screen.query_one(VerticalScroll)
        view.orders.expanded_rows = [0]
        await _wait_until(pilot, lambda: box.details.region.height > 0)
        scroll.scroll_end(animate=False)
        await _wait_until(
            pilot,
            lambda: (
                box.region.contains_region(box.details.region)
                and scroll.region.contains_region(box.details.region)
            ),
        )


@pytest.mark.asyncio
@_LONG_TABLES
async def test_an_enlarged_long_table_of_a_column_shows_its_rows_above_the_footer(
    make_table: Callable[[], View],
) -> None:
    view = _RunsMainView(router=_RunsRouter(runs=_RunsPage(runs=_TableColumn(table=make_table()))))
    app = _app_of(view)
    widget = _widget(view.router.runs.runs.table)
    assert isinstance(widget, (ComposeFilterTable, ComposeDataFilterTable))
    async with app.run_test(size=(80, 30)) as pilot:
        await _wait_until(pilot, lambda: widget.table.region.area > 0)
        widget.table.focus()
        await pilot.press("f")
        # as tall as the enlarged widget, not as the screen: the footer would hide its last line
        await _wait_until(
            pilot,
            lambda: (
                app.screen.maximized is widget
                and widget.table.region.height == widget.region.height
                and widget.region.contains_region(widget.table.region)
            ),
        )
        # fitted once: a layout that asks for the next one would keep the processor busy
        layouts: list[object] = []
        app.screen.screen_layout_refresh_signal.subscribe(widget, layouts.append)
        for _ in range(10):
            await pilot.pause()
        assert len(layouts) < 5


@define_view
class _TableDialog(ContentDialogView[View]):
    content: View = Factory(TableView)


@define_view
class _DialogMainView(MainView):
    dialog: _TableDialog = Factory(_TableDialog)


@pytest.mark.asyncio
@pytest.mark.parametrize("make_table", [_long_filtered_table, _long_filtered_source_table])
async def test_a_long_table_and_its_filter_bar_fit_their_dialog(
    make_table: Callable[[], View],
) -> None:
    table = make_table()
    view = _DialogMainView(dialog=_TableDialog(content=table))
    app = _app_of(view)
    widget = _widget(table)
    assert isinstance(widget, (ComposeFilterTable, ComposeDataFilterTable))
    async with app.run_test(size=(80, 30)) as pilot:
        view.dialog.open()
        await _wait_until(pilot, lambda: widget.region.height > 0)
        screen = app.screen
        assert isinstance(screen, ComposeFormDialog)
        # all the room above the buttons, which stay shown: nothing is left to scroll
        await _wait_until(
            pilot,
            lambda: (
                widget.region.bottom == screen.foot.region.y
                and widget.region.y == screen.box.content_region.y
                and screen.box.max_scroll_y == 0
            ),
        )


@pytest.mark.asyncio
@_LONG_TABLES
async def test_a_long_table_in_a_splitter_s_pane_shows_its_rows_in_the_pane(
    make_table: Callable[[], View],
) -> None:
    view = _SplitterMainView(splitter=_TableOverButton(table=make_table()))
    app = _app_of(view)
    widget = _widget(view.splitter.table)
    assert isinstance(widget, (ComposeFilterTable, ComposeDataFilterTable))
    async with app.run_test(size=(80, 30)) as pilot:
        # the pane is shorter than the screen: the table scrolls its rows in it
        await _wait_until(
            pilot,
            lambda: (
                0 < widget.region.height < app.screen.size.height
                and widget.table.region.height == widget.region.height
            ),
        )


@define_view
class _SplitPage(PageView):
    route = "split"
    page_title = "Split"

    splitter: _TableOverButton = Factory(_TableOverButton)


@define_view
class _SplitRouter(Router):
    split: _SplitPage = Factory(_SplitPage)


@define_view
class _SplitMainView(MainView):
    router: _SplitRouter = Factory(_SplitRouter)


@pytest.mark.asyncio
@pytest.mark.parametrize("make_table", [_long_filtered_table, _long_filtered_source_table])
async def test_a_long_table_and_its_filter_bar_fit_a_splitter_s_pane_in_a_page(
    make_table: Callable[[], View],
) -> None:
    table = make_table()
    page = _SplitPage(splitter=_TableOverButton(table=table))
    app = _app_of(_SplitMainView(router=_SplitRouter(split=page)))
    widget = _widget(table)
    assert isinstance(widget, (ComposeFilterTable, ComposeDataFilterTable))
    async with app.run_test(size=(80, 30)) as pilot:
        # the pane is shorter than the page: the table's last row shows in it
        await _wait_until(
            pilot,
            lambda: (
                widget.bar.region.height > 0
                and 0 < widget.region.height < app.screen.size.height // 2
                and widget.table.region.bottom == widget.region.bottom
            ),
        )


@pytest.mark.asyncio
async def test_a_table_shows_the_lines_of_its_max_height_until_enlarged() -> None:
    view = CappedTableMainView()
    app = _app_of(view)
    widget = _widget(view.runs)
    assert isinstance(widget, ComposeFilterTable)
    lines = CAPPED_HEIGHT // PIXELS_PER_ROW
    async with app.run_test(size=(80, 30)) as pilot:
        # in a column, it would take the terminal's height
        await _wait_until(pilot, lambda: widget.table.region.height == lines)
        widget.table.focus()

        await pilot.press("f")
        await _wait_until(
            pilot,
            lambda: app.screen.maximized is widget and widget.table.region.height > lines,
        )
        enlarged = widget.table.region.height
        view.runs.max_height = PIXELS_PER_ROW  # taken once back: the headers and a row
        await pilot.pause()
        assert widget.table.region.height == enlarged

        await pilot.press("f")
        await _wait_until(pilot, lambda: widget.table.region.height == 2)
        view.runs.max_height = None
        await _wait_until(pilot, lambda: widget.table.region.height > lines)


@pytest.mark.asyncio
async def test_a_large_table_shows_the_lines_of_its_max_height_until_enlarged() -> None:
    view = CappedSourceTableMainView()
    app = _app_of(view)
    widget = _widget(view.rooms)
    assert isinstance(widget, ComposeDataFilterTable)
    lines = CAPPED_HEIGHT // PIXELS_PER_ROW
    async with app.run_test(size=(80, 30)) as pilot:
        # its box ends with its rows: without its cap, it takes the terminal's spare height
        await _wait_until(
            pilot,
            lambda: (
                widget.table.region.height == lines
                and widget.table.region.bottom == widget.region.bottom
            ),
        )
        widget.table.focus()

        await pilot.press("f")
        await _wait_until(
            pilot,
            lambda: app.screen.maximized is widget and widget.table.region.height > lines,
        )
        enlarged = widget.table.region.height
        view.rooms.max_height = PIXELS_PER_ROW  # taken once back: the headers and a row
        await pilot.pause()
        assert widget.table.region.height == enlarged

        await pilot.press("f")
        await _wait_until(pilot, lambda: widget.table.region.height == 2)
        view.rooms.max_height = None
        await _wait_until(pilot, lambda: widget.table.region.height > lines)
