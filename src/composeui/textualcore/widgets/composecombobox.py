from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Generic, Optional, TypeVar, cast

from rich.cells import cell_len
from textual import on
from textual.content import Content
from textual.message import Message
from textual.widgets import OptionList, Select, Static
from textual.widgets._select import NoSelection, SelectCurrent, SelectOverlay
from textual.widgets.option_list import Option
from typing_extensions import override

from composeui.core.backend import SignalNoArgs
from composeui.core.signal import Signal
from composeui.textualcore.widgets.composeflow import at_most

if TYPE_CHECKING:
    from textual import events
    from textual.app import ComposeResult
    from textual.geometry import Size

TValue = TypeVar("TValue")


def _options(values: dict[str, TValue]) -> list[tuple[Content, TValue]]:
    """Get the options of `values`, their labels plain text, not markup."""
    return [(Content(label), value) for label, value in values.items()]


class _ComposeSelectOverlay(SelectOverlay):
    """A combobox's list, which, with a search, shows some of its choices and takes the keys.

    `rows` gives the index in the select's options of each row's choice, None for a line
    that isn't one; None for a list of every option, in order.
    """

    @dataclass
    class Typed(Message):
        """The user typed a character of the search, or erased its last (None)."""

        character: Optional[str]

    def __init__(self) -> None:
        super().__init__(type_to_search=True)
        self.rows: Optional[list[Optional[int]]] = None

    # Textual runs a message's handler of each class of the MRO, until one prevents the
    # default: without a search, `SelectOverlay`'s runs next, as it would alone
    @override
    async def _on_key(self, event: events.Key) -> None:
        if self.rows is None:
            return
        if event.character is not None and event.is_printable:
            event.stop()
            event.prevent_default()
            self.post_message(self.Typed(event.character))
        elif event.key == "backspace":
            event.stop()
            event.prevent_default()
            self.post_message(self.Typed(None))

    @override
    def check_consume_key(self, key: str, character: str | None = None) -> bool:
        if self.rows is None:
            return super().check_consume_key(key, character)
        return key == "backspace" or (character is not None and character.isprintable())

    @override
    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        if self.rows is None:
            return
        event.stop()
        event.prevent_default()
        # never the line of how many more, a disabled option, which no key or click selects
        index = cast("int", self.rows[event.option_index])
        self.post_message(self.UpdateSelection(index))


#: what the closed list shows around its choice, in columns: its border and its padding on each
#: side, and its arrow after a space. The open list takes as much, with its scrollbar
_AROUND_CHOICE = 6


class ComposeComboBox(Select[TValue], Generic[TValue]):
    """A combobox built from a `{label: value}` mapping.

    Closed, it shows its choice on one line, cut when it's too long: a choice on several lines
    would move the widgets below at each change. Its open list shows each choice whole.

    With a search (`set_has_search`), its list shows the choices of `show_choices`, and the
    keys typed in it edit the search, which the closed list's line shows while it's open
    and `searched` gives.
    """

    # a form row's field while the row is invalid (see `ROW_INVALID_CLASS`): the border
    # is the current option's
    DEFAULT_CSS = """
    ComposeComboBox {
        /* fills its column, which measures it as wide as its content */
        width: 1fr;
        expand: optimal;
    }
    ComposeComboBox > SelectCurrent, ComposeComboBox > SelectOverlay {
        border: round $frame;
        background: transparent;
        padding: 0 1;
        expand: optimal;  /* else a row without shares gives the whole row, not the content's */
    }
    ComposeComboBox > SelectOverlay {
        background: $surface;
        padding: 0;
    }
    ComposeComboBox > SelectCurrent Static#label {
        height: 1;
        text-wrap: nowrap;
        text-overflow: ellipsis;
    }
    /* the end of a long search shows too: it's what the user types */
    ComposeComboBox.-expanded.-has-search > SelectCurrent Static#label {
        height: auto;
        text-wrap: wrap;
    }
    ComposeComboBox:focus > SelectCurrent, ComposeComboBox > SelectOverlay:focus {
        border: round $foreground;
        background-tint: transparent;
    }
    ComposeComboBox.-row-invalid > SelectCurrent {
        border: round $error 60%;
    }
    ComposeComboBox.-row-invalid:focus > SelectCurrent {
        border: round $error;
    }
    """

    def __init__(self, values: dict[str, TValue]) -> None:
        self._values: dict[str, TValue] = dict(values)
        #: the columns of its longest choice: None until a layout asks for them
        self._choice_width: Optional[int] = None
        self._has_search = False
        self._search = ""
        self._search_text = ""
        self._shown: tuple[list[str], str] = ([], "")
        super().__init__(_options(values))
        self.value_changed: Signal[TValue | None] = Signal()
        self.searched: Signal[str] = Signal()
        #: the user opened the list with a search
        self.opened: SignalNoArgs = SignalNoArgs()

    @override
    def compose(self) -> ComposeResult:
        yield SelectCurrent(self.prompt)
        yield _ComposeSelectOverlay().data_bind(compact=Select.compact)

    def set_values(self, values: dict[str, TValue]) -> None:
        """Rebuild the select for a new set of options."""
        self._values = dict(values)
        self._choice_width = None
        # set in code, not chosen by the user: `value_changed` isn't emitted
        with self.prevent(Select.Changed):
            self.set_options(_options(values))

    @override
    def get_content_width(self, container: Size, viewport: Size) -> int:
        """Get the columns that its longest choice needs, whichever one it shows, or its room."""
        if self._choice_width is None:
            self._choice_width = max(map(cell_len, (self.prompt, *self._values)))
        width = self._choice_width
        if self._has_search:  # the text that stands for an empty search too
            width = max(width, cell_len(f"⌕ {self._search_text}"))
        return at_most(width + _AROUND_CHOICE, container)

    def set_value(self, value: TValue | None) -> None:
        with self.prevent(Select.Changed):
            # None selects nothing, unless it's one of the options, such as a filter's "All"
            if value is None and None not in self._values.values():
                self.value = Select.NULL
            else:
                self.value = cast("TValue", value)  # None only as one of the options

    def set_has_search(self, *, has_search: bool) -> None:
        """Show some of the choices in the list, which the keys typed in it search, or all."""
        self._has_search = has_search
        self.set_class(has_search, "-has-search")
        self._show_list()

    def set_search(self, text: str) -> None:
        """Hold `text` as the search, as the code set it."""
        self._search = text
        self._show_search()

    def set_search_text(self, text: str) -> None:
        """Show `text` while the search is empty."""
        self._search_text = text
        self._show_search()

    def show_choices(self, labels: list[str], more: str) -> None:
        """Show these choices in the list with a search, then the line `more`."""
        self._shown = (labels, more)
        self._show_list()

    def current_value(self) -> TValue | None:
        return self.selection

    def on_select_changed(self, event: Select.Changed) -> None:
        self.value_changed.emit(self.current_value())

    @on(_ComposeSelectOverlay.Typed)
    def _type(self, event: _ComposeSelectOverlay.Typed) -> None:
        event.stop()
        text = self._search[:-1] if event.character is None else self._search + event.character
        self.set_search(text)
        self.searched.emit(text)

    def _show_list(self) -> None:
        self._setup_options_renderables()
        self._highlight_current()

    @override
    def _setup_options_renderables(self) -> None:
        overlay = self.query_one(_ComposeSelectOverlay)
        if not self._has_search:
            overlay.rows = None
            super()._setup_options_renderables()
            return
        # the select's options start with its blank one
        indexes = {label: index for index, label in enumerate(self._values, start=1)}
        # new values come before the choices shown among them: none of the old ones is left
        labels = [label for label in self._shown[0] if label in indexes]
        more = self._shown[1]
        options = [Option(Content(label)) for label in labels]
        rows: list[Optional[int]] = [indexes[label] for label in labels]
        if more != "":
            options.append(Option(Content.styled(more, "italic"), disabled=True))
            rows.append(None)
        overlay.clear_options()
        overlay.add_options(options)
        overlay.rows = rows

    def _highlight_current(self) -> None:
        """Highlight the current choice in the list with a search, else its first."""
        overlay = self.query_one(_ComposeSelectOverlay)
        if overlay.rows is None:
            return
        current = next(
            (index for index, (_prompt, value) in enumerate(self._options) if value == self.value),
            None,
        )
        overlay.highlighted = overlay.rows.index(current) if current in overlay.rows else 0

    def _show_search(self) -> None:
        """Show the search in place of the choice while the list is open, else the choice."""
        label = self.query_one(SelectCurrent).query_one("#label", Static)
        if self._has_search and self.expanded:
            label.update(
                Content.styled(f"⌕ {self._search_text}", "dim")
                if self._search == ""
                else Content(f"⌕ {self._search}")
            )
        else:
            current = self.query_one(SelectCurrent)
            current.update(current.label)

    @override
    def _watch_expanded(self, expanded: bool) -> None:
        super()._watch_expanded(expanded)
        self._highlight_current()
        self._show_search()
        if expanded and self._has_search:  # only the user opens it
            self.opened.emit()

    @override
    def _watch_value(self, value: TValue | NoSelection) -> None:
        super()._watch_value(value)
        self._show_search()
