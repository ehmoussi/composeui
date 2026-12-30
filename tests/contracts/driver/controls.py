"""The check boxes and the sliders: what a driver does to them, as the user does."""

from __future__ import annotations

from typing import TYPE_CHECKING, Literal, Protocol

if TYPE_CHECKING:
    from composeui.core.view import View


#: the keys of the views that these actions work
VIEWS = frozenset(
    {"checkbox", "float_range_slider", "float_slider", "range_slider", "slider", "switch"}
)


class ControlsDriver(Protocol):
    async def toggle(self, view: View) -> None:
        """Check `view`'s box, or uncheck it."""
        ...

    def is_checked(self, view: View) -> bool:
        """Read whether `view`'s box shows checked."""
        ...

    def check_box_text(self, view: View) -> str:
        """Read the text that `view`'s box shows beside it."""
        ...

    async def slide(self, view: View, end: Literal["start", "end"]) -> None:
        """Move `view`'s handle to the start of the track, or to its end, by key.

        On a range, the key moves the handle on that side.
        """
        ...

    def slider_text(self, view: View) -> str:
        """Read the value that `view`'s slider shows beside its track."""
        ...
