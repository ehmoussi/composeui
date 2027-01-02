"""What a driver does whatever the view: show it, change it by code, read its tooltip."""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar, Literal, Optional, Protocol

if TYPE_CHECKING:
    from collections.abc import Callable
    from contextlib import AbstractAsyncContextManager

    from composeui.core.registry import RendererType
    from composeui.core.view import MainView, View


class BaseDriver(Protocol):
    #: the backend that it works
    backend: ClassVar[RendererType]

    def open(self, view: MainView) -> AbstractAsyncContextManager[None]:
        """Render `view` and show it until the block ends."""
        ...

    def by_code(self) -> AbstractAsyncContextManager[None]:
        """Make the block's changes as code, then handle what the backend posted for them.

        A widget's report of a change by code can come late, in a message: it comes before
        the test reads what was reported.
        """
        ...

    async def wait_until(self, condition: Callable[[], bool]) -> None:
        """Handle what the backend's threads post until `condition` holds; fail after 10 s.

        For work that another thread hands the main thread, such as a repeating task's run.
        """
        ...

    async def tab_through(self, views: list[View]) -> list[View]:
        """Get those of `views` that Tab reaches from the first one to the window's end, in turn.

        One with several parts that take the focus, such as check boxes, comes once for those
        that follow one another.
        The web reads the order of the page, which a browser follows.
        """
        ...

    def tooltip(self, view: View, *, part: Literal["field", "label", "log"] = "field") -> str:
        """Read the tooltip that `view` shows under the pointer; "" for none.

        Of a form row, its `part`'s. Of an action, its toolbar button's.
        """
        ...

    def row_label(self, view: View) -> Optional[str]:
        """Read the label that `view`, a form row, shows before its field; None for none."""
        ...
