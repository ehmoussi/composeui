"""A list of check boxes for a choice of several values: a search, a check-all box, the list."""

from __future__ import annotations

from typing import TYPE_CHECKING, Optional

from rich.cells import cell_len
from textual.containers import Vertical
from textual.content import Content
from textual.widgets import Checkbox, Input, SelectionList
from textual.widgets.selection_list import Selection
from typing_extensions import override

from composeui.core.signal import Signal
from composeui.textualcore.widgets.composecollapsible import ComposeCollapsible
from composeui.textualcore.widgets.composeflow import ComposeFlow, at_most
from composeui.textualcore.widgets.composeinput import FramedInput
from composeui.textualcore.widgets.togglebuttons import WholeCheckbox

if TYPE_CHECKING:
    from collections.abc import Iterable

    from textual.app import ComposeResult
    from textual.geometry import Size

    from composeui.core.backend import ChoicesShown


#: what a choice shows around its label in the list, in columns: its box and a space after it,
#: then the list's border and padding on each side. The scroll bar takes more
_AROUND_LISTED = 8
#: what it shows around its label in the row: its box, a space on each side of the label, and
#: the margin after it
_AROUND_IN_ROW = 7
#: the border and the padding of the row, and those of the search field
_FRAME = 4
#: what the check-all box shows around its label: its mark, a space on each side of the label,
#: then its padding and its border
_AROUND_CHECK_ALL = 9
#: the indent of a drop-down list's choices
_INDENT = 3
#: what a drop-down list's title shows around its text: its arrow, a space, and its padding
_AROUND_TITLE = 4


class ComposeCheckAll(WholeCheckbox):
    """A check box that also shows partly checked, its mark a dash: a check-all box's."""

    DEFAULT_CSS = """
    ComposeCheckAll {
        &, &:focus {
            border: blank;
            background: transparent;
            background-tint: transparent;
        }
    }
    ComposeCheckAll.-partly > .toggle--button {
        color: $success;
    }
    """

    def __init__(self) -> None:
        super().__init__()
        self.clicked: Signal[bool] = Signal()

    def set_checked(self, is_checked: Optional[bool]) -> None:
        """Show the box checked, unchecked, or partly (None)."""
        is_partly = is_checked is None
        self.BUTTON_INNER = "-" if is_partly else "X"
        self.set_class(is_partly, "-partly")
        with self.prevent(Checkbox.Changed):
            self.value = is_checked is True
        self.refresh()

    def on_checkbox_changed(self, event: Checkbox.Changed) -> None:
        event.stop()
        self.clicked.emit(event.value)


class _ChoiceBox(WholeCheckbox):
    """A choice's check box in a row of them, which knows its choice's key."""

    def __init__(self, key: str, label: str, *, is_checked: bool) -> None:
        super().__init__(Content(label), is_checked)
        self.key = key


class ComposeCheckList(Vertical):
    """A list of check boxes, with a search field and a check-all box above it.

    The choices are one above the other in a `SelectionList`, or side by side
    (`set_vertical`), check boxes wrapping onto the next line when the row is full.
    Its signals report only what the user does: `toggled` a choice's key and its new
    state, `all_clicked` the check-all box's new state, `searched` the search's text.
    """

    # a form row's field while the row is invalid (see `ROW_INVALID_CLASS`): the list's border
    DEFAULT_CSS = """
    ComposeCheckList {
        height: auto;
        /* else a row or a column without a share takes all its room, not the content's */
        &, & > * {
            expand: optimal;
        }
    }
    ComposeCheckList > SelectionList {
        height: auto;
        max-height: 12;
        border: round $frame;
        background: transparent;
        &:focus {
            border: round $foreground;
            background-tint: transparent;
        }
    }
    ComposeCheckList > ComposeFlow {
        display: none;
        max-height: 12;
        overflow-y: auto;
        /* framed as the list and a radio set: an invalid row only changes its color */
        border: round $frame;
        padding: 0 1;
    }
    ComposeCheckList.-horizontal > SelectionList {
        display: none;
    }
    ComposeCheckList.-horizontal > ComposeFlow {
        display: block;
    }
    ComposeCheckList > ComposeFlow > Checkbox {
        border: none;
        padding: 0;
        margin-right: 2;
        /* one line each, as a radio set's buttons: the focus shows on the label */
        &:focus {
            border: none;
        }
    }
    ComposeCheckList.-row-invalid > SelectionList, ComposeCheckList.-row-invalid > ComposeFlow {
        border: round $error 60%;
        &:focus {
            border: round $error;
        }
    }
    """

    def __init__(self) -> None:
        super().__init__()
        self.search_input = FramedInput()
        self.check_all = ComposeCheckAll()
        self.choices: SelectionList[str] = SelectionList()
        #: the choices side by side, while the list is horizontal
        self.row = ComposeFlow()
        self.toggled: Signal[str, bool] = Signal()
        self.searched: Signal[str] = Signal()
        self.all_clicked = self.check_all.clicked
        #: the columns of its labels, those that the search hides too: the longest, and all
        self._longest_label = 0
        self._all_labels = 0
        self._rows: list[tuple[str, str]] = []
        self._row_keys: list[tuple[str, str]] = []
        #: the boxes of the row, in order: not a query, which finds those being removed too
        self.row_boxes: list[_ChoiceBox] = []
        self._shown: Optional[ChoicesShown] = None

    @override
    def compose(self) -> ComposeResult:
        yield self.search_input
        yield self.check_all
        yield self.choices
        yield self.row

    @property
    def is_vertical(self) -> bool:
        return not self.has_class("-horizontal")

    def set_vertical(self, is_vertical: bool) -> None:
        """Show the choices one above the other, or side by side."""
        if is_vertical == self.is_vertical:
            return
        self.set_class(not is_vertical, "-horizontal")
        # its renderer shows the choices first: `values` comes before `orientation`
        assert self._shown is not None
        self.show(self._shown)  # in the other widget, which still shows older choices

    def set_labels(self, labels: Iterable[str]) -> None:
        """Count the columns of all the choices' labels, whichever ones the search shows."""
        lengths = [cell_len(label) for label in labels]
        self._longest_label = max(lengths, default=0)
        self._all_labels = sum(length + _AROUND_IN_ROW for length in lengths)
        self.refresh(layout=True)

    @override
    def get_content_width(self, container: Size, viewport: Size) -> int:
        """Get the columns that all it can show needs, or its room.

        Not those of what it shows: its width would change at each key typed in the search.
        Nor those that its children measure: a list just added to a page has none yet.
        """
        if self.is_vertical:
            # room for the scroll bar, which the search can hide
            scroll_bar = self.choices.styles.scrollbar_size_vertical
            width = self._longest_label + _AROUND_LISTED + scroll_bar
        else:
            width = self._all_labels + _FRAME
        if self.search_input.display:
            width = max(width, cell_len(self.search_input.placeholder) + _FRAME)
        if self.check_all.display:
            width = max(width, cell_len(self.check_all.label.plain) + _AROUND_CHECK_ALL)
        return at_most(width, container)

    def show(self, shown: ChoicesShown) -> None:
        """Show the choices that the search shows, and which are checked."""
        self._shown = shown
        if self.is_vertical:
            self._show_in_list(shown)
        else:
            self._show_in_row(shown)
        self.check_all.set_checked(shown.all_checked)

    def _show_in_row(self, shown: ChoicesShown) -> None:
        rows = [(key, label) for key, label, _is_checked in shown.options]
        with self.prevent(Checkbox.Changed):
            if rows != self._row_keys:
                self._row_keys = rows
                self.row.remove_children()
                self.row_boxes = [
                    _ChoiceBox(key, label, is_checked=is_checked)
                    for key, label, is_checked in shown.options
                ]
                self.row.mount_all(self.row_boxes)
            else:
                for box, (_key, _label, is_checked) in zip(self.row_boxes, shown.options):
                    box.value = is_checked

    def _show_in_list(self, shown: ChoicesShown) -> None:
        # the labels too: an int's key is its position, which new values keep
        rows = [(key, label) for key, label, _is_checked in shown.options]
        with self.prevent(SelectionList.SelectedChanged):
            if rows != self._rows:
                self._rows = rows
                self.choices.clear_options()
                self.choices.add_options(
                    [
                        Selection(Content(label), key, initial_state=is_checked)
                        for key, label, is_checked in shown.options
                    ]
                )
            else:
                for key, _label, is_checked in shown.options:
                    if is_checked:
                        self.choices.select(key)
                    else:
                        self.choices.deselect(key)

    def set_search(self, text: str) -> None:
        if self.search_input.value != text:
            with self.prevent(Input.Changed):
                self.search_input.value = text

    def set_search_text(self, text: str) -> None:
        """Show `text` while the search is empty."""
        self.search_input.placeholder = text
        self.refresh(layout=True)  # its width counts it

    def on_selection_list_selection_toggled(
        self, event: SelectionList.SelectionToggled[str]
    ) -> None:
        event.stop()
        key = event.selection.value
        self.toggled.emit(key, key in self.choices.selected)

    def on_checkbox_changed(self, event: Checkbox.Changed) -> None:
        # a choice's box in the row: the check-all box stops its own
        event.stop()
        box = event.checkbox
        assert isinstance(box, _ChoiceBox)
        # a click reported late: the box may be gone with choices that the app changed, or
        # show what the app set since, as `event.value` doesn't
        if box in self.row_boxes:
            self.toggled.emit(box.key, box.value)

    def on_input_changed(self, event: Input.Changed) -> None:
        event.stop()
        self.searched.emit(event.value)


class ComposeMultiComboBox(ComposeCollapsible):
    """A drop-down list of check boxes: a collapsible titled with the choice's summary."""

    # a form row's field while the row is invalid (see `ROW_INVALID_CLASS`)
    DEFAULT_CSS = """
    ComposeMultiComboBox {
        height: auto;
        /* else a row or a column without a share takes all its room, not the content's */
        &, & > Contents {
            expand: optimal;
        }
    }
    ComposeMultiComboBox.-row-invalid {
        border: round $error 60%;
    }
    ComposeMultiComboBox > CollapsibleTitle {
        max-width: 100%;
        text-wrap: nowrap;
        text-overflow: ellipsis;
    }
    """

    def __init__(self) -> None:
        self.check_list = ComposeCheckList()
        #: the texts that its title can show, other than a choice's label
        self._title_texts: list[str] = []
        super().__init__(self.check_list)

    def set_title_texts(self, texts: list[str]) -> None:
        """Keep room for the texts that the title can show, other than a choice's label."""
        self._title_texts = texts
        self.refresh(layout=True)

    @override
    def get_content_width(self, container: Size, viewport: Size) -> int:
        """Get the columns that it needs open, also while it's closed, or its room.

        Else it would move the widgets next to it each time it opens, or its choice changes.
        """
        listed = self.check_list.get_content_width(container - (_INDENT, 0), viewport) + _INDENT
        titles = max(map(cell_len, (self.title, *self._title_texts)))
        return at_most(max(listed, titles + _AROUND_TITLE), container)
