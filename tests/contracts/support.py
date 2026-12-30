"""The helpers of the shared tests and of their drivers."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Literal, Optional

from composeui.core._views.navigation import entries_place
from composeui.core.view import PageNavigation, Router, StatusZones
from tests.contracts.driver import check_worked

if TYPE_CHECKING:
    from composeui.core.view import MainView, View


def main_router(main_view: Optional[MainView]) -> Router:
    """Get the router of the main pages."""
    assert main_view is not None
    (router,) = [view for view in main_view.children_views if isinstance(view, Router)]
    return router


def main_rows(main_view: Optional[MainView]) -> int:
    """Count the toolbar's rows of the main pages' entries: none with a side list."""
    return 1 if entries_place(main_router(main_view)) is PageNavigation.TOOLBAR else 0


def status_groups(main_view: MainView) -> list[StatusZones]:
    """Get the groups of zones of the status bar."""
    return [view for view in main_view.children_views if isinstance(view, StatusZones)]


def are_jobs_over(main_view: MainView) -> bool:
    """Tell whether every job of `main_view` ended, its outcome given to the app."""
    return not main_view.jobs.is_running and not main_view.jobs.has_workers


def check_entries_worked(view: View) -> None:
    """Note that a test works `view`, a menu, a toolbar or a ribbon's tab, and its entries."""
    check_worked(view)  # a menu has no widget on Textual, to find it by
    for child in view.children_views:
        check_entries_worked(child)  # a ribbon's group: its own


class _RowPart:
    def __init__(self, row: Any, name: Literal["field", "label", "log"]) -> None:
        self._row = row
        self._name = name

    @property
    def renderer(self) -> Any:
        return self._row.renderer.get_renderer(self._name)

    def _renderer_keys(self) -> tuple[str]:
        """Get the part's own key: to read a row's message isn't to work its field."""
        field, log, label = self._row._renderer_keys()  # noqa: SLF001 (its own)
        return ({"field": field, "label": label, "log": log}[self._name],)


def row_part(row: Any, name: Literal["field", "label", "log"]) -> Any:
    """Get the part `name` of a form row, as a view that a driver works alone."""
    return _RowPart(row, name)


def color_name(red: int, green: int, blue: int) -> Literal["green", "red", "gray"]:
    """Name a color by the part that stands out: green, red, or gray for neither."""
    if green > max(red, blue) + 20:
        return "green"
    return "red" if red > max(green, blue) + 20 else "gray"


def look_of(
    color: Optional[str],
    background: Optional[str],
    *,
    is_bold: bool,
    is_italic: bool,
    is_underlined: bool,
) -> str:
    """Write a text's look, such as "#cd3131 on #0dbc79 bold"; "" for a plain one."""
    styles = {"bold": is_bold, "italic": is_italic, "underline": is_underlined}
    return " ".join(
        [
            *([] if color is None else [color]),
            *([] if background is None else [f"on {background}"]),
            *(name for name, is_set in styles.items() if is_set),
        ]
    )
