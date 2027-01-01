"""The lines that a console shows, for the backends whose widget adds the new ones: Qt and Textual.

The web sends the new lines to its page, which adds them, so it doesn't use this.
"""

from __future__ import annotations

from abc import abstractmethod
from typing import TYPE_CHECKING, Any, TypeVar

from typing_extensions import Protocol

from composeui.core._views.content import (
    ConsoleView,
    shown_index,
    shown_last_line,
    shown_lines_after,
)
from composeui.core.renderer import Renderer, ViewLike

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence
    from pathlib import Path

    from composeui.core._views.base import LogType


TObject = TypeVar("TObject")


class ConsoleViewLike(ViewLike, Protocol):
    """What a renderer of Qt or Textual needs of a console."""

    text: str
    max_lines: int
    line_count: int
    last_line: str
    ansi_colors: bool
    texts: dict[str, str]
    export_filename: str
    height: int | None

    def export_text(self, path: Path) -> None: ...


class _LinesWidget(Protocol):
    """The widget of the lines, which drops the oldest ones itself past `set_max_lines`."""

    def set_max_lines(self, count: int) -> None: ...

    def keep(self, count: int) -> None: ...

    def set_text(self, text: str, styles: Sequence[Any] = ()) -> None: ...

    def add(
        self, lines: list[str], last_line: str, styles: Sequence[Any] = (), *, kept: int
    ) -> None: ...

    def set_mark(self, line: int, color: Any, *, is_moved: bool) -> None: ...

    def clear_mark(self) -> None: ...


class ConsoleLines(Renderer[ConsoleViewLike, TObject]):
    """The lines of a console and its marked one, whose widget Qt or Textual draws."""

    def __init__(self, view: ConsoleViewLike) -> None:
        super().__init__(view)
        #: how many of the view's lines had ended when the console last showed them
        self._shown_count = 0
        #: the filter of the lines shown: a render shows every field, the filter too
        self._drawn_filter: Callable[[str], bool] | None = None
        self._refresh_dispatcher.update(
            {
                "max_lines": self._refresh_max_lines,
                "text": self._refresh_text,
                "line_count": self._refresh_line_count,
                # the text again: with its colors or without
                "ansi_colors": lambda view, box, value: self._show_text(view, box, colors=value),
                "line_filter": self._refresh_line_filter,
                "mark": lambda view, box, _value: self._show_mark(view, box, is_moved=True),
            }
        )

    @staticmethod
    @abstractmethod
    def _lines_widget(box: TObject) -> _LinesWidget:
        """Get the widget of the lines in the console's `box`."""

    @staticmethod
    @abstractmethod
    def _mark_color(level: LogType) -> object:
        """Get the background of a line marked at `level`, as the widget takes it."""

    def _refresh_max_lines(self, view: ConsoleViewLike, box: TObject, value: int) -> None:
        assert isinstance(view, ConsoleView)
        widget = self._lines_widget(box)
        widget.set_max_lines(value)
        widget.keep(len(view.shown_numbers))

    def _refresh_text(self, view: ConsoleViewLike, box: TObject, _value: object) -> None:
        self._show_text(view, box, colors=view.ansi_colors)

    def _refresh_line_filter(
        self, view: ConsoleViewLike, box: TObject, value: Callable[[str], bool] | None
    ) -> None:
        if value is not self._drawn_filter:
            self._show_text(view, box, colors=view.ansi_colors)

    def _show_text(self, view: ConsoleViewLike, box: TObject, *, colors: bool) -> None:
        """Show the whole text, with its colors if `colors`: maybe not yet the view's."""
        # the view as it is now: on Textual, the change has waited for the app's thread
        assert isinstance(view, ConsoleView)
        lines, styles = shown_lines_after(view, view.first_line)
        last_line, last_styles = shown_last_line(view)
        text = "\n".join([*lines, last_line])
        self._lines_widget(box).set_text(text, [*styles, last_styles] if colors else ())
        self._shown_count = view.line_count
        self._drawn_filter = view.line_filter
        self._show_mark(view, box, is_moved=False)

    def _show_mark(self, view: ConsoleViewLike, box: TObject, *, is_moved: bool) -> None:
        """Mark the view's marked line, if shown, and scroll to it if `is_moved`."""
        assert isinstance(view, ConsoleView)
        if view.mark is not None:
            number, level = view.mark
            index = shown_index(view, number)
            if index is None:  # the filter hides it
                self._lines_widget(box).clear_mark()
            else:
                color = self._mark_color(level)
                self._lines_widget(box).set_mark(index, color, is_moved=is_moved)

    def _refresh_line_count(self, view: ConsoleViewLike, box: TObject, _value: int) -> None:
        assert isinstance(view, ConsoleView)
        lines, line_styles = shown_lines_after(view, self._shown_count)
        last_line, last_styles = shown_last_line(view)
        styles: list[Any] = [*line_styles, last_styles] if view.ansi_colors else []
        # and the lines shown that the view dropped: without a filter, the widget drops them
        self._lines_widget(box).add(lines, last_line, styles, kept=len(view.shown_numbers))
        if view.mark is not None and view.mark[0] >= self._shown_count:
            # the line being written was marked: the filter may show it no longer, or now
            self._show_mark(view, box, is_moved=False)
        self._shown_count = view.line_count
