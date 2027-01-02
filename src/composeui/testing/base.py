"""What the tools of each backend have in common."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import TYPE_CHECKING, Any, ClassVar

import pytest

from composeui.core.registry import RendererType, has_renderer
from composeui.core.view import MainView, View, child, define_view

if TYPE_CHECKING:
    from collections.abc import Callable
    from contextlib import AbstractAsyncContextManager


__all__ = ["Tools"]


class Tools(ABC):
    """The tools of a backend: they show a view, read its widget and work it as the user does."""

    #: the backend that it works
    backend: ClassVar[RendererType]

    def __init__(self, request: pytest.FixtureRequest) -> None:
        del request  # the tools of a backend take their fixtures from it
        self._view: View | None = None
        self._main_view: MainView | None = None

    def shown(self, widget: Any) -> str:
        """Read the value that `widget` shows, as the user reads it: write it for your widget."""
        raise NotImplementedError

    async def change(self, widget: Any) -> None:
        """Change the value as the user does, such as with a key: write it for your widget."""
        raise NotImplementedError

    def selected(self, widget: Any) -> list[str]:
        """Read the texts of the rows that look selected, in any order.

        Write it for a widget whose user selects rows.
        """
        raise NotImplementedError

    async def select(self, widget: Any, position: int) -> None:
        """Click the row at `position`, from 0: write it for a widget whose user selects rows."""
        raise NotImplementedError

    def open(
        self, view: View, *, build: Callable[[], View] | None = None
    ) -> AbstractAsyncContextManager[None]:
        """Show `view` until the block ends, in a window of its own unless it is a main view.

        `build` makes the view of a new study: give it to a test that opens a study.
        """
        self._view = view
        if isinstance(view, MainView):
            return self._open(view)
        for key in view._renderer_keys():  # noqa: SLF001 (what the renderers' registry reads)
            if not has_renderer(self.backend, key):
                pytest.fail(  # ty: ignore[too-many-positional-arguments]
                    f"no renderer of {self.backend.name} is registered for the key {key!r}"
                )
        return self._open(_window_of(view, build or type(view)))

    @property
    def main_view(self) -> MainView:
        """The main view shown, which saves and loads the study."""
        assert self._main_view is not None, "open a view first"
        return self._main_view

    def read(self) -> str:
        """Read the value that the view's widget shows now."""
        return self.shown(self.widget())

    async def work(self) -> None:
        """Change the value of the view's widget as the user does."""
        await self.change(self.widget())

    @abstractmethod
    def by_code(self) -> AbstractAsyncContextManager[None]:
        """Make the block's changes as code, then wait until the widget has taken them."""

    @abstractmethod
    def widget(self) -> Any:
        """Get what shows the view: a widget, or on the web an element of the page."""

    @abstractmethod
    def _open(self, main_view: MainView) -> AbstractAsyncContextManager[None]: ...


def _window_of(view: View, build: Callable[[], View]) -> MainView:
    """Put `view` in a window, whose new study holds the view that `build` makes."""
    cls = type(view)

    def build_initial_view(_self: MainView) -> MainView:
        initial: MainView = window(tested=build())
        return initial

    # a study holds the fields of the class that the window declares: `View` would lose the value
    body = {
        "__module__": __name__,
        "__doc__": "A window that holds the view tested.",
        "__annotations__": {"tested": cls},
        "tested": child(cls),
        "build_initial_view": build_initial_view,
    }
    window: type[Any] = define_view(type("_TestedMainView", (MainView,), body))
    main_view: MainView = window(tested=view)
    return main_view
