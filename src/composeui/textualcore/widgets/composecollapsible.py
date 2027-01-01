from __future__ import annotations

from typing import TYPE_CHECKING

from textual.content import Content
from textual.widgets import Collapsible
from typing_extensions import override

from composeui.core.signal import Signal

if TYPE_CHECKING:
    from textual.widget import Widget


class ComposeCollapsible(Collapsible):
    """A `Collapsible` re-exposing the user's toggles as a plain composeui `Signal`.

    Textual posts `Collapsible.Expanded`/`Collapsed` for any change of `collapsed`, set
    in code too; `set_expanded` keeps those quiet, as Qt's renderers block their
    widget's signals while refreshing it. So `toggled` only reports the user's toggles.
    The messages bubble: one from a collapsible nested in this one isn't this one's.
    """

    DEFAULT_CSS = """
    ComposeCollapsible {
        border: round $frame;
        background: transparent;
        padding: 0 1;
        &:focus-within {
            background-tint: transparent;
        }
    }
    """

    def __init__(self, *children: Widget) -> None:
        super().__init__(*children)
        self.toggled: Signal[bool] = Signal()

    @override
    def _watch_title(self, title: str) -> None:
        # plain text: Textual's own reads the title as markup
        self._title.label = Content(title)

    def set_expanded(self, is_expanded: bool) -> None:
        with self.prevent(Collapsible.Expanded, Collapsible.Collapsed):
            self.collapsed = not is_expanded

    def on_collapsible_expanded(self, event: Collapsible.Expanded) -> None:
        if event.collapsible is self:
            self.toggled.emit(True)  # noqa: FBT003 (the signal's argument)

    def on_collapsible_collapsed(self, event: Collapsible.Collapsed) -> None:
        if event.collapsible is self:
            self.toggled.emit(False)  # noqa: FBT003 (the signal's argument)
