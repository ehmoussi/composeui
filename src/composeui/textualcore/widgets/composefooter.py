"""The bar of the keys at the bottom of the screen."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from textual.widgets import Footer
from typing_extensions import override

if TYPE_CHECKING:
    from textual.screen import Screen


class ComposeFooter(Footer):
    """A footer that makes its keys again once for a burst of changes, not once per change.

    Each view that has a key of its own, such as Enlarge, reports a change as the app starts:
    Textual's footer makes all its keys again for each report, which takes most of a large app's
    start.
    """

    def __init__(self) -> None:
        super().__init__()
        #: whether a key can have changed since the footer last read its keys
        self._is_outdated = False

    @override
    def bindings_changed(self, screen: Screen[Any]) -> None:
        # Each change still asks for a rebuild, as in Textual: the first one shows them all, and
        # the others find nothing to do
        self._is_outdated = True
        super().bindings_changed(screen)

    @override
    async def recompose(self) -> None:
        if self._is_outdated:
            self._is_outdated = False  # before the keys are read: a later change counts
            await super().recompose()
