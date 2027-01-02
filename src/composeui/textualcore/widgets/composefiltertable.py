from __future__ import annotations

from typing import TYPE_CHECKING, Callable

from textual.binding import Binding
from textual.containers import Horizontal, HorizontalScroll, Vertical
from textual.content import Content
from textual.screen import Screen
from textual.widget import Widget
from textual.widgets import Button, Input, Select, Static
from typing_extensions import override

from composeui.core._userchanges import take_filter
from composeui.core.backend import SignalNoArgs, split_pattern
from composeui.core.signal import Signal
from composeui.textualcore.widgets.composeenlarge import Enlargeable
from composeui.textualcore.widgets.composesearchinput import CLEAR, ComposeSearchInput
from composeui.textualcore.widgets.composetable import ComposeTable

if TYPE_CHECKING:
    from textual.app import ComposeResult
    from textual.dom import DOMNode
    from textual.widget import AwaitMount


#: a chip's remove button: a multiplication sign, as a close button often is
REMOVE = "\u00d7"
#: after a chip's text: a pencil, as its click edits the filter
EDIT = "\u270e"
#: the class of a table whose parent is as tall as its content, such as a page or a column
IN_COLUMN = "-in-column"


class _ValueInput(Input):
    """The filter editor's value field: Escape closes the editor."""

    BINDINGS = [Binding("escape", "close_editor", "Close", show=False)]  # noqa: RUF012 (Textual's class variable)

    def __init__(self) -> None:
        super().__init__(compact=True)
        self.escaped = SignalNoArgs()

    def action_close_editor(self) -> None:
        self.escaped.emit()


class ComposeFilterChip(Horizontal):
    """A filter, as its column's header then its text, opening it, and a button removing it.

    The pencil after the text and the tooltip say a click edits it.
    """

    DEFAULT_CSS = """
    ComposeFilterChip {
        width: auto;
        height: 1;
        margin-right: 1;
    }
    """

    def __init__(self, column: int, text: str, edit_text: str, remove_text: str) -> None:
        super().__init__()
        self.column = column
        self.open_button = Button(
            Content(f"{text} {EDIT}"),
            compact=True,
            classes="chip-text",
            tooltip=Content(edit_text),
        )
        self.remove_button = Button(
            REMOVE, compact=True, classes="chip-remove", tooltip=Content(remove_text)
        )

    @override
    def compose(self) -> ComposeResult:
        yield self.open_button
        yield self.remove_button


class ComposeFilterBar(Horizontal):
    """A table's filter bar, on one line: a search, the filters as chips, the rows shown.

    The chips scroll sideways when they don't fit.

    "+ Filter" opens an editor in the bar, of a column, a value and an Add button, and in
    a text column a toggle (`pattern`, primary while on) making the value a regular
    expression. Enter or Add adds the filter, unless `check` says why its value can't
    filter, marking the value field `-invalid` with the reason as its tooltip. Escape
    closes it. While the search holds text, a button after it, or Escape in it, empties it.
    A chip's text opens the editor on its filter, its remove button removes it. The signals
    emit only for the user: `search_edited` the text typed (see `ComposeSearchInput`),
    `filter_added` a column and its text, `filter_removed` a column, and `filters_cleared`.
    """

    DEFAULT_CSS = """
    ComposeFilterBar {
        height: 1;
        margin-bottom: 1;
        & > Input#search {
            width: 20;
            margin-right: 1;
        }
        & > Button#clear-search {
            min-width: 1;
        }
        & > Select {
            width: 28;
        }
        & > Input#value {
            width: 20;
        }
        & > Button {
            margin-right: 1;
        }
        /* the chips take the room left, scrolling: Textual lays nothing out wrapping */
        & > HorizontalScroll#chips {
            width: 1fr;
            height: 1;
            scrollbar-size-horizontal: 0;
        }
        & > Static#count {
            width: auto;
            color: $text-muted;
        }
    }
    """

    def __init__(self) -> None:
        super().__init__()
        #: why a column's text can't filter it, or None if it can
        self.check: Callable[[int, str], str | None] = lambda _column, _text: None
        #: a hint at what filters a column, as a regular expression or not
        self.placeholder: Callable[[int, bool], str] = lambda _column, _is_pattern: ""
        #: whether a regular expression filters a column
        self.takes_pattern: Callable[[int], bool] = lambda _column: False
        self.filter_added: Signal[int, str] = Signal()
        self.filter_removed: Signal[int] = Signal()
        self.filters_cleared: SignalNoArgs = SignalNoArgs()
        self._texts: dict[str, str] = {}
        self._filters: list[tuple[int, str, str, str]] = []
        #: the column whose chip takes the focus once shown, its filter just added
        self.focused_chip: int | None = None
        self.search = ComposeSearchInput(id="search")
        self.search_edited = self.search.search_edited
        self.clear_search = Button(CLEAR, id="clear-search", compact=True)
        self.clear_search.display = False
        self.add_filter = Button("", id="add-filter", compact=True)
        self.column: Select[int] = Select([], id="column", compact=True, allow_blank=True)
        self.pattern = Button(".*", id="pattern", compact=True)
        self.value = _ValueInput()
        self.value.id = "value"
        self.value.escaped.connect(self.close_editor)
        self.add = Button("", id="add", compact=True)
        self.chips = HorizontalScroll(id="chips")
        self.clear = Button("", id="clear", compact=True)
        self.count = Static("", id="count", markup=False)
        self._columns: list[tuple[int, str]] = []
        self.close_editor()

    @override
    def compose(self) -> ComposeResult:
        yield self.search
        yield self.clear_search
        yield self.add_filter
        yield self.column
        yield self.pattern
        yield self.value
        yield self.add
        yield self.chips
        yield self.clear
        yield self.count

    def on_mount(self) -> None:
        self._offer_columns()
        self._show_chips()

    def set_texts(self, texts: dict[str, str]) -> None:
        self._texts = texts
        self.search.placeholder = texts.get("search", "")
        self.clear_search.tooltip = Content(texts.get("clear_search", ""))
        self.add_filter.label = Content(texts.get("add_filter", ""))
        self.add.label = Content(texts.get("add", ""))
        self.clear.label = Content(texts.get("clear", ""))
        self.column.tooltip = Content(texts.get("column", ""))
        self.pattern.tooltip = Content(texts.get("pattern", ""))
        self.value.tooltip = None
        self._show_chips()

    def set_columns(self, columns: list[tuple[int, str]]) -> None:
        """Offer `columns`, each its index and its header, in the editor."""
        self._columns = columns
        self._offer_columns()

    def _offer_columns(self) -> None:
        """Offer the columns, the one picked still picked, else the first."""
        selected = self.column.value
        self.column.set_options((Content(header), column) for column, header in self._columns)
        columns = [column for column, _ in self._columns]
        if selected in columns:
            self.column.value = selected
        elif len(columns) > 0:
            self.column.value = columns[0]

    def set_search(self, text: str) -> None:
        self.search.set_search(text)
        self.clear_search.display = text != ""

    def set_filters(self, filters: list[tuple[int, str, str, str]]) -> None:
        """Show each filter as a chip: its column, the chip's text, the text typed, the header."""
        self._filters = filters
        self._show_chips()

    def set_count(self, text: str) -> None:
        self.count.update(text)
        self.count.display = text != ""

    def open_editor(self, column: int | None = None, text: str = "") -> None:
        if column is not None and self.is_mounted:
            self.column.value = column
        text, is_pattern = split_pattern(text)
        self.set_pattern(is_pattern=is_pattern)
        with self.value.prevent(Input.Changed):
            self.value.value = text
        self.mark_invalid(None)
        for widget in (self.column, self.value, self.add):
            widget.display = True
        self.add_filter.display = False
        self._show_placeholder()
        self.value.focus()

    def close_editor(self) -> None:
        had_focus = self.value.has_focus
        for widget in (self.column, self.pattern, self.value, self.add):
            widget.display = False
        self.add_filter.display = True
        if had_focus:
            self.add_filter.focus()

    def is_pattern(self) -> bool:
        """Tell whether the value is a regular expression: the toggle is on."""
        return self.pattern.variant == "primary"

    def set_pattern(self, *, is_pattern: bool) -> None:
        self.pattern.variant = "primary" if is_pattern else "default"
        self._show_placeholder()

    def is_editing(self) -> bool:
        return bool(self.value.display)

    def on_input_changed(self, event: Input.Changed) -> None:
        event.stop()
        if event.input is self.search:
            # the field's text now, not the message's: the app may have set another since
            self.clear_search.display = self.search.value != ""

    def on_input_submitted(self, event: Input.Submitted) -> None:
        event.stop()
        if event.input is self.value:
            self._add()

    def on_select_changed(self, event: Select.Changed) -> None:
        event.stop()
        self._show_placeholder()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        event.stop()
        button = event.button
        if button is self.clear_search:
            self.search.value = ""  # searches at once, as the value is empty
            self.search.focus()
        elif button is self.add_filter:
            self.open_editor()
        elif button is self.add:
            self._add()
        elif button is self.pattern:
            self.set_pattern(is_pattern=not self.is_pattern())
        elif button is self.clear:
            self.filters_cleared.emit()
        else:  # a chip's
            chip = button.parent
            assert isinstance(chip, ComposeFilterChip)
            if button is chip.remove_button:
                self.filter_removed.emit(chip.column)
            else:
                typed = next(
                    typed for column, _, typed, _ in self._filters if column == chip.column
                )
                self.open_editor(chip.column, typed)

    def _show_chips(self) -> None:
        self.clear.display = len(self._filters) >= 2  # noqa: PLR2004 (a clear button for two filters or more)
        if not self.is_mounted:
            return
        self.chips.remove_children()
        remove, edit = self._texts.get("remove", "{header}"), self._texts.get("edit", "{header}")
        chips = [
            ComposeFilterChip(
                column, text, edit.format(header=header), remove.format(header=header)
            )
            for column, text, _typed, header in self._filters
        ]
        self.chips.mount_all(chips)
        for chip in chips:
            if chip.column == self.focused_chip:
                self.call_after_refresh(chip.open_button.focus)
        self.focused_chip = None

    def _add(self) -> None:
        column = self.column.value
        if not isinstance(column, int):
            return
        take_filter(self, column, self.value.value, is_pattern=self.is_pattern())

    def mark_invalid(self, reason: str | None) -> None:
        self.value.set_class(reason is not None, "-invalid")
        self.value.tooltip = None if reason is None else Content(reason)

    def _show_placeholder(self) -> None:
        column = self.column.value
        if not isinstance(column, int):
            self.value.placeholder = ""
            return
        # a toggle only where a regular expression filters, while editing
        takes_pattern = self.takes_pattern(column)
        self.pattern.display = takes_pattern and bool(self.value.display)
        self.value.placeholder = self.placeholder(column, takes_pattern and self.is_pattern())


class FittedTable(Enlargeable, Vertical):
    """A table under its filter bar, no taller than the room that the user sees at once.

    The user then sees the table's headers and its last rows by scrolling the table alone. CSS
    can't say that height: a page measures what it holds before it knows its own height, and a
    share of a parent as tall as its content differs between the two. So each layout of the
    screen, such as after a resize, fits the table again.
    """

    table: Widget

    def __init__(self, table: Widget) -> None:
        super().__init__()
        self.bar = ComposeFilterBar()
        self.bar.display = False
        self.table = table
        #: the most lines of the table, its headers included, when the app sets them
        self._most_lines: int | None = None
        #: the most lines that the table now has, None: its CSS's
        self._fitted_lines: int | None = None

    # Textual runs a message's handler of each class of the MRO: `Enlargeable`'s runs too
    @override
    def on_mount(self) -> None:
        self.set_class(_is_auto(self.parent), IN_COLUMN)
        self.screen.screen_layout_refresh_signal.subscribe(self, lambda _screen: self.fit())

    def set_most_lines(self, lines: int | None) -> None:
        """Show at most `lines` of the table, its headers included; None: those that fit."""
        self._most_lines = lines
        self.fit()

    def fit(self) -> None:
        """Give the table the most height that it can take in its place."""
        lines = self._most_lines
        if lines is None and self.is_attached and not self.is_maximized:
            lines = self._room()
        if lines != self._fitted_lines:  # else, each layout would ask for another
            self._fitted_lines = lines
            self.table.styles.max_height = lines

    def _room(self) -> int:
        """Get the lines left to the table where the user sees it whole."""
        place: DOMNode | None = self
        node: DOMNode | None = self
        limits: list[int] = []
        # the nearest with a height of its own, past each one as tall as its content: in a
        # splitter, which gives it its height, this widget itself
        while node is not None and not isinstance(node, Screen):
            height = node.styles.height
            if height is not None and height.is_cells:
                break
            if _is_auto(node):
                place = node.parent
                limits.extend(_most_lines(node))
            node = node.parent
        assert isinstance(place, Widget)  # mounted in a screen
        lines = min([place.scrollable_content_region.height, *limits])
        if self.bar.display:
            lines -= self.bar.outer_size.height + self.bar.styles.margin.height
        return max(lines, 2)  # the headers and a row


def _is_auto(node: DOMNode | None) -> bool:
    """Tell whether `node` is as tall as its content, such as a page or a column."""
    height = None if node is None else node.styles.height
    return height is not None and height.is_auto


def _most_lines(node: DOMNode) -> list[int]:
    """Get the most lines that `node` shows of its content, such as a dialog; [] without limit."""
    most = node.styles.max_height
    if most is None or not isinstance(node, Widget) or not isinstance(node.parent, Widget):
        return []
    # a dialog's title and buttons stay over its content
    docked = sum(
        child.outer_size.height + child.styles.margin.height
        for child in node.displayed_children
        if child.styles.is_docked
    )
    return [int(most.resolve(node.parent.size, node.screen.size)) - node.gutter.height - docked]


class ComposeFilterTable(FittedTable):
    """A table of text under its filter bar, which shows only while a column filters.

    When the filters hide every row, `empty` says so under the headers. Under the table,
    `details` holds the details of the rows expanded (see `show_details`).
    """

    table: ComposeTable

    DEFAULT_CSS = """
    ComposeFilterTable {
        height: auto;
        /* until `fit`, after the first layout */
        & > ComposeTable {
            max-height: 100vh;
        }
        &.-maximized > ComposeTable {
            max-height: 100%;
        }
        & > Static.empty {
            color: $text-muted;
            text-align: center;
            width: 1fr;
        }
        & > .details {
            height: auto;
        }
        & .detail {
            height: auto;
            margin-top: 1;
            & > Static.detail-title {
                text-style: bold;
            }
        }
    }
    """

    def __init__(self) -> None:
        super().__init__(ComposeTable())
        self.empty = Static("", classes="empty", markup=False)
        self.empty.display = False
        self.details = Vertical(classes="details")
        #: the box of each detail's widget mounted, under its title
        self._boxes: dict[Widget, Vertical] = {}
        # each box's title: a box mounted may not have mounted its children yet
        self._titles: dict[Widget, Static] = {}

    @override
    def compose(self) -> ComposeResult:
        yield self.bar
        yield self.table
        yield self.empty
        yield self.details

    def show_details(
        self, details: list[tuple[str, Widget]], built: list[Widget]
    ) -> list[tuple[Widget, AwaitMount]]:
        """Show each detail's widget under its title, in order, and hide the others.

        A detail's widget stays mounted while hidden: its row may expand again. One that
        isn't among the details `built` since is removed. Get the widgets mounted since,
        with their mounting.
        """
        for widget, box in list(self._boxes.items()):
            if widget not in built:  # its record is gone
                box.remove()
                del self._boxes[widget]
                del self._titles[widget]
        shown = {widget for _title, widget in details}
        for widget, box in self._boxes.items():
            box.display = widget in shown
        mounted: list[tuple[Widget, AwaitMount]] = []
        previous: Vertical | None = None
        for title, widget in details:
            held = self._boxes.get(widget)
            if held is not None:
                box = held
                self._titles[widget].update(title)
                children = list(self.details.children)
                place = 0 if previous is None else children.index(previous) + 1
                if children.index(held) != place:
                    self.details.move_child(held, before=children[place])
            else:
                self._titles[widget] = Static(title, classes="detail-title", markup=False)
                box = Vertical(self._titles[widget], widget, classes="detail")
                self._boxes[widget] = box
                if previous is None:
                    mounting = self.details.mount(box, before=0)
                else:
                    mounting = self.details.mount(box, after=previous)
                mounted.append((widget, mounting))
            previous = box
        return mounted
