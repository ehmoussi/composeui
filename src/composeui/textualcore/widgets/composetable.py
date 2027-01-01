from __future__ import annotations

import contextlib
from typing import TYPE_CHECKING, ClassVar, Final, Optional

from rich.cells import cell_len
from rich.style import Style
from rich.text import Text
from textual.binding import Binding
from textual.containers import Vertical
from textual.coordinate import Coordinate
from textual.geometry import Region
from textual.screen import ModalScreen
from textual.widgets import DataTable, Input, Label, OptionList
from typing_extensions import override

from composeui.core._views.tables import reports_click
from composeui.core.backend import PLAIN_CELL, ClickAction, SignalNoArgs, with_extension
from composeui.core.signal import Signal
from composeui.core.view import (
    CHECKED_TEXTS,
    CellKind,
    CellStyle,
    CellWidget,
    HeaderGroup,
    Tone,
    replace_cell,
)
from composeui.textualcore.widgets.composefilepathinput import (
    ReplaceFileScreen,
    file_picker,
    folder_picker,
    save_picker,
)
from composeui.textualcore.widgets.composeinput import FramedInput
from composeui.textualcore.widgets.composetree import MARKS

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator
    from pathlib import Path

    from textual import events
    from textual.app import ComposeResult
    from textual.binding import BindingType
    from textual.widgets.data_table import Column, RowKey
    from textual_fspicker import FileOpen, FileSave, SelectDirectory

#: the first column's cell of a selected row, in a table selecting several rows
_CHECK = "✓"
#: the kinds of cells holding a path that their "…" picks
_PATH_KINDS = (CellKind.FILE_PATH, CellKind.FOLDER_PATH, CellKind.SAVE_PATH)
#: `events.Click.chain` of a double click's second click
_DOUBLE_CLICK = 2
#: a check box cell or a check-all header, by whether it's checked (None: some rows)
_BOXES = {True: "\u2611", False: "\u2610", None: "\u25a3"}


#: a badge's colors by its role: black text, which reads on each in any terminal's theme
_BADGE_STYLES: Final = {
    Tone.NEUTRAL: Style(color="black", bgcolor="grey70"),
    Tone.INFO: Style(color="black", bgcolor="dodger_blue1"),
    Tone.SUCCESS: Style(color="black", bgcolor="green3"),
    Tone.WARNING: Style(color="black", bgcolor="orange1"),
    Tone.ERROR: Style(color="black", bgcolor="red1"),
}


def _width(text: Text) -> int:
    """Get the width of a cell's text, its longest line's, as `DataTable` measures it."""
    return max(map(cell_len, text.plain.splitlines()), default=0)


class ComposeOptionPicker(ModalScreen[Optional[str]]):
    """A modal listing a combobox cell's options, the cell's own highlighted.

    Picking one (a click or Enter) dismisses it with its text, Escape with None.
    """

    DEFAULT_CSS = """
    ComposeOptionPicker {
        align: center middle;
    }
    ComposeOptionPicker > OptionList {
        width: 40;
        max-width: 90%;
        height: auto;
        max-height: 80%;
        border: round $frame;
    }
    """

    BINDINGS: ClassVar[list[BindingType]] = [Binding("escape", "dismiss_picker", "Close")]

    def __init__(self, options: list[str], text: str) -> None:
        super().__init__()
        self.options = OptionList(*(Text(option) for option in options))
        self._highlighted = options.index(text) if text in options else 0

    @override
    def compose(self) -> ComposeResult:
        yield self.options

    def on_mount(self) -> None:
        self.options.highlighted = self._highlighted
        self.options.focus()

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        self.dismiss(str(event.option.prompt))

    def action_dismiss_picker(self) -> None:
        self.dismiss(None)


class ComposeRowEditor(ModalScreen[Optional[dict[int, str]]]):
    """A modal editing a row's editable cells, one input each under its header.

    Enter in any input dismisses it with every cell's text by column, Escape with None.
    """

    DEFAULT_CSS = """
    ComposeRowEditor {
        align: center middle;
    }
    ComposeRowEditor > Vertical {
        width: 60;
        max-width: 90%;
        height: auto;
        padding: 1 2;
        border: round $frame;
        background: $surface;
    }
    """

    BINDINGS: ClassVar[list[BindingType]] = [Binding("escape", "dismiss_editor", "Close")]

    def __init__(self, cells: dict[int, tuple[str, str]], focused: int) -> None:
        """`cells` maps each editable column to its header and text."""
        super().__init__()
        self.inputs = {column: FramedInput(text) for column, (_header, text) in cells.items()}
        self._headers = {column: header for column, (header, _text) in cells.items()}
        self._focused = focused

    @override
    def compose(self) -> ComposeResult:
        with Vertical():
            for column, cell_input in self.inputs.items():
                yield Label(self._headers[column], markup=False)
                yield cell_input

    def on_mount(self) -> None:
        self.inputs[self._focused].focus()

    def on_input_submitted(self, _event: Input.Submitted) -> None:
        self.dismiss({column: cell.value for column, cell in self.inputs.items()})

    def action_dismiss_editor(self) -> None:
        self.dismiss(None)


class ComposeTable(DataTable[Text]):
    """A table of text where the user selects rows, like Qt's `QTextTableView`.

    Selecting one row, the row cursor is the selection: hidden while nothing is selected,
    shown once the user clicks a row or presses Enter. Selecting several
    (`set_multiple_selection`), the cursor only moves, and a click or Enter adds or
    removes its row, checked in a first column of its own. The cursor can't show several
    rows. `row_toggled` emits the row and whether it was added, before `selected_rows_changed`.
    Shift+click, or Shift+Space on the cursor's row, emits `range_requested` with
    the row instead: the renderer selects the range. `selected_rows_changed` emits the
    selected rows, in order, only when the user changes them, re-emitting `DataTable`'s
    messages through a plain composeui `Signal` a renderer can connect to (see
    `ComposeRadioSet`). `row_activated` emits a row on Enter, after its selection, and on
    a double click that edits or clicks nothing. With `click_action`, a click without Ctrl
    or Shift on such a cell emits it, or else `detail_toggled` if the row has a detail,
    after selecting the row; the double click then doesn't emit it again, nor
    `row_activated`.

    The user edits the cells of `editable_columns` in a `ComposeRowEditor`: F2 opens it
    on the cursor's row, a double click on the clicked cell's. It types paths too, whose
    cells show the path and "[…]". A click on an editable one opens textual-fspicker's
    picker of a file, a folder or a file to save (see `file_picker`), the cell taking the
    path picked. Each cell's widget is the one `widget_of` gives, by row and column, e.g.
    for a `CellWidget.path_by` column, that of the row's kind.
    `cell_edited` emits each cell the user changed: its row, its column (without the check
    column) and its text.

    The columns of `cell_widgets` show widgets as text: a check box as a box, which a
    click or Space (the cursor row's first) toggles when editable. A combobox as its text
    and an arrow, a click (or F2, without a typed column) opening a `ComposeOptionPicker`
    on it. A button as its text and the button's in brackets, and a link underlined,
    `cell_clicked` emitting a click on either. A click on a cell whose widget acts
    doesn't select its row. A check-all column's header starts with the box
    `set_checked_columns` shows, and its click emits `check_all_clicked`.

    `header_clicked` emits the column whose header the user clicked; the header shows
    the order of `header_order` (▲/▼) from the next `fill`, the table never sorting its
    rows itself.

    `fill` gives how the cells look: a background, the text black or white on it; dim
    and never edited when disabled; a mark before the text. A cell spanning rows shows
    its text in its own, those it covers empty: a terminal has no cells across rows. The
    rows' headers show on the left, unless there are none. With `set_header_groups`,
    the header has two lines: a group's text over its first column, then each column's.

    The rows of `detail_rows` start their header with an arrow, ▸ while collapsed and ▾
    while in `expanded_rows`, whose click, or + and - on the cursor's row, emits
    `detail_toggled` instead of selecting the row. `fill` shows them.

    Shift+F10 emits `row_menu_requested` with the cursor's row and its region on the
    screen, under which a menu shows.
    """

    # a link cell as `ComposeLink` shows a link: the theme's own color, underlined
    COMPONENT_CLASSES: ClassVar[set[str]] = {*DataTable.COMPONENT_CLASSES, "compose-table--link"}
    DEFAULT_CSS: ClassVar[str] = """
    /* Textual darkens the surface for its stripes: a black one shows none */
    ComposeTable > .datatable--even-row, ComposeTable:dark > .datatable--even-row {
        background: $foreground 6%;
    }
    ComposeTable > .compose-table--link {
        color: $text-primary;
        text-style: underline;
    }
    """
    BINDINGS: ClassVar[list[BindingType]] = [
        Binding("f2", "edit_row", "Edit"),
        Binding("space", "toggle_check", "Check", show=False),
        Binding("shift+space", "select_range", "Select up to", show=False),
        Binding("plus", "toggle_detail(True)", "Expand", show=False),
        Binding("minus", "toggle_detail(False)", "Collapse", show=False),
        Binding("shift+f10", "open_menu", "Menu", show=False),
    ]

    def __init__(self) -> None:
        super().__init__(cursor_type="row", show_cursor=False, zebra_stripes=True)
        self.selected_rows_changed: Signal[list[int]] = Signal()
        #: selecting several rows: the row a click or Enter adds (True) or removes
        self.row_toggled: Signal[int, bool] = Signal()
        #: selecting several rows: the row up to which the user extends the selection
        self.range_requested: Signal[int] = Signal()
        self.row_activated: Signal[int] = Signal()
        #: the user's gesture opened its row, which new rows moved: the selection says where
        self.selected_activated: SignalNoArgs = SignalNoArgs()
        #: the user's click expanded or collapsed its row, which new rows moved: as above
        self.selected_toggled: SignalNoArgs = SignalNoArgs()
        self.cell_edited: Signal[int, int, str] = Signal()
        self.header_clicked: Signal[int] = Signal()
        self.cell_clicked: Signal[int, int] = Signal()
        self.check_all_clicked: Signal[int] = Signal()
        self.detail_toggled: Signal[int] = Signal()
        self.row_menu_requested: Signal[int, Region] = Signal()
        #: the rows with a detail, and those expanded
        self.detail_rows: frozenset[int] = frozenset()
        self.expanded_rows: frozenset[int] = frozenset()
        self.editable_columns: list[int] = []
        #: what a click does beside selecting a row, instead of a double click
        self.click_action = ClickAction.NONE
        self.cell_widgets: dict[int, CellWidget] = {}
        #: the widget of each cell, by its row and column; `cell_widgets` are the columns'
        self.widget_of: Callable[[int, int], CellWidget | None] = lambda _row, _column: None
        #: the texts asking before a save path replaces a file (see `FILE_TEXTS`)
        self.file_texts: dict[str, str] = {}
        self._checked_columns: dict[int, bool | None] = {}
        #: the order that the next `fill` shows in the headers: a column, descending or not;
        #: None for the rows' own
        self.header_order: tuple[int, bool] | None = None
        self._selected_rows: list[int] = []
        self._is_multiple = False
        self._headers: list[str] = []
        self._rows: list[list[str]] = []
        #: changes with the rows' cells: a row a gesture pointed at may be elsewhere since
        self._version = 0
        #: the version at a double click's first click
        self._click_version = 0
        self._first_clicked = -1  # the row of a double click's first click
        self._first_on_widget = False  # it was on a cell's widget, and selected no row
        self._styles: dict[tuple[int, int], CellStyle] = {}
        self._row_headers: list[str] = []
        #: the style of the link cells drawn, None while none is: a new theme draws them again
        self._drawn_link_style: Style | None = None
        self._groups: list[HeaderGroup] = []
        #: in `filling_once`, whether a `fill` waits for its end; None outside
        self._waits_to_fill: bool | None = None

    def fill(
        self,
        headers: list[str],
        rows: list[list[str]],
        selected: list[int] | None = None,
        styles: dict[tuple[int, int], CellStyle] | None = None,
        row_headers: list[str] | None = None,
    ) -> None:
        """Rebuild the whole table, as plain text: a string cell would be read as markup.

        `selected` replaces the selected rows, which the rows replaced may no longer hold;
        `styles` how the cells look, by row and column, and `row_headers` the rows'
        headers, likewise.
        """
        if rows != self._rows:
            self._version += 1
        self._headers, self._rows = headers, rows
        if selected is not None:
            self._selected_rows = selected
        if styles is not None:
            self._styles = styles
        if row_headers is not None:
            self._row_headers = row_headers
        if self._waits_to_fill is not None:
            self._waits_to_fill = True
            return
        self._drawn_link_style = None
        self.clear(columns=True)
        self.header_height = 2 if len(self._groups) > 0 else 1
        if self._is_multiple:
            # a width of its own: `DataTable` measures every cell of a column again for each
            # one that gets narrower, so for each row unselected
            self.add_column(Text(""), width=Text(_CHECK).cell_len)
        self.add_columns(*(Text(label) for label in self._labels(headers)))
        covered = {
            (row + offset, column)
            for (row, column), style in self._styles.items()
            for offset in range(1, style.row_span)
        }
        widths = [0] * len(headers)
        widest_label = -1
        labelled: set[RowKey] = set()  # the row of the widest header, if any has one
        for row, cells in enumerate(rows):
            label = self._label(row)
            shown = [
                Text("") if (row, column) in covered else self._cell(row, column, cells)
                for column in range(len(headers))
            ]
            # a check of its own: `set_selected_rows` changes it in place
            check = [Text("")] if self._is_multiple else []
            key = self.add_row(*check, *shown, label=label)
            widths = list(map(max, widths, map(_width, shown)))
            if label is not None and _width(label) > widest_label:
                widest_label, labelled = _width(label), {key}
        # `DataTable` measures each cell of its new rows through Rich's console, more than half of
        # the time to show them: give it the same widths, and the widest row header to measure
        for shown_column, width in zip(self._shown_columns(), widths):
            shown_column.content_width = max(shown_column.content_width, width)
        self._new_rows.intersection_update(labelled)
        # clearing moved the cursor back to the first row
        self.set_selected_rows(self._selected_rows)

    @contextlib.contextmanager
    def filling_once(self) -> Iterator[None]:
        """Build the table once, at the end, however many times the block fills it."""
        self._waits_to_fill = False
        try:
            yield
        finally:
            waits, self._waits_to_fill = self._waits_to_fill, None
            if waits:
                self.fill(self._headers, self._rows)

    def _shown_columns(self) -> list[Column]:
        """Get the columns of `headers`, without the check's."""
        return list(self.columns.values())[1 if self._is_multiple else 0 :]

    def _label(self, row: int) -> Text | None:
        """Get a row's header: its detail's arrow, if a row has one, then its header text."""
        text = self._row_headers[row] if row < len(self._row_headers) else None
        if len(self.detail_rows) == 0:
            return None if text is None else Text(text)
        arrow = ("▾" if row in self.expanded_rows else "▸") if row in self.detail_rows else " "
        return Text(f"{arrow} {text or ''}".rstrip() or " ")

    def set_header_groups(self, groups: list[HeaderGroup]) -> None:
        self._groups = groups
        self.fill(self._headers, self._rows)

    def set_cell_widgets(self, widgets: dict[int, CellWidget]) -> None:
        self.cell_widgets = widgets
        self.fill(self._headers, self._rows)

    def set_checked_columns(self, checked: dict[int, bool | None]) -> None:
        """Show each check-all column's box: checked, unchecked or partly (None)."""
        if checked == self._checked_columns:
            return
        is_relabel = checked.keys() == self._checked_columns.keys()
        self._checked_columns = checked
        if not is_relabel:
            self.fill(self._headers, self._rows)
            return
        # as wide as before, a box for a box: relabelled in place, as rebuilding the table
        # would lose a click being handled, before the row it selects
        for column, label in zip(self._shown_columns(), self._labels(self._headers)):
            column.label = Text(label)
        self._clear_caches()
        self.refresh()

    def _widget(self, column: int, row: int | None = None) -> CellWidget | None:
        """Get a column's widget, or that of its cell in `row` (see `widget_of`)."""
        return self.cell_widgets.get(column) if row is None else self.widget_of(row, column)

    def _kind(self, column: int, row: int | None = None) -> CellKind | None:
        widget = self._widget(column, row)
        return None if widget is None else widget.kind

    def _style(self, row: int, column: int) -> CellStyle:
        return self._styles.get((row, column), PLAIN_CELL)

    def _cell(self, row: int, column: int, cells: list[str]) -> Text:
        """Show a cell: its mark, then its text or its widget's, as its style says."""
        content = self._content(row, column, cells)
        style = self._style(row, column)
        if style.badge is not None and self._widget(column, row) is None:
            content = Text.assemble((f" {content.plain} ", _BADGE_STYLES[style.badge]))
        if style.mark is not None:
            # a running mark stands still: Textual can't change a cell without drawing all those
            # shown again, 10 times a second
            glyph, mark_style = MARKS[style.mark]
            content = Text.assemble((glyph, mark_style), " ", content)
        if not style.is_enabled:
            content.stylize("dim")
        if style.background is not None:
            # under the mark's and the badge's colors, which keep theirs
            content.stylize_before(f"{style.text_color} on {style.background}")
        return content

    def _content(self, row: int, column: int, cells: list[str]) -> Text:
        """Show a cell's text, or its widget's."""
        text = cells[column] if column < len(cells) else ""
        widget = self._widget(column, row)
        if widget is None:
            return Text(text)
        if widget.kind is CellKind.CHECK_BOX:
            return Text(_BOXES[text.casefold() == "true"])
        if widget.kind is CellKind.COMBOBOX:
            return Text(f"{text} \u25be")
        if widget.kind is CellKind.BUTTON:
            return Text.assemble(text, " ", (f"[{widget.text}]", "bold"))
        if widget.kind.is_path:
            return Text.assemble(text, " ", ("[\u2026]", "bold"))
        self._drawn_link_style = self._link_style()
        return Text(text, style=self._drawn_link_style)

    def _link_style(self) -> Style:
        """Get the theme's style of a link cell; underlined alone before the table is styled."""
        return self.get_component_rich_style(
            "compose-table--link", partial=True, default=Style(underline=True)
        )

    @override
    def notify_style_update(self) -> None:
        super().notify_style_update()
        # the cells hold their style: link cells drawn before the table was styled, or in
        # another theme, are drawn again. Textual styles the component classes after this
        # call, so the check waits for it
        if self._drawn_link_style is not None:
            self.call_later(self._draw_links_again)

    def _draw_links_again(self) -> None:
        """Restyle the link cells when their style changed: not on the focus, rare."""
        drawn, style = self._drawn_link_style, self._link_style()
        if drawn is None or drawn == style:
            return
        # in place: rebuilding the table would move its cursor and scroll it back
        self._drawn_link_style = style
        for row in self.rows:
            for cell in self.get_row(row):
                if cell.style == drawn:
                    cell.style = style
        self._clear_caches()
        self.refresh()

    def _labels(self, headers: list[str]) -> list[str]:
        labels = [
            f"{_BOXES[self._checked_columns[column]]} {header}"
            if column in self._checked_columns
            else header
            for column, header in enumerate(headers)
        ]
        if self.header_order is None or self.header_order[0] >= len(headers):
            return self._grouped(labels)
        column, is_descending = self.header_order
        labels[column] = f"{labels[column]} {'▼' if is_descending else '▲'}"
        return self._grouped(labels)

    def _grouped(self, labels: list[str]) -> list[str]:
        """Put each group's text over its first column's label, on a line of its own."""
        if len(self._groups) == 0:
            return labels
        starts = {group.column: group.text for group in self._groups}
        return [f"{starts.get(column, '')}\n{label}" for column, label in enumerate(labels)]

    def on_data_table_header_selected(self, event: DataTable.HeaderSelected) -> None:
        column = event.column_index - (1 if self._is_multiple else 0)
        if column in self._checked_columns:
            self.check_all_clicked.emit(column)
        elif column >= 0:
            self.header_clicked.emit(column)

    def set_multiple_selection(self, *, is_multiple: bool) -> None:
        if is_multiple != self._is_multiple:
            self._is_multiple = is_multiple
            if len(self._selected_rows) > 0:
                self.show_cursor = True  # the keys act on its row at once
            self.fill(self._headers, self._rows)  # with or without the check column

    def set_selected_rows(self, rows: list[int]) -> None:
        self._selected_rows = rows
        if self._waits_to_fill:
            return  # shown with the rows
        if self._is_multiple:
            # a set: each row looks itself up, among up to all the rows
            selected = set(rows)
            # in place, drawn once: `update_cell_at` marks the whole table to draw again, for
            # each row a time that grows with the rows
            check_column = next(iter(self.columns))
            for row, key in enumerate(self.rows):
                self.get_cell(key, check_column).plain = _CHECK if row in selected else ""
            self._clear_caches()
            self.refresh()
            return
        self.show_cursor = len(rows) > 0
        if len(rows) > 0:
            self.move_cursor(row=rows[0], animate=False)

    def on_click(self, event: events.Click) -> None:
        # runs before `DataTable`'s own click handler, which only moves a shown cursor
        row = event.style.meta.get("row", -1)
        if row < 0:
            return
        if event.style.meta.get("column", 0) < 0 and row in self.detail_rows:
            # the row's header, its detail's arrow: `DataTable` doesn't select the row
            self.detail_toggled.emit(row)
            return
        column = event.style.meta.get("column", -1) - (1 if self._is_multiple else 0)
        takes_click = self._takes_click(row, column)
        if event.chain == 1:
            self._first_on_widget = takes_click
        if takes_click:
            self._click_widget(event, row, column)
        elif self._first_on_widget:
            event.prevent_default()  # the widget gone since, such as a button that it disabled
        else:
            self._click_row(event, row, column)

    def _click_row(self, event: events.Click, row: int, column: int) -> None:
        """Select the row clicked, then edit the cell or open the row, as the click asks."""
        version = self._version
        is_second = event.chain == _DOUBLE_CLICK and (
            row == self._first_clicked or version != self._click_version
        )
        if event.chain == 1:
            self._click_version, self._first_clicked = version, row
        is_typed = column in self._editable_columns(row=row)  # before the selection's callbacks
        self.show_cursor = True
        if self._is_multiple and event.shift:
            self.range_requested.emit(row)
        elif self._is_multiple and not is_second:
            self._toggle(row)  # once by a double click
        if not is_typed:
            self._open_clicked(event, row, version)
        elif event.chain == _DOUBLE_CLICK:
            if self._version == self._click_version:
                self._edit(row, column)
            else:
                event.prevent_default()  # new rows since its first click: another row's cell

    def _takes_click(self, row: int, column: int) -> bool:
        """Tell whether a click on a cell acts on its widget, not on its row."""
        kind = self._kind(column, row)
        if kind is None:
            return False
        if reports_click(kind):
            return self._style(row, column).is_enabled
        return column in self._editable_columns(kind=kind, row=row)

    def _click_widget(self, event: events.Click, row: int, column: int) -> None:
        """Act on a cell's widget: a button, a link, or one that edits its cell."""
        if self._is_multiple:
            self.show_cursor = True  # which selects nothing here
        else:
            event.prevent_default()  # `DataTable`'s click would move the cursor, which selects
        kind = self._kind(column, row)
        if kind is CellKind.CHECK_BOX:
            self._toggle_check(row, column)
        elif event.chain > 1:
            return  # a second click that came before the first one's screen opened
        elif kind is CellKind.COMBOBOX:
            self._pick(row, column)
        elif kind is not None and kind.is_path:
            self._browse(row, column)
        else:
            self.cell_clicked.emit(row, column)

    def _open_clicked(self, event: events.Click, row: int, version: int) -> None:
        """Act on the row clicked, as `click_action` says, if its rows are still those shown.

        `version` is the rows' version as the click came. When the click's selection, or its
        first click's, gave new rows, the click opens the row selected, and stops
        `DataTable`'s own click handler, which would select the row now under the pointer.
        """
        if self.click_action is not ClickAction.NONE:
            if event.chain == 1 and not (event.ctrl or event.shift):
                # selected first, as Enter does; `DataTable`'s click then moves no cursor
                self.move_cursor(row=row, animate=False)
                self._select(row)
                if not self._act(row, version):
                    event.prevent_default()
            elif self._version != self._click_version:
                event.prevent_default()  # its first click opened the row
        elif event.chain == _DOUBLE_CLICK and not self._activate(row, self._click_version):
            event.prevent_default()

    def _act(self, row: int, version: int) -> bool:
        """Open the row a click acted on, or expand it, as `_activate` says for opening."""
        if self.click_action is ClickAction.ACTIVATE:
            return self._activate(row, version)
        if self._version == version:
            self.detail_toggled.emit(row)  # the view ignores a row without a detail
            return True
        self.selected_toggled.emit()
        return False

    def _activate(self, row: int, version: int) -> bool:
        """Emit the row a gesture opened, or else where the selection moved it.

        Tell whether the row is still where the gesture pointed: new rows since may have
        moved it.
        """
        if self._version == version:
            self.row_activated.emit(row)
            return True
        self.selected_activated.emit()
        return False

    @override
    def check_action(self, action: str, parameters: tuple[object, ...]) -> bool | None:
        if action == "edit_row":
            is_editable = any(
                len(self._editable_columns(kind=kind)) > 0
                for kind in (None, CellKind.COMBOBOX, *_PATH_KINDS, CellKind.PATH_BY_KIND)
            )
            return is_editable and self.show_cursor
        if action == "toggle_check":
            # the cursor row's: `widget_of` may give a box to some rows only
            row = self.cursor_row
            return (
                self.show_cursor
                and row < len(self._rows)
                and len(self._editable_columns(kind=CellKind.CHECK_BOX, row=row)) > 0
            )
        return super().check_action(action, parameters)

    def action_toggle_detail(self, expand: bool) -> None:
        row = self.cursor_row
        if self.show_cursor and row in self.detail_rows and (row in self.expanded_rows) != expand:
            self.detail_toggled.emit(row)

    def action_open_menu(self) -> None:
        if not self.show_cursor:  # no row selected yet: the cursor shows none
            return
        row = self.cursor_row
        region = self.content_region
        header = self.header_height if self.show_header else 0
        top = region.y + header + row - round(self.scroll_y)
        # within the table, the row scrolled out of it or not
        top = min(max(top, region.y), region.bottom - 1)
        self.row_menu_requested.emit(row, Region(region.x, top, region.width, 1))

    def action_edit_row(self) -> None:
        row = self.cursor_row
        typed = self._typed_columns(row)
        if len(typed) > 0:
            self._edit(row, typed[0])
        else:
            picked = self._editable_columns(kind=CellKind.COMBOBOX, row=row)
            if len(picked) > 0:
                self._pick(row, picked[0])

    def action_toggle_check(self) -> None:
        # one at least, as `check_action` found
        checked = self._editable_columns(kind=CellKind.CHECK_BOX, row=self.cursor_row)
        self._toggle_check(self.cursor_row, checked[0])

    def _editable_columns(self, kind: CellKind | None = None, row: int | None = None) -> list[int]:
        """Get the `editable_columns` whose cells show `kind`, in order: typed in if None.

        Those whose cell in `row`, if given, isn't disabled, and shows `kind` in that row.
        """
        return sorted(
            column
            for column in set(self.editable_columns)
            if 0 <= column < len(self._headers)
            and self._kind(column, row) is kind
            and (row is None or self._style(row, column).is_enabled)
        )

    def _typed_columns(self, row: int) -> list[int]:
        """Get the `editable_columns` the user types in, in `row`: plain ones and paths."""
        kinds = (None, *_PATH_KINDS)
        return sorted(
            column for kind in kinds for column in self._editable_columns(kind=kind, row=row)
        )

    def _set_cell(self, row: int, column: int, text: str) -> None:
        """Show a cell the user changed and emit it; its row is one of the rows shown."""
        self._rows = rows = replace_cell(self._rows, row, column, text)
        # first: a cell's widget may follow the edit once applied
        self.cell_edited.emit(row, column, text)
        if self._rows is not rows:
            return  # answered with other rows, already shown
        check = 1 if self._is_multiple else 0
        # the whole row: a path cell's widget may follow the kind this cell gives
        for shown in range(len(self._headers)):
            self.update_cell_at(
                Coordinate(row, shown + check),
                self._cell(row, shown, self._rows[row]),
                update_width=True,
            )

    def _toggle_check(self, row: int, column: int) -> None:
        assert row < len(self._rows)  # a row clicked, or the cursor's, shown only on a row
        cells = self._rows[row]
        is_checked = (cells[column] if column < len(cells) else "").casefold() == "true"
        self._set_cell(row, column, CHECKED_TEXTS[not is_checked])

    def _pick(self, row: int, column: int) -> None:
        assert row < len(self._rows)  # see `_toggle_check`
        cells = self._rows[row]
        text = cells[column] if column < len(cells) else ""
        widget = self._widget(column, row)
        assert widget is not None  # a combobox's cell, clicked as one
        options = list(widget.options)
        picker = ComposeOptionPicker([*options, *([] if text in options else [text])], text)

        def apply(picked: str | None) -> None:
            # the rows the picker was opened on, or the edit would land on another row
            if picked is not None and picked != text and self._rows is rows:
                self._set_cell(row, column, picked)

        rows = self._rows
        self.app.push_screen(picker, apply)

    def _browse(self, row: int, column: int) -> None:
        """Pick a path from the cell's, then the cell's text: a file's, a folder's, or one to save.

        A file to save that exists is picked once the user agrees to replace it, with
        `confirms_overwrite`; nothing is written.
        """
        assert row < len(self._rows)  # see `_toggle_check`
        cells = self._rows[row]
        text = cells[column] if column < len(cells) else ""
        widget = self._widget(column, row)
        assert widget is not None  # a path's cell, clicked as one

        def take(picked: Path | None) -> None:
            shown = None if picked is None else widget.path_text(picked)
            # the rows the picker was opened on, or the edit would land on another row
            if shown is not None and shown != text and self._rows is rows:
                self._set_cell(row, column, shown)

        def apply(picked: Path | None) -> None:
            if picked is None or widget.kind is not CellKind.SAVE_PATH:
                take(picked)
                return
            picked = with_extension(picked, widget.extensions)
            if not widget.confirms_overwrite or not picked.exists():
                take(picked)
                return
            question = ReplaceFileScreen(
                self.file_texts.get("replace_question", "{name}").format(name=picked.name),
                self.file_texts.get("replace", ""),
                self.file_texts.get("cancel", ""),
            )
            self.app.push_screen(
                question, lambda is_replaced: take(picked if is_replaced else None)
            )

        rows = self._rows
        path = str(widget.path(text)) if text.strip() != "" else ""
        start = widget.start_folder()
        picker: FileOpen | SelectDirectory | FileSave
        if widget.kind is CellKind.FOLDER_PATH:
            picker = folder_picker(path, widget.text, start)
        elif widget.kind is CellKind.SAVE_PATH:
            picker = save_picker(path, widget.extensions, widget.text, start)
        else:
            picker = file_picker(path, widget.extensions, widget.text, start)
        self.app.push_screen(picker, apply)

    def _edit(self, row: int, focused: int) -> None:
        assert row < len(self._rows)  # see `_toggle_check`
        cells = self._rows[row]
        editor = ComposeRowEditor(
            {
                column: (self._headers[column], cells[column] if column < len(cells) else "")
                for column in self._typed_columns(row)
            },
            focused,
        )

        def apply(texts: dict[int, str] | None) -> None:
            # the rows the editor was opened on, or the edit would land on another row
            if texts is None or self._rows is not rows:
                return
            at: int | None = row
            current = list(cells)
            for column, text in texts.items():
                # an app answering an edit with fewer rows leaves none to edit
                if at is None or text == (current[column] if column < len(current) else ""):
                    continue
                self._set_cell(at, column, text)
                edited = replace_cell([current], 0, column, text)[0]
                at, current = self._follow(at, current, edited)

        rows = self._rows
        self.app.push_screen(editor, apply)

    def _follow(
        self, row: int, before: list[str], edited: list[str]
    ) -> tuple[int | None, list[str]]:
        """Find a record after a cell's edit, which its callbacks may have moved or refused.

        Rows have no identity but their cells. Get its row and its cells, None if it's gone.
        """
        at_row = list(self._rows[row]) if row < len(self._rows) else None
        if at_row == edited:
            return row, edited
        if at_row == before:  # refused: the next cells are still its own
            return row, before
        for moved, cells in enumerate(self._rows):
            if list(cells) == edited:
                return moved, edited
        return None, edited

    @override
    def action_select_cursor(self) -> None:
        version = self._version
        if self._is_multiple and self.show_cursor:
            self._toggle(self.cursor_row)
        self.show_cursor = True
        super().action_select_cursor()
        if self.cursor_row < self.row_count:
            # selected now, not on `DataTable`'s message, so before it's activated
            self._select(self.cursor_row)
            self._activate(self.cursor_row, version)  # Enter has moved the cursor already

    def action_select_range(self) -> None:
        if self._is_multiple and self.show_cursor and self.cursor_row < self.row_count:
            self.range_requested.emit(self.cursor_row)

    def on_data_table_row_highlighted(self, event: DataTable.RowHighlighted) -> None:
        self._select(event.cursor_row)

    def on_data_table_row_selected(self, event: DataTable.RowSelected) -> None:
        self._select(event.cursor_row)

    def _select(self, row: int) -> None:
        # selecting several rows, only a click or Enter selects, never moving the cursor
        if self._is_multiple:
            return
        # a message about a cursor since moved (e.g. by `fill`) or still hidden is stale
        if self.show_cursor and row == self.cursor_row and self._selected_rows != [row]:
            self._selected_rows = [row]
            self.selected_rows_changed.emit([row])

    def _toggle(self, row: int) -> None:
        if row >= self.row_count:
            return
        selected = set(self._selected_rows) ^ {row}
        self._selected_rows = sorted(selected)
        self._show_checked(row, selected)
        self.row_toggled.emit(row, row in selected)
        self.selected_rows_changed.emit(self._selected_rows)

    def _show_checked(self, row: int, selected: set[int]) -> None:
        """Show `row`'s check mark if it's among the `selected` rows, else none."""
        check = _CHECK if row in selected else ""
        self.update_cell_at(Coordinate(row, 0), Text(check))
