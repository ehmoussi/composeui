"""The popup list of a menu button: its entries under the button, one picked or none."""

from __future__ import annotations

import enum
from abc import abstractmethod
from typing import TYPE_CHECKING, ClassVar, Optional, TypeVar, Union

from textual.binding import Binding
from textual.content import Content
from textual.screen import ModalScreen
from textual.widgets import OptionList
from textual.widgets.option_list import Option
from typing_extensions import override

if TYPE_CHECKING:
    from textual import events
    from textual.app import ComposeResult
    from textual.binding import BindingType
    from textual.geometry import Region

_ResultT = TypeVar("_ResultT")


class ComposeEntriesPopup(ModalScreen[_ResultT]):
    """A list of entries under a button; None stands for a separator.

    Each entry is its text and whether it is enabled. Picking one (a click or Enter)
    dismisses the list with `_result_picked`, Escape or a click outside with `_result_closed`.
    """

    DEFAULT_CSS = """
    ComposeEntriesPopup {
        align: left top;
        background: transparent;
    }
    ComposeEntriesPopup > OptionList {
        width: auto;
        min-width: 20;
        max-width: 90%;
        height: auto;
        max-height: 80%;
        border: round $primary;
        constrain: inside inside;
    }
    """

    BINDINGS: ClassVar[list[BindingType]] = [Binding("escape", "close", "Close")]

    def __init__(self, entries: list[Optional[tuple[str, bool]]], under: Region) -> None:
        super().__init__()
        options: list[Optional[Option]] = [
            # `Content`: the entry's text as it is, not as Textual's markup
            None
            if entry is None
            else Option(Content(entry[0]), id=str(index), disabled=not entry[1])
            for index, entry in enumerate(entries)
        ]
        self.options = OptionList(*options)
        self._under = under

    @abstractmethod
    def _result_picked(self, index: int) -> _ResultT:
        """Get the result of the entry at `index` picked."""

    @abstractmethod
    def _result_closed(self) -> _ResultT:
        """Get the result of the list closed without a pick."""

    @override
    def compose(self) -> ComposeResult:
        yield self.options

    def on_mount(self) -> None:
        self.options.styles.offset = (self._under.x, self._under.bottom)
        self.options.focus()

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        assert event.option.id is not None
        self.dismiss(self._result_picked(int(event.option.id)))

    def on_click(self, event: events.Click) -> None:
        if event.widget is self:  # outside the list: the list's own click picks an entry
            self.dismiss(self._result_closed())

    def action_close(self) -> None:
        self.dismiss(self._result_closed())


class ComposeMenuPopup(ComposeEntriesPopup[Optional[int]]):
    """A menu button's list: the index of the entry picked among the entries, or None."""

    @override
    def _result_picked(self, index: int) -> Optional[int]:
        return index

    @override
    def _result_closed(self) -> Optional[int]:
        return None


class Neighbour(enum.Enum):
    """The tab beside a ribbon tab's list, which the user moves to."""

    PREVIOUS = enum.auto()
    NEXT = enum.auto()


#: a ribbon tab's list closes with the index of the entry picked, the neighbour moved to, or None
RibbonPopupResult = Union[int, Neighbour, None]


class ComposeRibbonPopup(ComposeEntriesPopup[RibbonPopupResult]):
    """A ribbon tab's list, from which Left and Right move to the tab beside it.

    F10, which opens the ribbon's first tab, closes it, as a desktop's menu bar.
    """

    BINDINGS: ClassVar[list[BindingType]] = [
        Binding("left", "move('previous')", "Previous tab", show=False),
        Binding("right", "move('next')", "Next tab", show=False),
        Binding("f10", "close", "Close", show=False),
    ]

    @override
    def _result_picked(self, index: int) -> RibbonPopupResult:
        return index

    @override
    def _result_closed(self) -> RibbonPopupResult:
        return None

    def action_move(self, neighbour: str) -> None:
        self.dismiss(Neighbour[neighbour.upper()])
