"""Tests of the web tables and their filter bars."""

from __future__ import annotations

import contextlib
import errno
import json
import re
import sys
from pathlib import Path
from typing import TYPE_CHECKING, Any, NamedTuple, cast

import attrs
import pytest
from typing_extensions import override

pytest.importorskip("starlette")
# Starlette's test client: httpx2, which needs Python 3.11, or httpx before it
pytest.importorskip("httpx2" if sys.version_info >= (3, 11) else "httpx")

from markupsafe import escape

from composeui.core._views.tables import SOURCE_TABLE_WINDOW
from composeui.core.model import RefusedError
from composeui.core.registry import RendererType
from composeui.core.view import (
    CellStyle,
    CellWidget,
    EditRefusedError,
    ListSource,
    MainView,
    SelectionMode,
    SourceTableView,
    TableView,
    VerticalView,
    child,
    define_view,
    replace_cell,
)
from composeui.webcore._renderers.tables import WebTableRenderer
from composeui.webcore.session import WebSession
from composeui.webcore.webapplication import WebApplication
from composeui.webcore.webrenderer import (
    WebRenderer,
    handle_event,
)
from tests.growth import growth
from tests.leftpages import LeftPagesMainView, PipePage, RoomMenu
from tests.studyfiles import StudyFilesTableMainView, StudyPathsMainView
from tests.studyinputs import INPUT_FOLDER, OUTPUT_FILE, PATH, StudyInputsMainView
from tests.tables import (
    CAPPED_HEIGHT,
    ORDERS,
    CachedOrdersMainView,
    CappedSourceTableMainView,
    CappedTableMainView,
    CellWidgetsMainView,
    DataFilesTableMainView,
    EditableTableMainView,
    MillionRowsMainView,
    MillionSource,
    OrderMenusMainView,
    OrdersMainView,
    PartsTableView,
    Room,
    RoomsDataMainView,
    RoomsMainView,
    SortedRoomsMainView,
    StyledTablesMainView,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator, Sequence

    if sys.version_info >= (3, 11):
        import httpx2 as httpx
    else:
        import httpx
    from starlette.testclient import TestClient

    from tests.horizontal import HorizontalMainView
    from tests.pipeform import PipeMainView


from tests.webcore.support import (
    _Browser,
    _cells,
    _count,
    _element,
    _field_id,
    _find,
    _listed,
    _page_tag,
    _pick_cell_file,
    _rows_version,
    _show_pages,
    _shows_files,
    _swapped,
    _widget_id,
)


@define_view
class _PartsMainView(MainView):
    parts: TableView = child(TableView, headers=["Name", "Size", "Drawing"])


def _row_tags(renderer: Any, row: int) -> list[tuple[str, dict[str, str | None]]]:
    """Get the tags and attributes in a row of a table, as the table's HTML has them."""
    element = _element(renderer.to_html(), f"{_widget_id(renderer)}-row-{row}")
    return element.descendants


@pytest.fixture
def study_files(tmp_path: Path) -> Iterator[tuple[TestClient, StudyFilesTableMainView, Path]]:
    """Serve a table whose file path cells list the `.export` files of a folder of studies.

    Yield a client, its main view and the folder: `beam/beam.export`, `beam/beam.comm`.
    """
    root = tmp_path / "studies"
    (root / "beam").mkdir(parents=True)
    for name in ("beam.export", "beam.comm"):
        (root / "beam" / name).write_text("")
    views: list[StudyFilesTableMainView] = []

    class StudyFilesApp(WebApplication[StudyFilesTableMainView]):
        @override
        def setup_session(self, main_view: StudyFilesTableMainView) -> None:
            main_view.status_bar.timeout = 0
            main_view.inputs.cell_widgets = {
                1: CellWidget.file_path({"Code_Aster": (".export",)}, server_roots=(root,))
            }
            views.append(main_view)

    app = StudyFilesApp(build_main_view=StudyFilesTableMainView)
    with _Browser(app.create_starlette_app()) as client:
        client.get("/")
        (view,) = views
        yield client, view, root


def test_a_table_s_file_path_with_server_roots_is_picked_among_their_files(
    study_files: tuple[TestClient, StudyFilesTableMainView, Path],
) -> None:
    client, view, root = study_files
    table = view.inputs
    renderer = table.renderer
    assert isinstance(renderer, WebTableRenderer)
    edits: list[tuple[int, int, str]] = []
    table.cell_edited.connect(lambda row, column, text: edits.append((row, column, text)))
    button = _element(renderer.to_html(), f"{renderer.widget_id}-cell-1-1").attributes
    assert json.loads(button["hx-vals"] or "") == {
        "event": "browse",
        "row": 1,
        "column": 1,
        "cells": _cells(renderer, 1),
    }

    def post(event: str, **values: str) -> str:
        response: httpx.Response = client.post(
            f"/_composeui/widget/{renderer.widget_id}", data={"event": event, **values}
        )
        return response.text

    body = post("browse", row="1", cells=_cells(renderer, 1), column="1")
    assert "hidden" not in _swapped(body, f"{renderer.widget_id}-files").attributes
    assert _listed(body, renderer) == [("browse-folder", "beam")]
    body = post("browse-folder", name="beam")
    assert _listed(body, renderer) == [("browse-parent", ""), ("browse-file", "beam.export")]
    assert _find(body, f"{renderer.widget_id}-files") is None  # only the list swaps

    body = post("browse-file", name="beam.export")

    # as the user's edit of the cell the list opened for
    path = str(root.resolve() / "beam" / "beam.export")
    assert edits == [(1, 1, path)]
    assert table.rows[1] == ["Commands", path]
    assert path in _swapped(body, f"{renderer.widget_id}-body").text  # the cell shows it
    assert "hidden" in _swapped(body, f"{renderer.widget_id}-files").attributes
    # opened again: in the folder of the cell's file
    assert _listed(post("browse", row="1", cells=_cells(renderer, 1), column="1"), renderer)[
        -1
    ] == (
        "browse-file",
        "beam.export",
    )
    post("browse-close")
    assert not _shows_files(renderer)


def test_a_table_s_path_by_kind_lists_the_study_as_each_row_s_kind_picks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    study, elsewhere = tmp_path / "study", tmp_path / "elsewhere"
    (study / "inputs" / "materials").mkdir(parents=True)
    (study / "summary.txt").write_text("")
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)  # the process started in another folder
    views: list[StudyInputsMainView] = []

    class StudyInputsApp(WebApplication[StudyInputsMainView]):
        @override
        def setup_session(self, main_view: StudyInputsMainView) -> None:
            main_view.status_bar.timeout = 0
            main_view.show_study(study)
            views.append(main_view)

    app = StudyInputsApp(build_main_view=StudyInputsMainView)
    with _Browser(app.create_starlette_app()) as client:
        client.get("/")
        (view,) = views
        table = view.files
        renderer = table.renderer
        assert isinstance(renderer, WebTableRenderer)

        def post(event: str, **values: str) -> str:
            response: httpx.Response = client.post(
                f"/_composeui/widget/{renderer.widget_id}", data={"event": event, **values}
            )
            return response.text

        def path(row: int) -> str:
            return table.rows[row][PATH]

        # a folder: its list of folders, from the cell's own, picking the folder shown
        body = post("browse", row="1", cells=_cells(renderer, 1), column=str(PATH))
        assert _listed(body, renderer) == [("browse-parent", "")]
        post("browse-file", name="materials")  # a file's event: not this list's
        post("browse-parent")
        post("browse-choose")
        assert path(1) == "inputs"
        # a file to save: in the study, the name typed, a file that exists replaced once agreed
        post("browse", row="2", cells=_cells(renderer, 2), column=str(PATH))
        post("browse-save", name="summary")
        assert path(2) == "report.txt"
        post("browse-replace")
        assert path(2) == "summary.txt"
        # the kind picked: the path cell's widget follows, and the body swaps to show it
        body = post("pick", row="3", cells=_cells(renderer, 3), column="1", text=OUTPUT_FILE)
        assert _find(body, f"{renderer.widget_id}-body") is not None
        post("browse", row="3", cells=_cells(renderer, 3), column=str(PATH))
        post("browse-save", name="totals")
        assert path(3) == "totals.txt"
        # typed: from the study, and refused out of it, `..` followed
        for text, shown in [(str(Path("inputs", "mesh.med")), True), ("../elsewhere/x.med", False)]:
            for event in ("start_edit", "edit"):
                post(event, row="0", column=str(PATH), text=text, version=_rows_version(renderer))
            assert (path(0) == text) == shown, text
        # without roots, the browser can't give a folder's path: typed, without a button
        table.cell_widgets = {
            **table.cell_widgets,
            PATH: CellWidget.path_by(1, {INPUT_FOLDER: CellWidget.folder_path()}),
        }
        cell = _element(renderer.to_html(), f"{renderer.widget_id}-row-1")
        assert [tag for tag, _attributes in cell.descendants if tag == "button"] == []


@pytest.fixture
def study_paths(tmp_path: Path) -> Iterator[tuple[TestClient, StudyPathsMainView, Path]]:
    """Serve a table whose `cell_widget` picks a file in its first row, a folder in its second.

    Without roots, until a test gives the folder that it yields, with `beam/` and `beam.med`,
    after a client and its main view.
    """
    (tmp_path / "beam").mkdir()
    (tmp_path / "beam.med").write_text("")
    views: list[StudyPathsMainView] = []

    class StudyPathsApp(WebApplication[StudyPathsMainView]):
        @override
        def setup_session(self, main_view: StudyPathsMainView) -> None:
            main_view.status_bar.timeout = 0
            views.append(main_view)

    app = StudyPathsApp(build_main_view=StudyPathsMainView)
    with _Browser(app.create_starlette_app()) as client:
        client.get("/")
        (view,) = views
        yield client, view, tmp_path


def test_a_table_s_cell_widget_of_each_row_lists_its_own_server_files(
    study_paths: tuple[TestClient, StudyPathsMainView, Path],
) -> None:
    client, view, root = study_paths
    renderer = view.inputs.renderer
    assert isinstance(renderer, WebTableRenderer)

    def post(event: str, **values: str) -> str:
        response: httpx.Response = client.post(
            f"/_composeui/widget/{renderer.widget_id}", data={"event": event, **values}
        )
        return response.text

    files_id = f"{renderer.widget_id}-files"
    assert _find(client.get("/").text, files_id) is None  # nothing lists the server's files
    # roots given, the rows as they were: the page, not drawn again, lacks the list, so the
    # whole table brings it
    view.inputs.show_paths(view.inputs.rows, folders=[1], roots=[root])
    body = post("browse", row="0", cells=_cells(renderer, 0), column="1")
    table = _swapped(body, renderer.widget_id)
    assert any(a.get("id") == files_id for _tag, a in table.descendants)
    assert _listed(body, renderer) == [("browse-folder", "beam"), ("browse-file", "beam.med")]
    post("browse-file", name="beam.med")
    # a page drawn since has it, closed, as for a column's widget
    assert _find(client.get("/").text, files_id) is not None
    # the rows are named alike: only the table's `cell_widget` tells them apart
    body = post("browse", row="1", cells=_cells(renderer, 1), column="1")
    assert _listed(body, renderer) == [("browse-folder", "beam")]
    post("browse-choose")
    assert view.inputs.rows == [["Mesh", str(root / "beam.med")], ["Mesh", str(root)]]


def test_a_table_s_cell_widget_s_uploads_are_kept_while_their_cells_hold_them(
    study_paths: tuple[TestClient, StudyPathsMainView, Path],
) -> None:
    client, view, _root = study_paths
    table = view.inputs
    table.show_paths(table.rows, folders=[])  # two files, uploaded
    table_id = _widget_id(table.renderer)

    for row in ("0", "1"):
        response = client.post(
            f"/_composeui/widget/{table_id}/file",
            data={"row": row, "column": "1", "cells": _cells(table.renderer, int(row))},
            files={"file": (f"mesh{row}.med", b"1", "application/octet-stream")},
        )
        assert response.status_code == 200

    # the second upload dropped no copy a cell holds, though no column declares one
    assert [Path(cells[1]).exists() for cells in table.rows] == [True, True]


def test_a_table_s_file_path_typed_outside_its_server_roots_is_refused(
    study_files: tuple[TestClient, StudyFilesTableMainView, Path],
) -> None:
    client, view, root = study_files
    table = view.inputs
    renderer = table.renderer
    assert isinstance(renderer, WebTableRenderer)
    view.set_language("fr")

    def type_path(text: str) -> None:
        for event in ("start_edit", "edit"):
            data = {"event": event, "row": "0", "column": "1", "text": text}
            data["version"] = _rows_version(renderer)
            client.post(f"/_composeui/widget/{renderer.widget_id}", data=data)

    for text in ("/etc/passwd", str(root / "beam" / ".." / ".."), "a\0b"):
        type_path(text)
        assert table.rows[0] == ["Mesh", ""], text  # the cell keeps its text
    assert view.notification.message == (
        "Impossible de prendre a\0b : il n'est pas dans les dossiers que liste cette colonne."
    )
    inside = str(root / "beam" / "beam.comm")
    type_path(inside)  # any file inside the roots, as typed
    assert table.rows[0] == ["Mesh", inside]
    type_path("")
    assert table.rows[0] == ["Mesh", ""]


def test_a_table_s_server_files_open_only_for_a_cell_the_user_can_edit(
    study_files: tuple[TestClient, StudyFilesTableMainView, Path],
) -> None:
    client, view, _root = study_files
    table = view.inputs
    renderer = table.renderer
    assert isinstance(renderer, WebTableRenderer)

    def post(event: str, **values: str) -> int:
        data = {"event": event, **values}
        response: httpx.Response = client.post(
            f"/_composeui/widget/{renderer.widget_id}", data=data
        )
        return response.status_code

    for row, column in (("0", "0"), ("9", "1"), ("x", "1")):  # no path, no row, no number
        post("browse", row=row, column=column)
    table.editable_columns = []
    post("browse", row="0", cells=_cells(renderer, 0), column="1")
    assert not _shows_files(renderer)
    assert post("browse-close") == 400  # closed: nothing to move in

    table.editable_columns = [1]
    post("browse", row="0", cells=_cells(renderer, 0), column="1")
    assert _shows_files(renderer)
    # its column no longer lists the server's files: it closes, picking nothing
    table.cell_widgets = {1: CellWidget.file_path({"Code_Aster": (".export",)})}
    post("browse-folder", name="beam")
    assert not _shows_files(renderer)
    assert table.rows[0] == ["Mesh", ""]
    table.cell_widgets = {1: CellWidget.file_path(server_roots=(_root,))}
    post("browse", row="0", cells=_cells(renderer, 0), column="1")
    table.is_enabled = False
    assert not _shows_files(renderer)  # nothing to pick in a disabled table


def test_finishing_a_dimension_edit_updates_the_summary_table(
    pipe_main_view: PipeMainView, pipe_client: TestClient
) -> None:
    radius_id = _field_id(pipe_main_view.pages.inputs.pipe_form.main_pipe.radius)
    pipe_client.get("/results")  # built once shown, then left
    summary_id = _widget_id(pipe_main_view.pages.results.summary.renderer)
    pipe_client.get("/inputs")

    pipe_client.post(f"/_composeui/widget/{radius_id}", data={"value": "35", "event": "change"})

    summary = _element(pipe_client.get("/results").text, summary_id)
    assert [tag for tag, _ in summary.descendants].count("th") == 4
    assert "Main Pipe352020" in summary.text  # the main pipe's row, cell after cell


def _rows_with(markup: str, table_id: str, attribute: str) -> list[str | None]:
    """Ids of the swapped table's rows whose `attribute` is true."""
    rows = [attributes for _, attributes in _swapped(markup, table_id).descendants]
    return [row["id"] for row in rows if row.get(attribute) == "true"]


def test_clicking_a_table_row_selects_it_and_swaps_the_table_to_show_it(
    tables: tuple[TestClient, HorizontalMainView],
) -> None:
    client, view = tables
    table = view.tables.narrow
    table_id = _widget_id(table.renderer)
    emitted: list[list[int]] = []
    table.selection_changed.connect(emitted.append)

    def select(row: str) -> Any:
        return client.post(f"/_composeui/widget/{table_id}", data={"event": "select", "row": row})

    body = select("1").text
    assert table.selected_rows == [1]
    assert emitted == [[1]]
    assert _rows_with(body, table_id, "aria-current") == [f"{table_id}-row-1"]

    select("1")  # the selected row again
    assert emitted == [[1]]

    # a row a stale page still shows: the table comes back as it now is
    body = select("7").text
    assert table.selected_rows == [1]
    assert _rows_with(body, table_id, "aria-current") == [f"{table_id}-row-1"]

    table.is_enabled = False
    assert select("2").status_code == 400
    assert table.selected_rows == [1]
    assert emitted == [[1]]


def test_activating_a_table_row_emits_it_leaving_the_selection_to_its_click(
    tables: tuple[TestClient, HorizontalMainView],
) -> None:
    client, view = tables
    table = view.tables.narrow
    table_id = _widget_id(table.renderer)
    activated: list[int] = []
    table.row_activated.connect(activated.append)
    version = _version(client.get("/").text, f"{table_id}-body")

    def activate(row: str) -> Any:
        return client.post(
            f"/_composeui/widget/{table_id}",
            data={"event": "activate_row", "row": row, "version": version},
        )

    activate("2")
    assert activated == [2]
    assert table.selected_rows == []

    # a row a stale page still shows: the table comes back as it now is
    _swapped(activate("7").text, table_id)
    table.is_enabled = False
    assert activate("1").status_code == 400
    assert activated == [2]


def test_a_row_opened_on_a_page_older_than_its_selection_s_new_rows_is_the_row_selected(
    tables: tuple[TestClient, HorizontalMainView],
) -> None:
    client, view = tables
    table = view.tables.narrow
    table_id = _widget_id(table.renderer)
    first = table.rows[0]
    opened: list[list[Any]] = []
    table.row_activated.connect(lambda row: opened.append(table.rows[row]))

    def reverse() -> None:
        table.rows = list(reversed(table.rows))

    table.selection_changed.connect(reverse)

    def click(row: str) -> None:
        """Post a click's select, then its open, as the page drew the rows before the click."""
        version = _version(client.get("/").text, f"{table_id}-body")
        url = f"/_composeui/widget/{table_id}"
        client.post(url, data={"event": "select", "row": row})
        client.post(url, data={"event": "activate_row", "row": row, "version": version})

    click("0")
    assert table.rows[table.selected_rows[0]] == first
    assert opened == [first]

    # selecting several, nothing says which row the click meant, though it selects one
    table.selection_mode = SelectionMode.MULTIPLE
    table.selected_rows = []
    click("0")
    assert len(table.selected_rows) == 1
    assert opened == [first]


@pytest.mark.parametrize("mode", list(SelectionMode))
def test_a_row_clicked_again_before_its_page_shows_it_moved_selects_no_other_row(
    tables: tuple[TestClient, HorizontalMainView], mode: SelectionMode
) -> None:
    client, view = tables
    table = view.tables.narrow
    table.selection_mode = mode
    table_id = _widget_id(table.renderer)
    first = table.rows[0]
    opened: list[list[Any]] = []
    table.row_activated.connect(lambda row: opened.append(table.rows[row]))

    def reverse() -> None:
        table.rows = list(reversed(table.rows))

    table.selection_changed.connect(reverse)
    version = _version(client.get("/").text, f"{table_id}-body")
    # a double click, whose second click posts nothing, then a third click, all before an
    # answer shows the new rows
    for event in ("select", "activate_row", "select"):
        client.post(
            f"/_composeui/widget/{table_id}", data={"event": event, "row": "0", "version": version}
        )

    assert [table.rows[row] for row in table.selected_rows] == [first]
    # selecting several, nothing says which row the double click meant
    assert opened == ([first] if mode is SelectionMode.SINGLE else [])


def test_a_table_s_rows_are_marked_for_tables_js_once_a_click_opens_them(
    tables: tuple[TestClient, HorizontalMainView],
) -> None:
    client, view = tables
    table = view.tables.narrow
    table_id = _widget_id(table.renderer)
    marks = "data-activate-on-click"
    page = client.get("/").text
    assert marks not in _element(page, f"{table_id}-row-0").attributes

    def activate_on_click() -> None:
        table.activates_on_click = True

    # set while a request that changes nothing else is handled: its answer swaps the rows
    table.row_activated.connect(activate_on_click)
    body = client.post(
        f"/_composeui/widget/{table_id}",
        data={"event": "activate_row", "row": "1", "version": _version(page, f"{table_id}-body")},
    ).text
    rows = range(len(table.rows))
    assert all(marks in _element(body, f"{table_id}-row-{row}").attributes for row in rows)


def test_each_click_adds_or_removes_its_row_in_a_table_selecting_several(
    tables: tuple[TestClient, HorizontalMainView],
) -> None:
    client, view = tables
    table = view.tables.narrow
    table.selection_mode = SelectionMode.MULTIPLE
    table_id = _widget_id(table.renderer)
    emitted: list[list[int]] = []
    table.selection_changed.connect(emitted.append)

    def select(row: str) -> str:
        response: httpx.Response = client.post(
            f"/_composeui/widget/{table_id}", data={"event": "select", "row": row}
        )
        return response.text

    page = client.get("/").text
    grid = next(tag for tag in _element(page, table_id).descendants if tag[0] == "table")
    assert grid[1]["role"] == "grid"
    assert grid[1]["aria-multiselectable"] == "true"

    select("2")
    body = select("0")
    assert table.selected_rows == [0, 2]
    assert _rows_with(body, table_id, "aria-selected") == [f"{table_id}-row-{i}" for i in (0, 2)]
    assert _rows_with(body, table_id, "aria-current") == []
    body = select("2")
    assert table.selected_rows == [0]
    assert _rows_with(body, table_id, "aria-selected") == [f"{table_id}-row-0"]
    assert emitted == [[2], [0, 2], [0]]


class _Places(NamedTuple):
    """The editable table's view and its fragment's id, a client, and the edits emitted."""

    client: TestClient
    table: TableView
    table_id: str
    edited: list[tuple[int, int, str, list[str]]]

    def post(self, event: str, row: str, column: str, text: str = "") -> Any:
        data = {"event": event, "row": row, "column": column, "text": text}
        data["version"] = _rows_version(self.table.renderer)
        return self.client.post(f"/_composeui/widget/{self.table_id}", data=data)

    def edit(self, row: str, column: str, text: str) -> str:
        """Edit a cell as the user does, and return the table the edit swaps back."""
        self.post("start_edit", row, column)
        return str(self.post("edit", row, column, text).text)

    def fields(self, markup: str) -> list[dict[str, str | None]]:
        descendants = _swapped(markup, self.table_id).descendants
        return [attributes for tag, attributes in descendants if tag == "input"]

    def texts(self, markup: str) -> list[str]:
        return [_element(markup, f"{self.table_id}-row-{row}").text for row in range(2)]


def _editable_cells(markup: str, table_id: str) -> int:
    descendants = _element(markup, table_id).descendants
    return sum("data-edit" in attributes for _, attributes in descendants)


@pytest.fixture
def places() -> Iterator[_Places]:
    """Serve an app with an editable table, recording each edit with its row as it was."""
    views: list[EditableTableMainView] = []

    class PlacesApp(WebApplication[EditableTableMainView]):
        @override
        def setup_session(self, main_view: EditableTableMainView) -> None:
            views.append(main_view)

    app = PlacesApp(build_main_view=EditableTableMainView)
    with _Browser(app.create_starlette_app()) as client:
        client.get("/")
        (view,) = views
        table = view.places
        edited: list[tuple[int, int, str, list[str]]] = []

        def record(row: int, column: int, text: str) -> None:
            # the row as it was: the edit is applied once the callbacks have run
            edited.append((row, column, text, table.rows[row]))

        table.cell_edited.connect(record)
        yield _Places(client, table, _widget_id(table.renderer), edited)


def test_editing_a_cell_swaps_in_its_field_until_its_text_is_posted(places: _Places) -> None:
    table, table_id = places.table, places.table_id
    applied: list[tuple[int, int, str, list[str]]] = []
    table.cell_edit_applied.connect(
        lambda row, column, text: applied.append((row, column, text, table.rows[row]))
    )
    page = places.client.get("/").text
    # only the notes are editable, the harbour's too though its row is short of it
    assert _editable_cells(page, table_id) == 2

    table.selected_rows = [1]
    (field,) = places.fields(places.post("start_edit", "1", "1").text)
    assert (field["aria-label"], field["value"]) == ("Note", "")
    assert "autofocus" in field
    body = places.post("edit", "1", "1", "Busy").text
    assert table.rows == [["Lake", "Calm"], ["Harbour", "Busy"]]
    assert places.edited == [(1, 1, "Busy", ["Harbour"])]
    # then the row holds the edit
    assert applied == [(1, 1, "Busy", ["Harbour", "Busy"])]
    # the row moved nowhere: it stays selected
    assert table.selected_rows == [1]
    # the cell is text again
    assert places.fields(body) == []
    assert places.texts(body) == ["LakeCalm", "HarbourBusy"]
    # a cell no field is editing takes no text: e.g. leaving the field after Enter
    places.post("edit", "1", "1", "Busy")
    places.post("edit", "0", "1", "Pond")
    assert table.rows == [["Lake", "Calm"], ["Harbour", "Busy"]]
    assert len(places.edited) == 1

    # the place isn't editable, and the row a stale page shows is gone: the table
    # comes back as it now is, no field in it
    for row, column in (("0", "0"), ("7", "1")):
        assert places.fields(places.post("start_edit", row, column).text) == []

    # disabled, the notes are text only, and a stale page's posts are refused
    table.is_enabled = False
    assert _editable_cells(places.client.get("/").text, table_id) == 0
    assert places.post("start_edit", "0", "1").status_code == 400


def test_rows_answering_an_edit_are_shown_its_row_still_selected(places: _Places) -> None:
    table, table_id = places.table, places.table_id

    def answer(row: int, column: int, text: str) -> None:
        if text == "Windy":  # applied, the rows sorted by note: the lake moves last
            rows = replace_cell(table.rows, row, column, text)
            table.rows = sorted(rows, key=lambda cells: cells[1:])
        else:
            raise EditRefusedError

    table.cell_edited.connect(answer)
    table.selected_rows = [0]
    body = places.edit("0", "1", "Windy")
    assert table.rows == [["Harbour"], ["Lake", "Windy"]]
    assert _rows_with(body, table_id, "aria-current") == [f"{table_id}-row-1"]
    assert places.texts(places.edit("1", "1", "Foggy")) == ["Harbour", "LakeWindy"]
    assert len(places.edited) == 2


def test_a_cell_s_field_opens_only_on_the_row_that_the_page_showed(places: _Places) -> None:
    table = places.table

    def opens(**posted: str) -> bool:
        data = {"event": "start_edit", "row": "0", "column": "1", **posted}
        body = places.client.post(f"/_composeui/widget/{places.table_id}", data=data).text
        return len(places.fields(body)) == 1

    seen = {"version": _rows_version(table.renderer), "cells": _cells(table.renderer, 0)}
    table.rows = [["Lake", "Calm"], ["Bay", "Windy"]]  # another row changed, as by a job
    assert opens(**seen)
    table.rows = [["Bay", "Windy"], ["Lake", "Calm"]]
    for posted in (seen, {"version": "", "cells": ""}, {"version": "\u00b2"}, {}):
        assert not opens(**posted), posted


def test_a_refusal_in_an_edit_refuses_it_and_says_why(places: _Places) -> None:
    table = places.table
    rows = table.rows

    def refuse(_row: int, _column: int, _text: str) -> None:
        reason = "too foggy"
        with table.refusing("Can't note it: {error}"):
            raise RefusedError(reason)

    table.cell_edited.connect(refuse)
    body = places.edit("1", "1", "Foggy")

    assert table.rows == rows
    assert "Foggy" not in "".join(places.texts(body))
    assert escape("Can't note it: too foggy") in body


def test_a_record_table_shows_an_edit_as_its_new_record_or_refuses_it() -> None:
    views: list[RoomsMainView] = []

    class RoomsApp(WebApplication[RoomsMainView]):
        @override
        def setup_session(self, main_view: RoomsMainView) -> None:
            views.append(main_view)

    with _Browser(RoomsApp(build_main_view=RoomsMainView).create_starlette_app()) as client:
        client.get("/")
        (view,) = views
        rooms = _Places(client, view.rooms, _widget_id(view.rooms.renderer), [])

        # the new record's cell, not the text as typed
        assert rooms.texts(rooms.edit("1", "1", "21")) == ["Hall18False", "Kitchen21.02True"]
        assert view.rooms.records[1] == Room("Kitchen", 21.0, 2, is_heated=True)
        body = rooms.edit("1", "1", "warm")
        assert rooms.texts(body) == ["Hall18False", "Kitchen21.02True"]
        assert escape('Temperature: "warm" isn\'t a valid value') in body


def test_a_cell_spanning_rows_covers_the_cells_below_it_in_rows_without_a_style() -> None:
    view = _PartsMainView()
    view.render(RendererType.WEB)
    view.parts.rows = [["Bolt", "8 mm", "B-1"], ["Nut", "6 mm", "N-1"], ["Washer", "4 mm", "W-1"]]
    view.parts.cell_styles = {(0, 0): CellStyle(row_span=2)}

    covered = _row_tags(view.parts.renderer, 1)
    below = _row_tags(view.parts.renderer, 2)

    # "Nut" is under "Bolt", which spans its row too
    assert [tag for tag, _attributes in covered] == ["td", "td"]
    assert [tag for tag, _attributes in below] == ["td", "td", "td"]


def test_a_row_short_of_a_widget_s_column_still_shows_the_widget() -> None:
    view = _PartsMainView()
    view.render(RendererType.WEB)
    view.parts.cell_widgets = {2: CellWidget.button("Open")}
    view.parts.rows = [["Bolt", "8 mm"]]

    tags = [tag for tag, _attributes in _row_tags(view.parts.renderer, 0)]

    assert tags.count("td") == 3
    assert "button" in tags


def test_a_table_s_cells_and_headers_look_as_the_view_says() -> None:
    views: list[StyledTablesMainView] = []

    class ResultsApp(WebApplication[StyledTablesMainView]):
        @override
        def setup_session(self, main_view: StyledTablesMainView) -> None:
            views.append(main_view)

    app = ResultsApp(build_main_view=StyledTablesMainView)
    with _Browser(app.create_starlette_app()) as client:
        page = client.get("/").text
        (view,) = views
        table_id = _widget_id(view.points.renderer)

        def cells(row: int) -> list[dict[str, str | None]]:
            element = _element(page, f"{table_id}-row-{row}")
            return [attributes for tag, attributes in element.descendants if tag == "td"]

        # "Coordinates" over its two columns, the others' headers across both rows
        head = _element(page, f"{table_id}-head")
        spans = [
            (attributes.get("colspan"), attributes.get("rowspan"))
            for tag, attributes in head.descendants
            if tag == "th"
        ]
        assert spans == [
            (None, "2"),
            (None, "2"),
            ("2", None),
            (None, "2"),
            (None, None),
            (None, None),
        ]
        assert "Coordinates" in head.text
        # the group's cell covers its two points: the second row has no cell of its own
        assert cells(0)[0].get("rowspan") == "2"
        assert len(cells(1)) == len(cells(0)) - 1
        # NaN on red, its text white; a warning marked, named for screen readers
        assert cells(1)[1]["style"] == "background-color: #dc2626; color: #ffffff"
        assert any(
            attributes.get("role") == "img" and attributes.get("aria-label") == "Warning"
            for _, attributes in _element(page, f"{table_id}-row-2").descendants
        )
        # a text on one line, cut with "…" past its column's width; a check box never cut
        assert {"max-w-80", "truncate"} <= set(str(cells(0)[1].get("class")).split())
        assert "truncate" not in str(cells(0)[4].get("class")).split()
        # a disabled cell is grayed and never edited: no field, its box disabled
        assert "opacity-50" in str(cells(1)[0].get("class")).split()
        assert "data-edit" not in cells(1)[0]
        assert "disabled" in _element(page, f"{table_id}-cell-1-4").attributes

        def post(event: str, **values: str) -> str:
            return str(
                client.post(f"/_composeui/widget/{table_id}", data={"event": event, **values}).text
            )

        version = _rows_version(view.points.renderer)
        body = post("start_edit", row="1", column="1", version=version)
        assert _find(body, f"{table_id}-cell-1-1") is None
        post("check", row="1", cells=_cells(view.points.renderer, 1), column="4", checked="on")
        assert view.points.rows[1][4] == "False"

        # the key/value table's keys head its rows
        numbers = _element(page, _widget_id(view.numbers.renderer))
        assert [
            attributes.get("scope") for tag, attributes in numbers.descendants if tag == "th"
        ] == [None, "row", "row"]
        assert "Number of calls" in numbers.text

        # a run's state named for screen readers before its text; the running one turns,
        # unless the user asks for less motion
        runs = _element(page, _widget_id(view.runs.renderer))
        marks = {
            attributes.get("aria-label"): set(str(attributes.get("class")).split())
            for _, attributes in runs.descendants
            if attributes.get("role") == "img"
        }
        assert set(marks) == {"Running", "Queued"}
        assert "motion-safe:animate-spin" in marks["Running"]
        assert "motion-safe:animate-spin" not in marks["Queued"]
        assert "Since 10:02" in runs.text
        # each state in a badge of its role's color, the neutral one in the text's color
        badges = [
            set(str(attributes.get("class")).split())
            for _, attributes in runs.descendants
            if "badge" in str(attributes.get("class")).split()
        ]
        assert badges == [
            {"badge", "badge-sm", "cui-cell-badge", "badge-info"},
            {"badge", "badge-sm", "cui-cell-badge"},
        ]
        # a check box shows no badge
        assert not any(
            "badge" in str(attributes.get("class"))
            for _, attributes in _element(page, f"{table_id}-row-0").descendants
        )


class _StyledApp(WebApplication[StyledTablesMainView]):
    """The styled tables, each session's main view kept in `views`."""

    def __init__(self) -> None:
        super().__init__(build_main_view=StyledTablesMainView)
        self.views: list[StyledTablesMainView] = []

    @override
    def setup_session(self, main_view: StyledTablesMainView) -> None:
        self.views.append(main_view)


def test_a_short_row_shows_its_styled_cell_past_its_end_wherever_the_sort_puts_it() -> None:
    app = _StyledApp()
    with _Browser(app.create_starlette_app()) as client:
        client.get("/")
        (view,) = app.views
        runs = view.runs
        runs.rows = [["Mesh", "Done"], ["Load"]]
        runs.cell_styles = {(1, 1): CellStyle(background="#dc2626")}
        runs.sortable_columns = [0]
        # the short row shown first: its style is at another position than its row
        runs.sort_column = 0
        page = client.get("/").text
        table_id = _widget_id(runs.renderer)
        assert runs.shown_rows == [1, 0]
        cells = [
            attributes
            for tag, attributes in _element(page, f"{table_id}-row-1").descendants
            if tag == "td"
        ]
        assert len(cells) == 2
        assert cells[1]["style"] == "background-color: #dc2626; color: #ffffff"


def test_a_table_styled_on_every_row_renders_in_a_time_that_grows_with_its_rows() -> None:
    app = _StyledApp()
    starlette_app = app.create_starlette_app()
    with contextlib.ExitStack() as stack:

        def render(size: int) -> Callable[[], object]:
            # a session each: each size its own table
            client = stack.enter_context(_Browser(starlette_app))
            client.get("/")
            runs = app.views[-1].runs
            runs.rows = [[f"Run {row}", "Done"] for row in range(size)]
            runs.cell_styles = {(row, 1): CellStyle(background="#dc2626") for row in range(size)}
            table_id = _widget_id(runs.renderer)

            def get() -> None:
                page = client.get("/").text
                assert f"{table_id}-row-{size - 1}" in page

            return get

        # at 16 times the rows, work that grows with them takes about 14 times longer, each row
        # searching all the styles for its own about 64 times
        assert growth(render, 500, factor=16) < 30


def test_an_error_of_the_app_as_a_header_s_box_checks_the_rows_isn_t_taken_for_a_refusal() -> None:
    main_view = CellWidgetsMainView()
    table = main_view.variables

    @table.cell_edited.connect
    def fail(*_edit: object) -> None:
        msg = "a bug of the app"
        raise TypeError(msg)

    app = WebApplication(build_main_view=lambda: main_view).create_starlette_app()
    with _Browser(app) as client:
        client.get("/")
        url = f"/_composeui/widget/{_widget_id(table.renderer)}"
        with pytest.raises(TypeError, match="a bug of the app"):
            client.post(url, data={"event": "check_all", "column": "0"})


def test_a_table_s_cell_widgets_post_their_edits_and_clicks() -> None:
    views: list[CellWidgetsMainView] = []

    class VariablesApp(WebApplication[CellWidgetsMainView]):
        @override
        def setup_session(self, main_view: CellWidgetsMainView) -> None:
            views.append(main_view)

    app = VariablesApp(build_main_view=CellWidgetsMainView)
    with _Browser(app.create_starlette_app()) as client:
        page = client.get("/").text
        (view,) = views
        table = view.variables
        table_id = _widget_id(table.renderer)
        events: list[tuple[int, ...] | tuple[int, int, str]] = []
        table.cell_edited.connect(lambda row, column, text: events.append((row, column, text)))
        table.cell_clicked.connect(lambda row, column: events.append((row, column)))
        applied: list[tuple[int, int, str]] = []
        table.cell_edit_applied.connect(
            lambda row, column, _text: applied.append((row, column, table.rows[row][column]))
        )

        def post(event: str, **values: str) -> str:
            return str(
                client.post(f"/_composeui/widget/{table_id}", data={"event": event, **values}).text
            )

        keep, role = _element(page, f"{table_id}-cell-1-0"), _element(page, f"{table_id}-cell-0-2")
        assert (keep.attributes["aria-label"], "checked" in keep.attributes) == ("Keep", False)
        assert role.tag == "select"
        assert [attributes.get("value") for _, attributes in role.descendants] == [
            "Input",
            "Output",
        ]
        assert "data-indeterminate" in _element(page, f"{table_id}-check-all-0").attributes

        # a check box's change: the check-all box follows, and its row alone, with its new
        # cells, not the body nor another row
        body = post("check", row="1", cells=_cells(table.renderer, 1), column="0", checked="on")
        assert applied == [(1, 0, "True")]
        _swapped(body, f"{table_id}-head")
        assert "checked" in _element(body, f"{table_id}-check-all-0").attributes
        _swapped(body, f"{table_id}-row-1")
        assert "checked" in _element(body, f"{table_id}-cell-1-0").attributes
        assert _find(body, f"{table_id}-body") is None
        assert _find(body, f"{table_id}-row-0") is None
        # the header's box unchecks every row: the rows come back, not the box
        post("select", row="1")
        body = post("check_all", column="0")
        assert [row[0] for row in table.rows] == ["False", "False"]
        assert "checked" not in _element(body, f"{table_id}-cell-0-0").attributes
        assert _find(body, f"{table_id}-check-all-0") is None
        assert table.selected_rows == [1]
        # a page still showing the box unchecked, the app having checked every row since
        table.rows = [["True", *row[1:]] for row in table.rows]
        post("check_all", column="0", checked="on")  # checks them, as the page showed
        assert [row[0] for row in table.rows] == ["True", "True"]
        post("pick", row="0", cells=_cells(table.renderer, 0), column="2", text="Output")
        assert table.rows[0][2] == "Output"

        # a button and a link post their clicks, the button named by its column
        button = _element(page, f"{table_id}-cell-1-3")
        assert button.attributes["aria-label"] == "Distribution: \u2026"
        assert _element(page, f"{table_id}-cell-0-4").text == "doc"
        post("click_cell", row="1", cells=_cells(table.renderer, 1), column="3")
        post("click_cell", row="0", cells=_cells(table.renderer, 0), column="4")
        # a stale page's posts: text typed in a check box, a role no longer editable, a
        # click on a text cell
        for event in ("start_edit", "edit"):
            post(event, row="0", column="0", text="maybe", version=_rows_version(table.renderer))
        table.editable_columns = [0]
        post("pick", row="1", cells=_cells(table.renderer, 1), column="2", text="Input")
        post("click_cell", row="0", cells=_cells(table.renderer, 0), column="1")
        assert table.rows[1][2] == "Output"
        assert "disabled" in _element(client.get("/").text, f"{table_id}-cell-1-2").attributes
        assert events == [
            (1, 0, "True"),
            (0, 0, "False"),
            (1, 0, "False"),
            (0, 2, "Output"),
            (1, 3),
            (0, 4),
        ]


def test_a_check_that_moves_its_row_brings_the_rows_back_in_their_order() -> None:
    views: list[CellWidgetsMainView] = []

    class VariablesApp(WebApplication[CellWidgetsMainView]):
        @override
        def setup_session(self, main_view: CellWidgetsMainView) -> None:
            main_view.variables.sortable_columns = [0]
            main_view.variables.sort_column = 0  # "True" after "false": Length after Stress
            views.append(main_view)

    with _Browser(
        VariablesApp(build_main_view=CellWidgetsMainView).create_starlette_app()
    ) as client:
        client.get("/")
        (view,) = views
        table = view.variables
        table_id = _widget_id(table.renderer)
        assert table.shown_rows == [1, 0]
        answer = client.post(
            f"/_composeui/widget/{table_id}",
            data={"event": "check", "row": "0", "column": "0", "cells": _cells(table.renderer, 0)},
        ).text
        # unchecked, Length sorts first: the body comes back, the row not again by itself
        assert table.shown_rows == [0, 1]
        _swapped(answer, f"{table_id}-body")
        assert answer.count(f'id="{table_id}-row-0"') == 1
        # a choice in the other row next: that row alone, not again the one the body drew
        answer = client.post(
            f"/_composeui/widget/{table_id}",
            data={
                "event": "pick",
                "row": "1",
                "column": "2",
                "cells": _cells(table.renderer, 1),
                "text": "Input",
            },
        ).text
        assert table.rows[1][2] == "Input"
        _swapped(answer, f"{table_id}-row-1")
        assert f'id="{table_id}-row-0"' not in answer


def test_a_table_s_file_path_is_uploaded_or_typed_its_copy_kept_while_a_cell_holds_it() -> None:
    views: list[DataFilesTableMainView] = []

    class InputsApp(WebApplication[DataFilesTableMainView]):
        @override
        def setup_session(self, main_view: DataFilesTableMainView) -> None:
            main_view.status_bar.timeout = 0
            views.append(main_view)

    app = InputsApp(build_main_view=DataFilesTableMainView)
    with _Browser(app.create_starlette_app()) as client:
        page = client.get("/").text
        (view,) = views
        table = view.inputs
        table_id = _widget_id(table.renderer)
        edits: list[tuple[int, int, str]] = []
        table.cell_edited.connect(lambda row, column, text: edits.append((row, column, text)))

        def upload(row: str, name: str) -> str:
            response = client.post(
                f"/_composeui/widget/{table_id}/file",
                data={"row": row, "column": "1", "cells": _cells(table.renderer, int(row))},
                files={"file": (name, b"1,2", "text/csv")},
            )
            assert response.status_code == 200
            return str(response.text)

        cell = _element(page, f"{table_id}-cell-0-1")
        assert cell.attributes["aria-label"] == "File: Choose a file"
        (picker,) = [
            a for tag, a in _element(page, f"{table_id}-row-0").descendants if tag == "input"
        ]
        assert (picker["type"], picker["accept"]) == ("file", ".csv")
        assert picker["hx-post"] == f"/_composeui/widget/{table_id}/file"
        assert json.loads(picker["hx-vals"] or "") == {
            "row": 0,
            "column": 1,
            "cells": _cells(table.renderer, 0),
        }

        # the cell shows the copy's path once swapped back
        body = upload("0", "flows.csv")
        flows = Path(table.rows[0][1])
        assert (flows.name, flows.read_bytes()) == ("flows.csv", b"1,2")
        _swapped(body, table_id)
        assert str(flows) in _element(body, f"{table_id}-row-0").text
        # each cell keeps its copy, a copy no cell holds is gone at the next upload
        upload("1", "levels.csv")
        levels = Path(table.rows[1][1])
        upload("0", "flows.csv")
        assert (flows.exists(), levels.exists()) == (True, True)
        upload("1", "levels.csv")
        assert (flows.exists(), levels.exists(), Path(table.rows[1][1]).exists()) == (
            False,
            True,
            True,
        )
        # another type is refused
        body = upload("0", "notes.md")
        status = _swapped(body, _widget_id(view.notification.renderer))
        assert status.text == "Can't open 'notes.md': expected a .csv file."
        # or the path is typed
        client.post(
            f"/_composeui/widget/{table_id}",
            data={
                "event": "start_edit",
                "row": "1",
                "column": "1",
                "version": _rows_version(table.renderer),
            },
        )
        client.post(
            f"/_composeui/widget/{table_id}",
            data={"event": "edit", "row": "1", "column": "1", "text": "/data/levels.csv"},
        )
        assert table.rows[1][1] == "/data/levels.csv"
        # a stale page's upload, to a table disabled or a column no longer editable: the
        # table as it now is
        table.is_enabled = False
        _swapped(upload("0", "flows.csv"), table_id)
        table.is_enabled = True
        table.editable_columns = []
        body = upload("0", "flows.csv")
        _swapped(body, table_id)
        assert "disabled" in _element(client.get("/").text, f"{table_id}-cell-0-1").attributes
        assert [edit[:2] for edit in edits] == [(0, 1), (1, 1), (0, 1), (1, 1), (1, 1)]


def _file_cells(table: TableView) -> None:
    """Make `table` a row whose second cell takes a CSV file's path, uploaded."""
    table.headers = ["Input", "File"]
    table.rows = [["Data", ""]]
    table.editable_columns = [1]
    table.cell_widgets = {1: CellWidget.file_path({"CSV": (".csv",)})}


@define_view
class _TwoInputsMainView(MainView):
    app_title = "Inputs"
    extension = ".inputs"

    flows: TableView = child(TableView)
    levels: TableView = child(TableView)

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        _file_cells(self.flows)
        _file_cells(self.levels)


@define_view
class _SwappedInputsMainView(MainView):
    """`_TwoInputsMainView` once its code changed: its tables' fields swapped."""

    app_title = "Inputs"
    extension = ".inputs"

    levels: TableView = child(TableView)
    flows: TableView = child(TableView)

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        _file_cells(self.flows)
        _file_cells(self.levels)


def test_a_cell_s_upload_leaves_the_folders_of_the_session_before_a_reload(
    tmp_path: Path,
) -> None:
    """A ``--reload`` after the code changed: a table can take another's id, and its folder.

    The folder holds the other table's file, which the other table still shows.
    """
    before = WebSession(_TwoInputsMainView())
    assert isinstance(before.main_view, _TwoInputsMainView)
    _pick_cell_file(before, before.main_view.levels, 0, "levels.csv", b"1,2")
    levels = Path(before.main_view.levels.rows[0][1])
    levels_id = _widget_id(before.main_view.levels.renderer)
    before.save_to(tmp_path)
    before.suspend()
    after = WebSession(_SwappedInputsMainView())
    after.open_saved(tmp_path)
    assert isinstance(after.main_view, _SwappedInputsMainView)
    assert _widget_id(after.main_view.flows.renderer) == levels_id

    # the second one removes the folders that no cell holds
    for content in (b"3,4", b"5,6"):
        _pick_cell_file(after, after.main_view.flows, 0, "flows.csv", content)

    assert after.main_view.levels.rows[0][1] == str(levels)
    assert levels.read_bytes() == b"1,2"
    after.close()


def test_a_table_s_file_path_upload_stays_in_the_app_s_folder_under_a_free_name(
    tmp_path: Path,
) -> None:
    main_view = DataFilesTableMainView()
    table = main_view.inputs
    table.cell_widgets = {
        1: CellWidget.file_path({"CSV": (".csv",)}, base_folder=tmp_path, upload_folder=tmp_path)
    }
    session = WebSession(main_view)
    edits: list[str] = []
    table.cell_edited.connect(lambda _row, _column, text: edits.append(text))
    (tmp_path / "flows.csv").write_bytes(b"theirs")
    _pick_cell_file(session, table, 0, "flows.csv", b"1,2")
    # a name taken gets a number: the file that has it stays as it was
    assert (edits, table.rows[0][1]) == (["flows-1.csv"], "flows-1.csv")
    assert (tmp_path / "flows.csv").read_bytes() == b"theirs"
    assert (tmp_path / "flows-1.csv").read_bytes() == b"1,2"
    # a name that a cell holds is taken, even once its file is gone: the edit says the file
    # changed
    (tmp_path / "flows-1.csv").unlink()
    _pick_cell_file(session, table, 0, "flows.csv", b"3")
    assert (edits[-1], (tmp_path / "flows-2.csv").read_bytes()) == ("flows-2.csv", b"3")
    # the app's file: neither a cell letting it go, the next upload, nor the session's end
    # removes it
    table.rows = [["Flows", ""], ["Levels", ""]]
    _pick_cell_file(session, table, 1, "levels.csv", b"4")
    session.close()
    assert sorted(path.name for path in tmp_path.iterdir()) == [
        "flows-2.csv",
        "flows.csv",
        "levels.csv",
    ]


def test_a_table_s_upload_that_no_cell_takes_leaves_nothing_in_the_app_s_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    main_view = DataFilesTableMainView()
    main_view.status_bar.timeout = 0
    table = main_view.inputs
    folder = tmp_path / "inputs"
    # the row's kind's widget takes the folder of `path_by`
    editors = {"Flows": CellWidget.file_path({"CSV": (".csv",)})}
    table.cell_widgets = {1: CellWidget.path_by(0, editors, upload_folder=folder)}
    session = WebSession(main_view)
    # a folder that can't take the file: the cell keeps its text, the status bar says why
    result = _pick_cell_file(session, table, 0, "flows.csv", b"1,2")
    assert result is not None
    status = _swapped(result[0], _widget_id(main_view.notification.renderer))
    assert status.text == "Can't open 'flows.csv': no such file or directory."
    assert (table.rows[0][1], folder.exists()) == ("", False)

    folder.mkdir()
    # a disk full as the file is written: neither its name nor a part of it stays
    with monkeypatch.context() as patch:

        def fill_the_disk(_partial: Path, _path: Path) -> None:
            raise OSError(errno.ENOSPC, "No space left on device")

        patch.setattr("composeui.webcore.session._publish", fill_the_disk)
        result = _pick_cell_file(session, table, 0, "flows.csv", b"1,2")
    assert result is not None
    status = _swapped(result[0], _widget_id(main_view.notification.renderer))
    assert status.text == "Can't open 'flows.csv': no space left on device."
    assert (table.rows[0][1], list(folder.iterdir())) == ("", [])

    def refuse(_row: int, _column: int, _text: str) -> None:
        raise EditRefusedError

    table.cell_edited.connect(refuse)
    _pick_cell_file(session, table, 0, "flows.csv", b"1,2")
    assert (table.rows[0][1], list(folder.iterdir())) == ("", [])


class _SortedRooms(NamedTuple):
    """The sortable, filterable table's view and its fragment's id, and a client."""

    client: TestClient
    view: SortedRoomsMainView
    table_id: str

    def post(self, event: str, **values: str) -> str:
        data = {"event": event, **values}
        response = self.client.post(f"/_composeui/widget/{self.table_id}", data=data)
        assert response.status_code == 200
        return str(response.text)

    def shown(self, markup: str) -> list[str | None]:
        """Get the ids of the rows the swapped body shows, in order."""
        body = _swapped(markup, f"{self.table_id}-body")
        return [attributes.get("id") for tag, attributes in body.descendants if tag == "tr"]

    def row_ids(self, *rows: int) -> list[str | None]:
        return [f"{self.table_id}-row-{row}" for row in rows]


@pytest.fixture
def sorted_rooms() -> Iterator[_SortedRooms]:
    views: list[SortedRoomsMainView] = []

    class SortedRoomsApp(WebApplication[SortedRoomsMainView]):
        @override
        def setup_session(self, main_view: SortedRoomsMainView) -> None:
            views.append(main_view)

    app = SortedRoomsApp(build_main_view=SortedRoomsMainView)
    with _Browser(app.create_starlette_app()) as client:
        client.get("/")
        (view,) = views
        yield _SortedRooms(client, view, _widget_id(view.rooms.renderer))


def test_a_sortable_header_posts_its_sort_swapping_only_the_headers_and_the_body(
    sorted_rooms: _SortedRooms,
) -> None:
    table_id = sorted_rooms.table_id

    def sort_state(markup: str) -> list[str | None]:
        head = _swapped(markup, f"{table_id}-head")
        return [attributes.get("aria-sort") for tag, attributes in head.descendants if tag == "th"]

    body = sorted_rooms.post("sort", column="2")  # the occupants
    assert sort_state(body) == ["none", "none", "ascending", "none"]
    # each row keeps its id from its index in the rows, the empty cell last
    assert sorted_rooms.shown(body) == sorted_rooms.row_ids(2, 3, 1, 0)
    # the table isn't swapped whole: its search field stays as the user left it
    assert _find(body, table_id) is None
    assert _find(body, f"{table_id}-search") is None
    body = sorted_rooms.post("sort", column="2")
    assert sort_state(body)[2] == "descending"
    body = sorted_rooms.post("sort", column="2")
    assert sort_state(body)[2] == "none"
    assert sorted_rooms.shown(body) == sorted_rooms.row_ids(0, 1, 2, 3)

    # a table sorting and filtering by no column: plain headers, no bar
    page = sorted_rooms.client.get("/").text
    notes_id = _widget_id(sorted_rooms.view.notes.renderer)
    notes = _element(page, notes_id)
    assert not any(tag == "button" for tag, _ in notes.descendants)
    assert "hidden" in _element(page, f"{notes_id}-bar").attributes
    assert _element(page, f"{table_id}-bar").attributes["role"] == "search"


def test_a_sort_that_answers_a_search_swaps_the_headers_too(sorted_rooms: _SortedRooms) -> None:
    table = sorted_rooms.view.rooms
    table.selected_rows = [0]
    table.selection_changed.connect(lambda: table.sort_by(2))
    sorted_rooms.client.get("/")  # the page shows the selection

    body = sorted_rooms.post("search", search="ROOM")  # hides the row selected

    head = _swapped(body, f"{sorted_rooms.table_id}-head")
    states = [attributes.get("aria-sort") for tag, attributes in head.descendants if tag == "th"]
    assert states == ["none", "none", "ascending", "none"]


def test_the_search_swaps_the_body_and_the_count_never_its_field(
    sorted_rooms: _SortedRooms,
) -> None:
    table_id = sorted_rooms.table_id
    body = sorted_rooms.post("search", search="ROOM")
    assert sorted_rooms.shown(body) == sorted_rooms.row_ids(3)
    count = _swapped(body, f"{table_id}-count")
    assert (count.text, count.attributes["aria-live"]) == ("1 of 4", "polite")
    assert _find(body, f"{table_id}-search") is None

    body = sorted_rooms.post("search", search="nowhere")
    (no_match,) = [
        attributes
        for tag, attributes in _swapped(body, f"{table_id}-body").descendants
        if tag == "td"
    ]
    assert no_match["colspan"] == "4"
    assert "No rows match the filters" in body


def test_the_filter_editor_is_the_page_s_own_until_its_columns_change_or_it_opens_again(
    sorted_rooms: _SortedRooms,
) -> None:
    rooms = sorted_rooms.view.rooms

    def form_key(body: str) -> str | None:
        """Get what tells the page that it may keep the form that the user fills in."""
        return _element(body, f"{sorted_rooms.table_id}-editor").attributes["data-filter-editor"]

    key = form_key(sorted_rooms.post("open_editor", column="1"))
    sorted_rooms.post("add_filter", column="1", value="warm")  # refused, its message alone swapped
    rooms.records = rooms.records[:2]
    assert form_key(sorted_rooms.client.get("/").text) == key

    # another type of column under the same header, which other values filter
    name, temperature = rooms.columns[:2]
    rooms.columns = [name, attrs.evolve(name, header=temperature.header)]
    assert form_key(sorted_rooms.client.get("/").text) != key
    opened = form_key(sorted_rooms.post("open_editor", column="1"))
    assert form_key(sorted_rooms.post("open_editor", column="1")) != opened


def test_the_search_s_clear_button_shows_while_the_search_holds_text(
    sorted_rooms: _SortedRooms,
) -> None:
    def clear_button() -> dict[str, str | None]:
        bar = _element(sorted_rooms.client.get("/").text, f"{sorted_rooms.table_id}-bar")
        (button,) = [
            attributes
            for tag, attributes in bar.descendants
            if tag == "button" and attributes.get("aria-label") == "Clear the search"
        ]
        return button

    assert "hidden" in clear_button()
    sorted_rooms.view.rooms.search = "kit"  # e.g. set by the app
    assert "hidden" not in clear_button()


def test_a_table_sorted_without_a_filter_bar_swaps_no_count(
    sorted_rooms: _SortedRooms,
) -> None:
    # the bar is hidden, without a count: htmx would find no element to swap one into
    notes = sorted_rooms.view.notes
    notes.sortable_columns = [0]
    sorted_rooms.client.get("/")  # the page draws its headers sortable
    notes_id = _widget_id(notes.renderer)
    response = sorted_rooms.client.post(
        f"/_composeui/widget/{notes_id}", data={"event": "sort", "column": "0"}
    )
    assert response.status_code == 200
    body = _swapped(response.text, f"{notes_id}-body").text
    assert body.index("Busy") < body.index("Calm")
    assert _find(response.text, f"{notes_id}-count") is None


def test_the_filter_editor_adds_a_filter_as_a_chip_or_says_why_it_can_t(
    sorted_rooms: _SortedRooms,
) -> None:
    table, table_id = sorted_rooms.view.rooms, sorted_rooms.table_id
    value_id = f"{table_id}-value"

    body = sorted_rooms.post("open_editor")
    _swapped(body, f"{table_id}-bar")
    field = _element(body, value_id)
    assert "autofocus" in field.attributes
    assert field.attributes["aria-describedby"] == f"{value_id}-error"

    # a value that doesn't parse: only its message is swapped in, the field left alone
    body = sorted_rooms.post("add_filter", column="1", value="warm")
    error = _swapped(body, f"{value_id}-error")
    assert (error.text, error.attributes["data-log"]) == ('"warm" isn\'t a number', "error")
    assert "hidden" not in error.attributes
    assert _find(body, value_id) is None
    assert table.filters == {}

    body = sorted_rooms.post("add_filter", column="1", value=">=20")
    assert table.filters == {1: ">=20"}
    assert sorted_rooms.shown(body) == sorted_rooms.row_ids(1, 3)
    bar = _swapped(body, f"{table_id}-bar")
    # the editor closed, the filter's chip taking the focus: it edits the filter
    assert _find(body, value_id) is None
    chip = _element(body, f"{table_id}-chip-1")
    assert chip.text == "Temperature: >=20"
    assert chip.attributes["title"] == "Edit the filter on Temperature"
    assert "autofocus" in chip.attributes
    assert "autofocus" not in _element(body, f"{table_id}-add-filter").attributes
    labels = [attributes.get("aria-label") for tag, attributes in bar.descendants]
    assert "Remove the filter on Temperature" in labels

    # its chip opens the editor on it; a second filter on its column replaces it
    body = sorted_rooms.post("open_editor", column="1")
    assert _element(body, value_id).attributes["value"] == ">=20"
    sorted_rooms.post("add_filter", column="1", value=">=21")
    sorted_rooms.post("open_editor")
    sorted_rooms.post("add_filter", column="3", value="true")
    assert table.filters == {1: ">=21", 3: "true"}
    sorted_rooms.post("remove_filter", column="1")
    assert table.filters == {3: "true"}
    sorted_rooms.post("open_editor")
    body = sorted_rooms.post("close_editor")
    assert _find(body, value_id) is None
    sorted_rooms.post("clear_filters")
    assert table.filters == {}

    # disabled, the table refuses a stale page's posts
    table.is_enabled = False
    response = sorted_rooms.client.post(
        f"/_composeui/widget/{table_id}", data={"event": "sort", "column": "0"}
    )
    assert response.status_code == 400


def test_the_filter_editor_s_toggle_makes_the_value_a_regular_expression(
    sorted_rooms: _SortedRooms,
) -> None:
    table, table_id = sorted_rooms.view.rooms, sorted_rooms.table_id

    def toggle(markup: str) -> tuple[dict[str, str | None], dict[str, str | None]]:
        """Get the toggle's label and its checkbox."""
        tags = _element(markup, f"{table_id}-editor").descendants
        label = next(attributes for tag, attributes in tags if "data-filter-pattern" in attributes)
        box = next(attributes for tag, attributes in tags if attributes.get("name") == "pattern")
        return label, box

    label, box = toggle(sorted_rooms.post("open_editor"))  # the first column, text
    assert "hidden" not in label
    assert (box["type"], box["aria-label"]) == ("checkbox", "Regular expression")
    # a number column takes comparisons: the page hides the toggle for it
    label, _ = toggle(sorted_rooms.post("open_editor", column="1"))
    assert "hidden" in label

    body = sorted_rooms.post("add_filter", column="0", value="^(hall|attic)$", pattern="1")
    assert table.filters == {0: "/^(hall|attic)$/"}
    assert sorted_rooms.shown(body) == sorted_rooms.row_ids(0, 2)
    assert _element(body, f"{table_id}-chip-0").text == "Room matches ^(hall|attic)$"
    # reopened: the toggle on, the pattern as typed
    body = sorted_rooms.post("open_editor", column="0")
    _, box = toggle(body)
    assert "checked" in box
    assert _element(body, f"{table_id}-value").attributes["value"] == "^(hall|attic)$"
    # a pattern that doesn't compile is refused, saying why; a number column takes none
    body = sorted_rooms.post("add_filter", column="0", value="(hall", pattern="1")
    assert _swapped(body, f"{table_id}-value-error").text == (
        '"(hall" isn\'t a valid regular expression'
    )
    sorted_rooms.post("add_filter", column="1", value=">=20", pattern="1")
    assert table.filters == {0: "/^(hall|attic)$/", 1: ">=20"}


def test_a_post_can_t_filter_by_a_regular_expression_when_they_are_turned_off(
    monkeypatch: pytest.MonkeyPatch, sorted_rooms: _SortedRooms
) -> None:
    monkeypatch.setenv("COMPOSEUI_FILTER_PATTERNS", "off")
    table, table_id = sorted_rooms.view.rooms, sorted_rooms.table_id

    tags = _element(sorted_rooms.post("open_editor"), f"{table_id}-editor").descendants
    assert any("data-filter-pattern" in tag and "hidden" in tag for _, tag in tags)
    # slashes typed or posted are refused; the toggle's field makes no pattern of the text
    body = sorted_rooms.post("add_filter", column="0", value="/(a+)+$/")
    assert _swapped(body, f"{table_id}-value-error").text == (
        "This app doesn't accept regular expressions"
    )
    assert table.filters == {}
    # the bar drawn again keeps the text as typed: its slashes aren't dropped
    table.filters = {1: ">=20"}
    body = sorted_rooms.post("remove_filter", column="1")
    assert _element(body, f"{table_id}-value").attributes["value"] == "/(a+)+$/"
    table.filters = {}
    sorted_rooms.post("add_filter", column="0", value="(a+)+$", pattern="1")
    assert table.filters == {0: "(a+)+$"}


def test_a_row_that_the_filters_hide_is_not_selected_by_a_stale_page(
    sorted_rooms: _SortedRooms,
) -> None:
    table = sorted_rooms.view.rooms
    table.filters = {3: "true"}
    emitted: list[list[int]] = []
    table.selection_changed.connect(emitted.append)
    sorted_rooms.post("select", row="3")

    sorted_rooms.post("select", row="0")

    assert (table.selected_rows, emitted) == ([3], [[3]])


@pytest.fixture
def million_views() -> list[MillionRowsMainView]:
    """Each session's main view, kept by `million_client`'s app."""
    return []


@pytest.fixture
def million_client(million_views: list[MillionRowsMainView]) -> Iterator[TestClient]:
    class MillionApp(WebApplication[MillionRowsMainView]):
        def __init__(self) -> None:
            super().__init__(build_main_view=MillionRowsMainView)

        @override
        def setup_session(self, main_view: MillionRowsMainView) -> None:
            million_views.append(main_view)

    with _Browser(MillionApp().create_starlette_app()) as client:
        yield client


def _version(markup: str, body_id: str) -> str:
    """Get the version of the rows that the `<tbody>` of `body_id` shows, as the page posts it."""
    version = _element(markup, body_id).attributes["data-version"]
    assert version is not None
    return version


def _window(markup: str, table_id: str) -> list[dict[str, str | None]]:
    """Get the rows a large table drew, from its `<tbody>`: no filler."""
    body = _element(markup, f"{table_id}-rows")
    return [attributes for tag, attributes in body.descendants if "data-window-row" in attributes]


def test_a_large_table_draws_the_rows_around_the_view_as_it_scrolls(
    million_views: list[MillionRowsMainView], million_client: TestClient
) -> None:
    page = million_client.get("/").text
    (main_view,) = million_views
    table_id = _widget_id(main_view.table.renderer)
    source = main_view.table.source
    assert isinstance(source, MillionSource)
    frame = _element(page, f"{table_id}-frame")
    # a million rows, 400,000 rows' height: a filler's row height stands for 2.5 rows
    assert dict(frame.descendants)["table"].get("aria-rowcount") == "1000001"
    rows = _window(page, table_id)
    assert [row.get("aria-rowindex") for row in (rows[0], rows[-1])] == ["2", "101"]

    def scroll(start: str, offset: str = "") -> str:
        response: httpx.Response = million_client.post(
            f"/_composeui/widget/{table_id}",
            data={"event": "scroll", "start": start, "offset": offset},
        )
        assert response.status_code == 200
        return response.text

    def fillers(scrolled: str) -> list[str | None]:
        return [
            attributes.get("style")
            for tag, attributes in _element(scrolled, f"{table_id}-rows").descendants
            if attributes.get("aria-hidden") == "true"
        ]

    scrolled = scroll("500000")
    assert _find(scrolled, f"{table_id}-frame") is None  # the scroll position stays
    rows = _window(scrolled, table_id)
    # from a fifth of the window above the first row shown
    assert [row.get("aria-rowindex") for row in (rows[0], rows[-1])] == ["499982", "500081"]
    assert fillers(scrolled) == [
        "height: calc(2.25rem * 199992.000)",
        "height: calc(2.25rem * 199968.000)",
    ]
    assert '<td class="max-w-80 truncate">1000000</td>' in scrolled
    assert scroll("500000") == ""  # drawn already
    assert scroll("first") == ""
    assert len(source.read) <= 3 * SOURCE_TABLE_WINDOW
    # the row scrolled to stays where it was: 20 rows of the window above it, the filler
    # above them up to it, the frame's height kept
    scrolled = scroll("600000", offset="240100.5")
    assert _window(scrolled, table_id)[0].get("aria-rowindex") == "599982"
    assert fillers(scrolled) == [
        "height: calc(2.25rem * 240080.500)",
        "height: calc(2.25rem * 159879.500)",
    ]

    # disabled: the rows scrolled to still show, but none is selected
    main_view.table.is_enabled = False
    response = million_client.post(
        f"/_composeui/widget/{table_id}", data={"event": "scroll", "start": "0"}
    )
    assert _window(response.text, table_id)[0].get("aria-rowindex") == "2"
    selected = million_client.post(
        f"/_composeui/widget/{table_id}", data={"event": "select", "position": "0"}
    )
    assert selected.status_code == 400


@define_view
class _RowsPage(VerticalView):
    table: SourceTableView = child(SourceTableView, selection_mode=SelectionMode.MULTIPLE)


@define_view
class _RowsPageMainView(MainView):
    page: _RowsPage = child(_RowsPage)


@pytest.mark.parametrize("hides_page", [False, True], ids=["table", "container"])
def test_a_hidden_large_table_refuses_what_its_page_posts(hides_page: bool) -> None:
    """Such as a click on its way as a job hides the table, or the column that holds it."""
    main_view = _RowsPageMainView()
    app = WebApplication(build_main_view=lambda: main_view)
    with _Browser(app.create_starlette_app()) as client:
        client.get("/")
        page = main_view.page
        table = page.table
        table.source = MillionSource()
        table.selected_ids = [0]
        selections: list[Sequence[int]] = []
        table.selection_changed.connect(selections.append)
        hidden: VerticalView | SourceTableView = page if hides_page else table
        url = f"/_composeui/widget/{_widget_id(table.renderer)}"
        posts = [
            {"event": "select", "position": "3"},
            {"event": "sort", "column": "value"},
            {"event": "copy"},
            {"event": "scroll", "start": "500"},
        ]

        hidden.is_visible = False
        assert [client.post(url, data=post).status_code for post in posts] == [400] * 4
        assert (list(table.selected_ids), table.sort_column, selections) == ([0], None, [])

        hidden.is_visible = True
        assert [client.post(url, data=post).status_code for post in posts] == [200] * 4
        assert (len(selections), table.sort_column) == (1, "value")


def test_a_large_table_s_header_sorts_by_its_column_from_the_top(
    million_views: list[MillionRowsMainView], million_client: TestClient
) -> None:
    million_client.get("/")
    (main_view,) = million_views
    table_id = _widget_id(main_view.table.renderer)
    million_client.post(f"/_composeui/widget/{table_id}", data={"event": "scroll", "start": "5000"})

    response = million_client.post(
        f"/_composeui/widget/{table_id}", data={"event": "sort", "column": "half"}
    )

    assert (main_view.table.sort_column, main_view.table.sort_descending) == ("half", False)
    frame = _swapped(response.text, f"{table_id}-frame")
    headers = [attributes for tag, attributes in frame.descendants if tag == "th"][:2]
    assert [header.get("aria-sort") for header in headers] == ["none", "ascending"]
    buttons = [attributes for tag, attributes in frame.descendants if tag == "button"]
    assert ["autofocus" in button for button in buttons] == [False, True]
    assert _window(response.text, table_id)[0].get("aria-rowindex") == "2"

    refused = million_client.post(
        f"/_composeui/widget/{table_id}", data={"event": "sort", "column": "mass"}
    )
    assert refused.status_code == 400


@pytest.mark.parametrize(
    ("size", "first"),
    [
        (1_000_000, "482"),
        (1_000_001, "482"),
        (300, "202"),  # fewer rows: the last hundred
        (50, "2"),
    ],
)
def test_a_large_table_s_new_data_comes_back_where_the_user_scrolled(
    million_views: list[MillionRowsMainView],
    million_client: TestClient,
    size: int,
    first: str,
) -> None:
    page = million_client.get("/").text
    (main_view,) = million_views
    table = main_view.table
    table_id = _widget_id(table.renderer)
    source = table.source
    assert isinstance(source, MillionSource)

    def change_data() -> None:
        source.size = size
        source.changed.emit()

    table.row_activated.connect(change_data)
    url, version = f"/_composeui/widget/{table_id}", _version(page, f"{table_id}-rows")
    million_client.post(url, data={"event": "scroll", "start": "500"})
    response = million_client.post(
        url, data={"event": "activate_row", "row": "500", "version": version}
    )

    assert _window(response.text, table_id)[0].get("aria-rowindex") == first
    assert _find(response.text, f"{table_id}-frame") is None  # a scroll under way goes on
    # a row clicked before the new data came is another row's position now
    assert _version(response.text, f"{table_id}-rows") != version


@pytest.mark.parametrize("asked", ["descending", "search", "filter", "source"])
def test_a_large_table_s_new_order_asked_starts_from_its_first_row(
    million_views: list[MillionRowsMainView], million_client: TestClient, asked: str
) -> None:
    million_client.get("/")
    (main_view,) = million_views
    table = main_view.table
    table.filterable_columns = ["value"]
    table.sort_column = "value"
    page = million_client.get("/").text
    table_id = _widget_id(table.renderer)

    def ask() -> None:
        if asked == "descending":
            table.sort_descending = True
        elif asked == "search":
            table.search = "2"
        elif asked == "filter":
            table.filters = {"value": ">1"}
        else:
            table.source = MillionSource()

    table.row_activated.connect(ask)
    url, version = f"/_composeui/widget/{table_id}", _version(page, f"{table_id}-rows")
    million_client.post(url, data={"event": "scroll", "start": "500"})
    response = million_client.post(
        url, data={"event": "activate_row", "row": "500", "version": version}
    )

    assert _window(response.text, table_id)[0].get("aria-rowindex") == "2"
    # and the page forgets where it was scrolled
    place = "data-virtual-scroll"
    frames = [_element(text, f"{table_id}-frame") for text in (page, response.text)]
    assert frames[0].attributes[place] != frames[1].attributes[place]


def test_a_large_table_sorted_in_another_tab_answers_a_scroll_with_its_new_frame(
    million_views: list[MillionRowsMainView], million_client: TestClient
) -> None:
    page = million_client.get("/").text
    (main_view,) = million_views
    table_id = _widget_id(main_view.table.renderer)
    asked = _element(page, f"{table_id}-frame").attributes["data-virtual-scroll"]
    assert asked is not None
    url = f"/_composeui/widget/{table_id}"
    million_client.post(url, data={"event": "sort", "column": "value"})  # the other tab

    response = million_client.post(url, data={"event": "scroll", "start": "500", "asked": asked})
    frame = _element(response.text, f"{table_id}-frame")
    assert frame.attributes["data-virtual-scroll"] != asked
    assert _window(response.text, table_id)[0].get("aria-rowindex") == "2"


def test_a_large_table_scrolled_where_it_was_answers_only_a_page_without_its_rows(
    million_views: list[MillionRowsMainView], million_client: TestClient
) -> None:
    million_client.get("/")
    (main_view,) = million_views
    table_id = _widget_id(main_view.table.renderer)

    def scroll(drawn: str) -> str:
        form = {"event": "scroll", "start": "500", "offset": "500", "drawn": drawn}
        response: httpx.Response = million_client.post(f"/_composeui/widget/{table_id}", data=form)
        return response.text

    first = _window(scroll("0"), table_id)[0].get("aria-rowindex")
    assert first is not None
    assert scroll(str(int(first) - 2)) == ""  # the headers' row is the first, and counts from 1
    assert _window(scroll("0"), table_id)[0].get("aria-rowindex") == first  # its answer was lost


def test_a_large_table_s_row_selected_by_a_click_keeps_the_focus(
    million_views: list[MillionRowsMainView], million_client: TestClient
) -> None:
    million_client.get("/")
    (main_view,) = million_views
    table_id = _widget_id(main_view.table.renderer)
    million_client.post(f"/_composeui/widget/{table_id}", data={"event": "scroll", "start": "70"})

    def select(position: str) -> str:
        response: httpx.Response = million_client.post(
            f"/_composeui/widget/{table_id}", data={"event": "select", "position": position}
        )
        assert response.status_code == 200
        return response.text

    selected = select("52")
    assert _find(selected, f"{table_id}-frame") is None  # the scroll position stays
    rows = _window(selected, table_id)  # from position 50
    assert main_view.table.selected_ids == [52]
    assert [row.get("aria-current") for row in rows[1:4]] == [None, "true", None]
    assert ["autofocus" in row for row in rows[1:4]] == [False, True, False]

    main_view.table.selection_mode = SelectionMode.MULTIPLE
    select("54")
    rows = _window(select("52"), table_id)  # selected: off
    assert main_view.table.selected_ids == [54]
    assert [row.get("aria-selected") for row in rows[2:5]] == ["false", "false", "true"]

    # a row a stale page still shows: the rows as they now are, nothing selected
    assert _window(select("1000000"), table_id)[0].get("aria-rowindex") == "52"
    assert main_view.table.selected_ids == [54]


def test_a_large_table_s_rows_are_marked_for_tables_js_once_a_click_opens_them(
    million_views: list[MillionRowsMainView], million_client: TestClient
) -> None:
    page = million_client.get("/").text
    (main_view,) = million_views
    table = main_view.table
    table_id = _widget_id(table.renderer)
    marks = "data-activate-on-click"
    assert all(marks not in row for row in _window(page, table_id))

    def activate_on_click() -> None:
        table.activates_on_click = True

    # set while a request that changes nothing else is handled: its answer swaps the rows
    table.row_activated.connect(activate_on_click)
    response: httpx.Response = million_client.post(
        f"/_composeui/widget/{table_id}",
        data={"event": "activate_row", "row": "3", "version": _version(page, f"{table_id}-rows")},
    )
    rows = _window(response.text, table_id)
    assert len(rows) > 0
    assert all(marks in row for row in rows)


def test_a_large_table_s_row_activated_emits_its_id(
    million_views: list[MillionRowsMainView], million_client: TestClient
) -> None:
    million_client.get("/")
    (main_view,) = million_views
    table = main_view.table
    table_id = _widget_id(table.renderer)
    activated: list[object] = []
    table.row_activated.connect(activated.append)

    page = million_client.get("/").text
    version = _version(page, f"{table_id}-rows")

    def activate(position: str) -> str:
        response: httpx.Response = million_client.post(
            f"/_composeui/widget/{table_id}",
            data={"event": "activate_row", "row": position, "version": version},
        )
        return response.text

    assert _window(page, table_id)[3].get("data-activate") == "3"
    activate("3")
    assert activated == [3]
    assert table.selected_ids == []  # the click or Enter before it selects

    # a row a stale page still shows: the rows as they now are
    assert _window(activate("1000000"), table_id)[0].get("aria-rowindex") == "2"
    table.is_enabled = False
    response = million_client.post(
        f"/_composeui/widget/{table_id}",
        data={"event": "activate_row", "row": "3", "version": version},
    )
    assert response.status_code == 400
    assert activated == [3]


def _click_as_drawn(client: TestClient, table_id: str, position: str, version: str) -> str:
    """Post a click on the row at `position` of the page that shows `version` of the rows."""
    response: httpx.Response = client.post(
        f"/_composeui/widget/{table_id}",
        data={"event": "select", "position": position, "version": version},
    )
    return response.text


def test_a_click_on_a_large_table_s_older_page_selects_the_row_that_the_page_shows(
    rooms_data_views: list[RoomsDataMainView], rooms_data_client: TestClient
) -> None:
    page = rooms_data_client.get("/").text
    (main_view,) = rooms_data_views
    table = main_view.rooms
    table_id = _widget_id(table.renderer)
    version = _version(page, f"{table_id}-rows")
    kitchen, hall, _bedroom = table.ids(0, 3)
    emitted: list[Sequence[object]] = []
    table.selection_changed.connect(emitted.append)

    table.sort_by("name")  # Bedroom, Hall, Kitchen: the page doesn't show them yet
    answer = _click_as_drawn(rooms_data_client, table_id, "0", version)
    assert table.selected_ids == [kitchen]
    rows = _window(answer, table_id)
    assert [row.get("aria-current") for row in rows] == [None, None, "true"]

    # a row that the new filter hides: none is selected, not even the one before
    table.filters = {"name": "Kit"}
    answer = _click_as_drawn(rooms_data_client, table_id, "1", version)
    assert table.selected_ids == []
    assert len(_window(answer, table_id)) == 1
    table.filters = {}
    _click_as_drawn(rooms_data_client, table_id, "1", version)
    assert emitted == [[kitchen], [], [hall]]


def test_a_click_on_a_large_table_s_older_page_selects_no_row_of_another_source(
    rooms_data_views: list[RoomsDataMainView], rooms_data_client: TestClient
) -> None:
    page = rooms_data_client.get("/").text
    (main_view,) = rooms_data_views
    table = main_view.rooms
    table_id = _widget_id(table.renderer)
    version = _version(page, f"{table_id}-rows")

    table.source = ListSource(Room, {"name": "Room"}, [Room("Attic", 15.0), Room("Cellar", 12.0)])
    emitted: list[Sequence[object]] = []
    table.selection_changed.connect(emitted.append)
    answer = _click_as_drawn(rooms_data_client, table_id, "0", version)
    assert len(_window(answer, table_id)) == 2
    # the page can't have shown this answer yet
    _click_as_drawn(rooms_data_client, table_id, "0", version)

    assert table.selected_ids == []
    assert emitted == []


def test_a_click_on_a_large_table_s_older_page_finds_the_rows_scrolled_to_last(
    million_views: list[MillionRowsMainView], million_client: TestClient
) -> None:
    page = million_client.get("/").text
    (main_view,) = million_views
    table = main_view.table
    table_id = _widget_id(table.renderer)
    version = _version(page, f"{table_id}-rows")
    url = f"/_composeui/widget/{table_id}"
    for start in range(1, 21):
        million_client.post(url, data={"event": "scroll", "start": str(start * 1000)})
        if start == 10:  # back to rows drawn before, which the page shows last for a moment
            million_client.post(url, data={"event": "scroll", "start": "2000"})
    table.sort_by("value")

    _click_as_drawn(million_client, table_id, "20000", version)
    assert table.selected_ids == [20_000]
    _click_as_drawn(million_client, table_id, "2000", version)
    assert table.selected_ids == [2000]
    # scrolled past long ago: the session keeps the ids of the last windows only
    _click_as_drawn(million_client, table_id, "3", version)
    assert table.selected_ids == []


@pytest.mark.parametrize("index", ["9" * 5000, "\u00b2"])
def test_a_table_ignores_a_row_or_a_column_that_is_no_index(
    tables: tuple[TestClient, HorizontalMainView], index: str
) -> None:
    client, view = tables
    table = view.tables.narrow
    before = [list(row) for row in table.rows]
    client.get("/")
    for event in ("select", "sort", "check", "start_edit", "open_menu", "menu_entry"):
        for row, column in ((index, "0"), ("0", index)):
            response = client.post(
                f"/_composeui/widget/{_widget_id(table.renderer)}",
                data={
                    "event": event,
                    "row": row,
                    "column": column,
                    "entry": index,
                    "version": _rows_version(table.renderer),
                },
            )
            assert response.is_success, event
    assert table.rows == before


@pytest.mark.parametrize("position", ["9" * 5000, "\u00b2", "-1", ""])
def test_a_large_table_ignores_a_position_that_is_no_index(
    million_views: list[MillionRowsMainView], million_client: TestClient, position: str
) -> None:
    page = million_client.get("/").text
    (main_view,) = million_views
    table_id = _widget_id(main_view.table.renderer)
    version = _version(page, f"{table_id}-rows")
    for data in (
        {"event": "select", "position": position},
        {"event": "activate_row", "row": position, "version": version},
        {"event": "scroll", "start": position},
    ):
        response = million_client.post(f"/_composeui/widget/{table_id}", data=data)
        assert response.is_success
    assert main_view.table.selected_ids == []


def test_a_large_table_s_row_opened_on_a_page_older_than_its_new_order_is_the_row_selected(
    rooms_data_views: list[RoomsDataMainView], rooms_data_client: TestClient
) -> None:
    rooms_data_client.get("/")
    (main_view,) = rooms_data_views
    table = main_view.rooms
    table_id = _widget_id(table.renderer)
    (kitchen,) = table.ids(0, 1)
    opened: list[object] = []
    table.row_activated.connect(opened.append)
    table.selection_changed.connect(lambda: table.sort_by("name"))

    def click(position: str) -> None:
        """Post a click's select, then its open, as the page drew the rows before the click."""
        version = _version(rooms_data_client.get("/").text, f"{table_id}-rows")
        url = f"/_composeui/widget/{table_id}"
        rooms_data_client.post(url, data={"event": "select", "position": position})
        rooms_data_client.post(
            url, data={"event": "activate_row", "row": position, "version": version}
        )

    click("0")
    assert table.selected_ids == [kitchen]
    assert opened == [kitchen]

    # selecting several, nothing says which row the click meant, though it selects one
    table.selection_mode = SelectionMode.MULTIPLE
    table.selected_ids = []
    click("0")
    assert len(table.selected_ids) == 1
    assert opened == [kitchen]


@pytest.fixture
def rooms_data_views() -> list[RoomsDataMainView]:
    """Each session's main view, kept by `rooms_data_client`'s app."""
    return []


@pytest.fixture
def rooms_data_client(rooms_data_views: list[RoomsDataMainView]) -> Iterator[TestClient]:
    class RoomsApp(WebApplication[RoomsDataMainView]):
        def __init__(self) -> None:
            super().__init__(build_main_view=RoomsDataMainView)

        @override
        def setup_session(self, main_view: RoomsDataMainView) -> None:
            rooms_data_views.append(main_view)

    with _Browser(RoomsApp().create_starlette_app()) as client:
        yield client


def test_a_large_table_s_link_downloads_its_rows_shown_as_csv(
    rooms_data_views: list[RoomsDataMainView], rooms_data_client: TestClient
) -> None:
    page = rooms_data_client.get("/").text
    (main_view,) = rooms_data_views
    table_id = _widget_id(main_view.rooms.renderer)
    address = f"/_composeui/widget/{table_id}/csv?session={_page_tag(page)}"
    link = next(
        attributes
        for tag, attributes in _element(page, table_id).descendants
        if tag == "a" and attributes.get("href") == address
    )
    assert "download" in link
    main_view.rooms.filters = {"temperature": ">19"}
    main_view.rooms.export_filename = "pièces.csv"

    response = rooms_data_client.get(address)

    assert response.headers["content-type"] == "text/csv; charset=utf-8"
    assert response.headers["content-disposition"] == (
        "attachment; filename=\"pi_ces.csv\"; filename*=UTF-8''pi%C3%A8ces.csv"
    )
    assert response.headers["x-frame-options"] == "DENY"  # streamed, still guarded
    assert response.text.splitlines() == [
        "Room,Temperature,Occupants",
        "Kitchen,21.5,2",
        "Bedroom,19.5,1",
    ]
    assert (
        rooms_data_client.get(
            "/_composeui/widget/nothing/csv", params={"session": _page_tag(page)}
        ).status_code
        == 404
    )
    # a link that names no session's page, which a redirect would save as the file
    untagged = f"/_composeui/widget/{table_id}/csv"
    assert rooms_data_client.get(untagged, follow_redirects=False).status_code == 404


@pytest.mark.parametrize("answered", [True, False], ids=["dropped", "leaving"])
def test_an_ended_session_s_table_gives_no_csv(*, answered: bool) -> None:
    """Its source may read a database that the session's end closed."""
    main_view = RoomsDataMainView()
    session = WebSession(main_view)
    table_id = _widget_id(main_view.rooms.renderer)
    # another tab's Exit, while the link's request waited for the lock
    main_view.close()
    session.log_out_clicked()  # any answer: the session leaves with it
    if answered:
        session.close()

    assert session.table_csv(table_id) is None
    assert session.table_selection(table_id) is None


def test_a_large_table_without_an_export_filename_has_no_link_and_refuses_its_csv(
    rooms_data_views: list[RoomsDataMainView], rooms_data_client: TestClient
) -> None:
    page = rooms_data_client.get("/").text
    (main_view,) = rooms_data_views
    table_id = _widget_id(main_view.rooms.renderer)
    address = f"/_composeui/widget/{table_id}/csv?session={_page_tag(page)}"

    def links() -> list[str | None]:
        """Post to the open page's table: its answer swaps the table changed meanwhile."""
        response = rooms_data_client.post(f"/_composeui/widget/{table_id}", data={"event": "copy"})
        return [
            attributes.get("href")
            for tag, attributes in _swapped(response.text, table_id).descendants
            if tag == "a"
        ]

    main_view.rooms.export_filename = None
    assert links() == []
    # the address alone reads no rows
    assert rooms_data_client.get(address).status_code == 404

    main_view.rooms.export_filename = "rooms.csv"
    assert links() == [address]
    assert rooms_data_client.get(address).status_code == 200


def test_a_large_table_s_bar_searches_and_filters_its_columns_by_name(
    rooms_data_views: list[RoomsDataMainView], rooms_data_client: TestClient
) -> None:
    page = rooms_data_client.get("/").text
    (main_view,) = rooms_data_views
    table_id = _widget_id(main_view.rooms.renderer)
    assert _element(page, f"{table_id}-bar").attributes.get("role") == "search"

    def post(**data: str) -> str:
        response: httpx.Response = rooms_data_client.post(
            f"/_composeui/widget/{table_id}", data=data
        )
        assert response.status_code == 200
        return response.text

    # typed: the rows and the count come back, never the field typed in
    searched = post(event="search", search="room")
    assert main_view.rooms.search == "room"
    _swapped(searched, f"{table_id}-frame")
    assert len(_window(searched, table_id)) == 1
    assert _swapped(searched, f"{table_id}-count").text == "1 of 3"
    assert _find(searched, f"{table_id}-bar") is None
    post(event="search", search="")

    # the editor knows the columns by their positions: the temperature is the second
    editor = _swapped(post(event="open_editor"), f"{table_id}-bar")
    options = [attributes for tag, attributes in editor.descendants if tag == "option"]
    assert [option.get("value") for option in options] == ["0", "1"]
    error = post(event="add_filter", column="1", value="warm")
    assert _swapped(error, f"{table_id}-value-error").text == '"warm" isn\'t a number'
    added = post(event="add_filter", column="1", value=">19")
    assert main_view.rooms.filters == {"temperature": ">19"}
    assert "Temperature: >19" in _swapped(added, f"{table_id}-bar").text
    _swapped(added, f"{table_id}-frame")
    assert len(_window(added, table_id)) == 2

    post(event="remove_filter", column="1")
    assert (main_view.rooms.filters, main_view.rooms.row_count) == ({}, 3)


def test_hiding_a_large_table_s_row_numbers_swaps_its_headers_with_its_rows(
    rooms_data_views: list[RoomsDataMainView], rooms_data_client: TestClient
) -> None:
    rooms_data_client.get("/")
    (main_view,) = rooms_data_views
    rooms = main_view.rooms
    table_id = _widget_id(rooms.renderer)
    rooms.selection_changed.connect(lambda: setattr(rooms, "shows_row_numbers", False))
    answer = rooms_data_client.post(
        f"/_composeui/widget/{table_id}", data={"event": "select", "position": "1"}
    ).text
    # the rows alone would leave the numbers' column in the page's headers
    table = _swapped(answer, table_id)
    hidden = [
        tag
        for tag, attributes in table.descendants
        if "sr-only" in (attributes.get("class") or "").split() and tag in {"th", "td"}
    ]
    assert hidden == ["td", "th", "th", "th"]


def test_a_large_table_s_empty_row_spans_its_columns_alone_without_row_numbers(
    rooms_data_views: list[RoomsDataMainView], rooms_data_client: TestClient
) -> None:
    rooms_data_client.get("/")
    (main_view,) = rooms_data_views
    table_id = _widget_id(main_view.rooms.renderer)

    def empty_row_span() -> str | None:
        page = rooms_data_client.get("/").text
        cells = [
            attributes
            for tag, attributes in _element(page, f"{table_id}-rows").descendants
            if tag == "td"
        ]
        assert len(cells) == 1
        return cells[0]["colspan"]

    main_view.rooms.search = "nowhere"
    assert empty_row_span() == "4"  # the numbers' column, and the three of the source
    main_view.rooms.shows_row_numbers = False
    assert empty_row_span() == "3"


def test_ctrl_c_answers_a_large_table_s_selected_rows_for_the_clipboard(
    million_views: list[MillionRowsMainView], million_client: TestClient
) -> None:
    page = million_client.get("/").text
    (main_view,) = million_views
    table_id = _widget_id(main_view.table.renderer)
    copied = _element(page, f"{table_id}-copied")
    assert (copied.text, "data-copy-answer" in copied.attributes) == ("", False)
    main_view.table.selection_mode = SelectionMode.MULTIPLE
    main_view.table.selected_ids = [3, 1]

    response = million_client.post(f"/_composeui/widget/{table_id}", data={"event": "copy"})

    copied = _swapped(response.text, f"{table_id}-copied")
    assert copied.text == "2\t0.5\n6\t1.5"  # in the table's order
    assert "data-copy-answer" in copied.attributes  # the answer the page waits for
    assert copied.attributes.get("hx-trigger") == "copy-rows"  # the next copy posts again
    # the table swapped whole meanwhile (e.g. its texts changed): the answer comes in it
    main_view.table.texts = {**main_view.table.texts, "export": "Save the rows"}
    response = million_client.post(f"/_composeui/widget/{table_id}", data={"event": "copy"})
    whole = _swapped(response.text, table_id)
    (answer,) = [
        attributes
        for tag, attributes in whole.descendants
        if attributes.get("id") == f"{table_id}-copied"
    ]
    assert "data-copy-answer" in answer
    assert _element(response.text, f"{table_id}-copied").text == "2\t0.5\n6\t1.5"


def test_a_copy_of_many_rows_is_read_whole_from_its_own_address(
    million_views: list[MillionRowsMainView], million_client: TestClient
) -> None:
    page = million_client.get("/").text
    (main_view,) = million_views
    table = main_view.table
    table_id = _widget_id(table.renderer)
    table.selection_mode = SelectionMode.MULTIPLE
    table.select_at(10)
    table.extend_to(2_510)  # more rows than one piece holds

    response = million_client.post(f"/_composeui/widget/{table_id}", data={"event": "copy"})

    copied = _swapped(response.text, f"{table_id}-copied")
    address = f"/_composeui/widget/{table_id}/selection?session={_page_tag(page)}"
    assert (copied.text, copied.attributes.get("data-copy-from")) == ("", address)
    response = million_client.get(address)
    assert response.headers["content-type"] == "text/plain; charset=utf-8"
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["x-frame-options"] == "DENY"  # streamed, still guarded
    assert response.text.split("\n") == [f"{row * 2}\t{row / 2:.1f}" for row in range(10, 2_511)]
    # an address of no session, or of another widget
    for refused in (address.partition("?")[0], address.replace(table_id, "nothing")):
        assert million_client.get(refused, follow_redirects=False).status_code == 404


def test_the_text_of_a_million_rows_copied_is_not_held_whole() -> None:
    main_view = MillionRowsMainView()
    session = WebSession(main_view)
    table = main_view.table
    table.selection_mode = SelectionMode.MULTIPLE
    table.select_at(0)
    table.extend_to(999_999)
    source = cast("MillionSource", table.source)
    source.read.clear()

    pieces = session.table_selection(_widget_id(table.renderer))

    assert pieces is not None
    next(pieces)
    assert 0 < len(source.read) < 10_000


def test_a_table_answers_a_stale_page_s_posts_with_itself_as_it_now_is() -> None:
    views: list[CellWidgetsMainView] = []

    class VariablesApp(WebApplication[CellWidgetsMainView]):
        @override
        def setup_session(self, main_view: CellWidgetsMainView) -> None:
            views.append(main_view)

    app = VariablesApp(build_main_view=CellWidgetsMainView)
    with _Browser(app.create_starlette_app()) as client:
        client.get("/")
        (view,) = views
        table = view.variables
        table_id = _widget_id(table.renderer)
        events: list[tuple[int, int, str]] = []
        table.cell_edited.connect(lambda row, column, text: events.append((row, column, text)))

        def post(event: str, **values: str) -> str:
            return str(
                client.post(f"/_composeui/widget/{table_id}", data={"event": event, **values}).text
            )

        # e.g. sent by hand, or by a page showing rows, columns or a sort no longer there
        unknown_row = post("check", row="x", column="0", checked="on")
        same_role = post("pick", row="0", cells=_cells(table.renderer, 0), column="2", text="Input")
        unsorted = post("sort", column="1")
        table.editable_columns = [2]
        read_only_check_all = post("check_all", column="0")

        assert events == []
        assert table.rows[0][:3] == ["True", "Length", "Input"]
        assert table.sort_column is None
        assert _find(unknown_row, table_id) is not None  # the table as it now is
        assert _find(same_role, table_id) is None  # nothing to show again
        assert _find(unsorted, f"{table_id}-body") is not None
        assert _find(read_only_check_all, f"{table_id}-head") is not None

        # the same index of another row: the click and the check were on the row replaced
        clicks: list[tuple[int, int]] = []
        table.cell_clicked.connect(lambda row, column: clicks.append((row, column)))
        shown = _cells(table.renderer, 1)
        table.rows = [table.rows[0], ["false", "Strain", "Output", "", "doc"]]  # e.g. by a job
        clicked = post("click_cell", row="1", cells=shown, column="3")
        post("check", row="1", cells=shown, column="0", checked="on")
        assert (clicks, events) == ([], [])
        assert table.rows[1][0] == "false"
        assert _find(clicked, table_id) is not None  # the table as it now is


def test_a_table_cell_picked_keeps_the_rows_the_app_answers_with() -> None:
    views: list[CellWidgetsMainView] = []

    class VariablesApp(WebApplication[CellWidgetsMainView]):
        @override
        def setup_session(self, main_view: CellWidgetsMainView) -> None:
            views.append(main_view)

    app = VariablesApp(build_main_view=CellWidgetsMainView)
    with _Browser(app.create_starlette_app()) as client:
        client.get("/")
        (view,) = views
        table = view.variables
        table.cell_widgets = {2: CellWidget.combobox(["Input", "Output"])}  # no check-all box
        table_id = _widget_id(table.renderer)
        answers: list[str] = []

        def answer(_row: int, _column: int, text: str) -> None:
            if len(answers) == 0:  # the first edit only, e.g. sorted by the model
                table.rows = [["True", "Width", text, "", ""]]
            answers.append(text)

        table.cell_edited.connect(answer)

        def pick(text: str) -> str:
            data = {"event": "pick", "row": "0", "column": "2", "text": text}
            data["cells"] = _cells(table.renderer, 0)
            return str(client.post(f"/_composeui/widget/{table_id}", data=data).text)

        answered = pick("Output")
        kept = pick("Input")

    assert "Width" in _element(answered, table_id).text  # the app's rows
    assert table.rows == [["True", "Width", "Input", "", ""]]
    assert _find(kept, f"{table_id}-head") is None  # no check-all box to follow


def test_a_filter_bar_answers_a_stale_page_s_posts_with_itself_as_it_now_is() -> None:
    view = SortedRoomsMainView()
    view.render(RendererType.WEB)
    table = view.rooms.renderer
    assert isinstance(table, WebRenderer)
    view.rooms.filters = {3: "true"}

    added = handle_event(table, "add_filter", {"column": "1", "value": ">=20"})  # no editor
    removed = handle_event(table, "remove_filter", {"column": "2"})  # no filter there
    view.rooms.headers = view.rooms.headers[:2]  # its filter's column gone
    shown = table.to_html()

    assert view.rooms.filters == {3: "true"}
    assert f"{table.widget_id}-bar" in added
    assert f"{table.widget_id}-bar" in removed
    assert "Heated" not in shown  # no chip for the column gone


def test_a_row_s_button_shows_its_detail_in_a_row_under_it() -> None:
    views: list[OrdersMainView] = []

    class OrdersApp(WebApplication[OrdersMainView]):
        @override
        def setup_session(self, main_view: OrdersMainView) -> None:
            views.append(main_view)

    app = OrdersApp(build_main_view=OrdersMainView)
    with _Browser(app.create_starlette_app()) as client:
        page = client.get("/").text
        (view,) = views
        orders = view.orders
        table_id = _widget_id(orders.renderer)
        emitted: list[list[int]] = []
        orders.expanded_changed.connect(emitted.append)

        def buttons(markup: str) -> dict[str, str | None]:
            body = _element(markup, f"{table_id}-body")
            return {
                json.loads(attributes["hx-vals"] or "")["row"]: attributes["aria-expanded"]
                for tag, attributes in body.descendants
                if tag == "button" and "toggle_detail" in (attributes.get("hx-vals") or "")
            }

        def toggle(row: str) -> str:
            response: httpx.Response = client.post(
                f"/_composeui/widget/{table_id}", data={"event": "toggle_detail", "row": row}
            )
            return response.text

        assert buttons(page) == {"0": "false", "2": "false"}
        body = toggle("0")
        assert (orders.expanded_rows, emitted) == ([0], [[0]])
        assert buttons(body) == {"0": "true", "2": "false"}
        detail_row = _element(body, f"{table_id}-detail-0")
        assert "Pump" in detail_row.text
        assert detail_row.descendants[0][1]["colspan"] == "4"  # its button's column too

        # the detail's table takes its own events
        detail = orders.detail_view(0)
        assert isinstance(detail, PartsTableView)
        detail_id = _widget_id(detail.renderer)
        client.post(f"/_composeui/widget/{detail_id}", data={"event": "select", "row": "1"})
        assert (detail.selected_rows, orders.selected_rows) == ([1], [])

        toggle("1")  # a row without a detail
        toggle("7")  # a row a stale page still shows
        assert (orders.expanded_rows, emitted) == ([0], [[0]])
        orders.search = "Bernard"  # its row hidden, with its detail
        assert _find(client.get("/").text, f"{table_id}-detail-0") is None
        toggle("0")  # from a page that still showed it
        assert orders.expanded_rows == [0]
        orders.search = ""

        # its record gone, its detail's renderer goes too
        orders.records = list(ORDERS[1:])
        answer = client.post(
            f"/_composeui/widget/{detail_id}", data={"event": "select", "row": "0"}
        )
        assert answer.status_code == 404
        orders.is_enabled = False
        assert (
            client.post(
                f"/_composeui/widget/{table_id}", data={"event": "toggle_detail", "row": "1"}
            ).status_code
            == 400
        )
        assert emitted == [[0]]


def _orders_client() -> tuple[_Browser, list[OrdersMainView]]:
    """Get a browser of the orders' app, and the list its session's main view goes in."""
    views: list[OrdersMainView] = []

    class OrdersApp(WebApplication[OrdersMainView]):
        @override
        def setup_session(self, main_view: OrdersMainView) -> None:
            views.append(main_view)

    app = OrdersApp(build_main_view=OrdersMainView)
    return _Browser(app.create_starlette_app()), views


def test_a_table_s_rows_are_marked_for_tables_js_once_a_click_expands_them() -> None:
    browser, views = _orders_client()
    with browser as client:
        page = client.get("/").text
        (view,) = views
        orders = view.orders
        table_id = _widget_id(orders.renderer)

        def marks(markup: str) -> list[tuple[bool, bool]]:
            rows = (_element(markup, f"{table_id}-row-{row}").attributes for row in range(3))
            return [
                ("data-expand-on-click" in row, "data-activate-on-click" in row) for row in rows
            ]

        assert marks(page) == [(False, False)] * 3
        orders.expands_on_click = True
        # every row, 102's too: a double click opens none, as with `activates_on_click`
        assert marks(client.get("/").text) == [(True, False)] * 3


def test_a_row_expanded_on_a_page_older_than_its_selection_s_new_rows_is_the_row_selected() -> None:
    browser, views = _orders_client()
    with browser as client:
        client.get("/")
        (view,) = views
        orders = view.orders
        orders.expands_on_click = True
        table_id = _widget_id(orders.renderer)
        url = f"/_composeui/widget/{table_id}"

        def click(row: str) -> None:
            """Post a click's select, then its toggle, as the page drew the rows before."""
            version = _version(client.get("/").text, f"{table_id}-body")
            client.post(url, data={"event": "select", "row": row})
            client.post(url, data={"event": "toggle_detail", "row": row, "version": version})

        def expanded() -> list[int]:
            return [orders.records[row].number for row in orders.expanded_rows]

        click("0")  # the rows unchanged: 101's row
        assert expanded() == [101]

        def reverse() -> None:
            orders.records = list(reversed(orders.records))

        orders.selection_changed.connect(reverse)
        click("0")  # 101's row again, which its selection moves to the end
        assert expanded() == []
        assert [orders.records[row].number for row in orders.selected_rows] == [101]

        # selecting several, nothing says which row the click meant, though it selects one
        orders.selection_mode = SelectionMode.MULTIPLE
        orders.selected_rows = []
        click("0")
        assert len(orders.selected_rows) == 1
        assert expanded() == []


def test_a_row_s_menu_refuses_an_entry_its_list_no_longer_offers() -> None:
    views: list[OrderMenusMainView] = []

    class OrderMenusApp(WebApplication[OrderMenusMainView]):
        @override
        def setup_session(self, main_view: OrderMenusMainView) -> None:
            views.append(main_view)

    app = OrderMenusApp(build_main_view=OrderMenusMainView)
    with _Browser(app.create_starlette_app()) as client:
        client.get("/")
        (view,) = views
        orders, menu = view.orders, view.orders.order_menu
        table_id = _widget_id(orders.renderer)
        picked: list[int | None] = []
        menu.open_order.triggered.connect(lambda: picked.append(orders.menu_row))

        def post(event: str, **values: str) -> str:
            response: httpx.Response = client.post(
                f"/_composeui/widget/{table_id}", data={"event": event, **values}
            )
            assert response.status_code == 200
            return response.text

        def entries(answer: str, row: int) -> list[str | None]:
            cell = _swapped(answer, f"{table_id}-menu-cell-{row}")
            return [a.get("role") for tag, a in cell.descendants if tag == "button"]

        post("open_menu", row="1")
        # the cell of the row opened before without its list, the new row's with it
        answer = post("open_menu", row="2")
        assert entries(answer, 1) == [None]  # its "⋮" button alone
        assert entries(answer, 2) == [None, "menuitem", "menuitem"]
        answer = post("menu_entry", entry="0", opening="1")  # an older opening's list
        assert entries(answer, 2) == [None, "menuitem", "menuitem"]  # the list as it now is
        menu.open_order.is_visible = False
        post("menu_entry", entry="0", opening="2")  # hidden since
        menu.open_order.is_visible = True
        post("menu_entry", entry="1", opening="2")  # the separator
        post("menu_entry", entry="9", opening="2")
        post("menu_entry", entry="²", opening="2")  # a digit that `int` refuses
        post("open_menu", row="²")
        post("open_menu", row="7")  # a row a stale page still shows
        assert (picked, orders.menu_row) == ([], 2)
        post("menu_entry", entry="0", opening="2")
        assert picked == [2]
        orders.records = list(ORDERS[:2])
        post("menu_entry", entry="0", opening="2")  # its row gone
        assert picked == [2]

        # an entry's own renderer takes no event: the table takes them for it
        entry_id = _widget_id(menu.open_order.renderer)
        response = client.post(f"/_composeui/widget/{entry_id}", data={"event": "triggered"})
        assert (response.status_code, picked) == (400, [2])
        orders.is_enabled = False
        assert "disabled" in _element(client.get("/").text, f"{table_id}-menu-0").attributes


def test_a_row_s_menu_disabled_disables_its_entries() -> None:
    view = OrderMenusMainView()
    session = WebSession(view)
    menu = view.orders.order_menu
    table_id = _widget_id(view.orders.renderer)
    triggered = _count(menu.open_order.triggered)
    session.handle_event(table_id, "open_menu", {"row": "1"})
    entry = {"entry": "0", "opening": "1"}
    session.handle_event(table_id, "menu_entry", entry)
    assert len(triggered) == 1
    menu.is_enabled = False

    session.handle_event(table_id, "menu_entry", entry)  # from the list still shown

    assert len(triggered) == 1
    cell = _element(session.page_html(), f"{table_id}-menu-cell-1")
    entries = [a for tag, a in cell.descendants if tag == "button" and a.get("role") == "menuitem"]
    assert ["disabled" in attributes for attributes in entries] == [True, True]
    session.close()


def test_a_change_of_a_row_s_menu_sends_no_fragment_of_its_own() -> None:
    # the table draws the menu in its rows: the page has no element to swap it into
    view = OrderMenusMainView()
    session = WebSession(view)
    menu = view.orders.order_menu

    def disable(_row: int) -> None:
        menu.is_enabled = False

    view.orders.row_menu_opened.connect(disable)

    answer = session.handle_event(_widget_id(view.orders.renderer), "open_menu", {"row": "1"})

    assert answer is not None
    assert _widget_id(menu.renderer) not in answer[0]
    session.close()


def test_a_row_s_menu_button_is_named_by_its_text_braces_included() -> None:
    # the button's markup is a template that each row fills: the text's braces stay text
    text = "Actions {row} {list} }{"

    class OrderMenusApp(WebApplication[OrderMenusMainView]):
        @override
        def setup_session(self, main_view: OrderMenusMainView) -> None:
            main_view.orders.menu_text = text
            views.append(main_view)

    views: list[OrderMenusMainView] = []
    app = OrderMenusApp(build_main_view=OrderMenusMainView)
    with _Browser(app.create_starlette_app()) as client:
        page = client.get("/").text
        table_id = _widget_id(views[0].orders.renderer)
        button = _element(page, f"{table_id}-menu-0")
        assert (button.attributes.get("aria-label"), button.descendants) == (text, [])


def test_a_row_s_detail_that_the_app_gives_back_takes_events_again() -> None:
    view = CachedOrdersMainView()
    view.orders.records = list(ORDERS)
    session = WebSession(view)
    view.orders.expanded_rows = [0]
    detail = view.orders.detail_view(0)
    assert isinstance(detail, PartsTableView)
    detail_id = _widget_id(detail.renderer)

    view.orders.records = list(ORDERS[1:])
    refused = session.handle_event(detail_id, "select", {"row": "0"})
    view.orders.records = list(ORDERS)
    view.orders.expanded_rows = [0]
    taken = session.handle_event(detail_id, "select", {"row": "1"})

    assert view.orders.detail_view(0) is detail  # the app's cache gave it back
    assert refused is None
    assert taken is not None
    assert detail.selected_rows == [1]
    session.close()


@pytest.fixture
def left_pages() -> Iterator[tuple[WebSession, PipePage]]:
    """Get a session that frees the pages past the last two, and its page of tables."""
    main_view = LeftPagesMainView()
    main_view.router.pipe.readings.source = MillionSource()
    main_view.router.pipe.readings.filterable_columns = ["value"]
    session = WebSession(main_view, kept_pages=2)
    yield session, main_view.router.pipe
    session.close()


def _leave_for_long(session: WebSession) -> None:
    """Show two other pages: the first page's widgets are freed."""
    _show_pages(session, "pump", "help")


@pytest.mark.parametrize("changed", ["before", "while", "never"])
def test_a_table_built_again_refuses_an_index_of_the_rows_before(
    left_pages: tuple[WebSession, PipePage], changed: str
) -> None:
    """Another tab shows the table as it was: its index is of another row, once rows changed."""
    session, page = left_pages
    table = page.rooms
    table_id = _widget_id(table.renderer)
    activated: list[int] = []
    table.row_activated.connect(activated.append)
    version = _version(session.page_html(), f"{table_id}-body")

    if changed == "before":
        table.rows = list(reversed(table.rows))
    _leave_for_long(session)
    assert table.renderer is None
    if changed == "while":
        table.rows = list(reversed(table.rows))
    shown = _version(_show_pages(session, "pipe"), f"{table_id}-body")

    # the page keeps the place it scrolled to for the same version alone (`tables.js`)
    assert (shown == version) == (changed == "never")
    session.handle_event(
        table_id, "activate_row", {"event": "activate_row", "row": "1", "version": version}
    )
    assert activated == ([1] if changed == "never" else [])


@pytest.mark.parametrize("change", ["none", "sort", "data", "fewer rows"])
def test_a_large_table_built_again_shows_its_place_until_another_sort(
    left_pages: tuple[WebSession, PipePage], change: str
) -> None:
    session, page = left_pages
    table = page.readings
    table_id = _widget_id(table.renderer)
    activated: list[object] = []
    table.row_activated.connect(activated.append)
    session.handle_event(table_id, "scroll", {"start": "500000", "offset": "200000.5"})
    before = _element(session.page_html(), f"{table_id}-rows")

    _leave_for_long(session)
    source = table.source
    assert isinstance(source, MillionSource)
    if change == "sort":
        table.sort_by("value")
    elif change != "none":
        source.size = 300 if change == "fewer rows" else source.size
        source.changed.emit()
    html = _show_pages(session, "pipe")

    after = _element(html, f"{table_id}-rows")
    version = before.attributes["data-version"]
    assert version is not None
    assert (after.attributes["data-version"] == version) == (change == "none")
    # the page goes back where it was scrolled, except in another order
    assert (after.attributes["data-asked"] == before.attributes["data-asked"]) == (change != "sort")
    # the rows that the page scrolled to, and the fillers' heights around them
    assert (after.descendants == before.descendants) == (change in ("none", "data"))
    first = {"sort": "2", "fewer rows": "202"}.get(change, "499982")
    assert _window(html, table_id)[0].get("aria-rowindex") == first
    session.handle_event(table_id, "activate_row", {"row": "500000", "version": version})
    assert activated == ([500_000] if change == "none" else [])


def test_a_row_s_menu_of_a_table_built_again_refuses_an_entry_of_an_older_list(
    left_pages: tuple[WebSession, PipePage],
) -> None:
    session, page = left_pages
    table = page.rooms
    menu = table.row_menu
    assert isinstance(menu, RoomMenu)
    table_id = _widget_id(table.renderer)
    renamed: list[int | None] = []
    menu.rename.triggered.connect(lambda: renamed.append(table.menu_row))
    session.handle_event(table_id, "open_menu", {"row": "0"})

    _leave_for_long(session)
    _show_pages(session, "pipe")
    session.handle_event(table_id, "open_menu", {"row": "1"})
    session.handle_event(table_id, "menu_entry", {"entry": "0", "opening": "1"})  # the first list
    assert renamed == []
    session.handle_event(table_id, "menu_entry", {"entry": "0", "opening": "2"})
    assert renamed == [1]


def test_a_filter_being_written_stays_with_its_error_once_its_table_is_built_again(
    left_pages: tuple[WebSession, PipePage],
) -> None:
    session, page = left_pages
    no_pattern, no_number = (page.rooms, "/(/", "("), (page.readings, "warm", "warm")
    for table, text, _shown in (no_pattern, no_number):
        table_id = _widget_id(table.renderer)
        session.handle_event(table_id, "open_editor", {"column": "0"})
        session.handle_event(table_id, "add_filter", {"column": "0", "value": text})

    _leave_for_long(session)
    html = _show_pages(session, "pipe")

    for table, _text, shown in (no_pattern, no_number):
        value_id = f"{_widget_id(table.renderer)}-value"
        assert _element(html, value_id).attributes["value"] == shown
        error = _element(html, f"{value_id}-error")
        assert error.attributes["data-log"] == "error"
        assert len(error.text) > 0


@pytest.mark.parametrize("changed", [False, True])
def test_a_cell_being_edited_stays_open_once_its_table_is_built_again_on_the_same_rows(
    left_pages: tuple[WebSession, PipePage], *, changed: bool
) -> None:
    session, page = left_pages
    table = page.rooms
    table_id = _widget_id(table.renderer)
    cell = {"row": "1", "column": "0", "version": _rows_version(table.renderer)}
    session.handle_event(table_id, "start_edit", cell)

    _leave_for_long(session)
    if changed:
        table.rows = [["Attic", ""], *table.rows]
    html = _show_pages(session, "pipe")

    values = [a.get("value") for tag, a in _element(html, table_id).descendants if tag == "input"]
    # not the row that has its index now
    assert [name for name in values if name in {"Kitchen", "Hall"}] == ([] if changed else ["Hall"])


@pytest.mark.parametrize("is_left", [False, True])
@pytest.mark.parametrize("changed", ["nothing", "another row", "its row", "the order"])
def test_a_cell_s_list_of_the_server_s_files_closes_once_its_row_moves_or_changes(
    left_pages: tuple[WebSession, PipePage], tmp_path: Path, changed: str, *, is_left: bool
) -> None:
    """The path picked would go to another row. A job that changes other rows leaves it open."""
    session, page = left_pages
    table = page.rooms
    (tmp_path / "plans").mkdir()
    (tmp_path / "plans" / "hall.pdf").write_text("")
    table.cell_widgets = {1: CellWidget.file_path({"Plan": (".pdf",)}, server_roots=(tmp_path,))}
    renderer = table.renderer
    table_id = _widget_id(renderer)
    session.handle_event(
        table_id, "browse", {"row": "1", "column": "1", "cells": _cells(renderer, 1)}
    )
    session.handle_event(table_id, "browse-folder", {"name": "plans"})

    if is_left:
        _leave_for_long(session)
    rows = {
        "nothing": [["Kitchen", ""], ["Hall", ""]],
        "another row": [["Attic", ""], ["Hall", ""]],
        "its row": [["Kitchen", ""], ["Attic", ""]],
        "the order": [["Attic", ""], ["Kitchen", ""], ["Hall", ""]],
    }[changed]
    table.rows = rows
    _show_pages(session, "pipe")

    renderer = table.renderer
    assert isinstance(renderer, WebTableRenderer)
    stays = changed in {"nothing", "another row"}
    assert _shows_files(renderer) == stays
    if not stays:
        table.rows = [["Kitchen", ""], ["Hall", ""]]
        assert not _shows_files(renderer)  # the row back in its place doesn't open it again
    session.handle_event(table_id, "browse-file", {"name": "hall.pdf"})  # on its way already
    plan = str(tmp_path.resolve() / "plans" / "hall.pdf")
    assert [row[1] for row in table.rows if row[1] != ""] == ([plan] if stays else [])


def _frame(markup: str) -> str:
    """Get the opening tag of a table's frame, which scrolls its rows."""
    match = re.search(r"<div [^>]*data-enlarge-body[^>]*>", markup)
    assert match is not None
    return match.group()


def test_a_table_s_frame_takes_its_max_height_its_headers_pinned_over_the_rows() -> None:
    view = CappedTableMainView()
    view.render(RendererType.WEB)
    renderer = view.runs.renderer
    assert isinstance(renderer, WebTableRenderer)
    head = f"{_widget_id(renderer)}-head"

    capped = renderer.to_html()

    assert f'style="max-height: {CAPPED_HEIGHT}px"' in _frame(capped)
    assert "sticky" in (_element(capped, head).attributes.get("class") or "")

    view.runs.max_height = None
    whole = renderer.to_html()

    assert "style" not in _frame(whole)
    assert _element(whole, head).attributes.get("class") is None


def test_a_large_table_s_frame_takes_its_max_height_over_its_own() -> None:
    view = CappedSourceTableMainView()
    view.render(RendererType.WEB)
    renderer = view.rooms.renderer
    assert isinstance(renderer, WebRenderer)

    assert f"max-height: {CAPPED_HEIGHT}px" in _frame(renderer.to_html())

    view.rooms.max_height = None

    # 36rem, its classes'
    assert "max-height" not in _frame(renderer.to_html())


@define_view
class _MeasuresMainView(MainView):
    measures: TableView = child(TableView, headers=["Node", "Load"])


def test_a_table_with_editable_numbers_of_numpy_opens() -> None:
    np = pytest.importorskip("numpy")
    main_view = _MeasuresMainView()
    main_view.measures.rows = [[np.int64(1), np.float64(2.5)]]
    main_view.measures.editable_columns = [1]
    session = WebSession(main_view)
    assert "2.5" in session.page_html()
    session.close()
