from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar

from rich.cells import cell_len
from rich.highlighter import Highlighter
from rich.style import Style
from textual.binding import Binding, BindingType
from textual.containers import Horizontal, Vertical
from textual.geometry import Size
from textual.widgets import Input, Label, Log
from textual_fspicker import FileSave
from typing_extensions import override

from composeui.core._views.content import follow_match
from composeui.core.signal import Signal
from composeui.core.view import find_in_lines
from composeui.textualcore.widgets.composeenlarge import Enlargeable

if TYPE_CHECKING:
    from collections.abc import Sequence
    from pathlib import Path

    from composeui.core.view import TextStyle

    #: a line's styled parts: start, end and style
    LineStyles = Sequence[tuple[int, int, TextStyle]]

    from rich.text import Text
    from textual.app import ComposeResult
    from textual.strip import Strip

#: the key asking where to save the text
SAVE_KEY = "s"
#: the key copying the whole text
COPY_KEY = "c"
#: a match of the search, then the current one: black on amber, as on Qt and the web
_MATCH_STYLE = Style(color="black", bgcolor="#fde68a")
_CURRENT_STYLE = Style(color="black", bgcolor="#f59e0b")


def _rich_style(style: TextStyle) -> Style:
    return Style(
        color=style.foreground,
        bgcolor=style.background,
        bold=style.is_bold or None,
        italic=style.is_italic or None,
        underline=style.is_underlined or None,
    )


class _LineHighlighter(Highlighter):
    """Style a console's `line` by its `styles`, then its matches of `query`, `current` too."""

    def __init__(self) -> None:
        self.query = ""
        #: the line drawn, which a highlighter isn't told
        self.line = -1
        #: the current match: its line and its start
        self.current: tuple[int, int] | None = None
        #: each line's styled parts, as the console's lines
        self.styles: list[LineStyles] = []

    @override
    def highlight(self, text: Text) -> None:
        for start, end, style in self.styles[self.line]:  # one per line, as the lines
            text.stylize(_rich_style(style), start, end)
        for _, start, end in find_in_lines([text.plain], self.query):
            is_current = self.current == (self.line, start)
            text.stylize(_CURRENT_STYLE if is_current else _MATCH_STYLE, start, end)


class ComposeConsole(Log):
    """A `Log` whose last line is the one being written, which `add` replaces.

    `Log` only adds to its last line, and its `write_lines` drops empty lines. The console
    scrolls to its end as lines come only when the end was shown: `Log.write` scrolls
    whatever the user is reading. `set_max_lines` keeps that many lines, the line being
    written not counted, and `keep` drops the oldest down to a count, as a filter's lines
    go. `SAVE_KEY` asks where to save the text, in textual-fspicker's
    save dialog, and `save_path_chosen` emits the path chosen. `COPY_KEY` copies the lines
    it shows to the clipboard, as the terminal lets an app (`App.copy_to_clipboard`).

    `set_query` highlights the matches of a search (`find_in_lines`, in the lines as
    shown), and shows the first; `step` shows the next, or the previous, around the ends.
    New lines keep the current match, or the next one if it went with the oldest lines
    (`follow_match`). `set_mark` marks a line, its whole width, until the line goes, the
    text is set or `clear_mark`.
    `matches_changed` emits the current match's number, from 1, and the count: 0 and 0
    without a match.
    """

    def __init__(self) -> None:
        super().__init__(auto_scroll=False, highlight=True)
        self.highlighter = self._search = _LineHighlighter()
        #: the index of the current match, in the matches
        self._current = 0
        #: the current match: its line's number, from the text's first line ever, its start
        self._current_match: tuple[int, int] | None = None
        #: the lines dropped since the text was set, the oldest ones
        self._dropped = 0
        #: the line marked, from the text's first line ever, and its theme's color variable
        self._mark: tuple[int, str] | None = None
        #: a line was shown, or the console resized while the user read above the end: new
        #: lines don't scroll to the end, even when it shows, until the end no longer shows
        #: and the user scrolls back to it
        self._is_held = False
        self.matches_changed: Signal[int, int] = Signal()
        self.save_path_chosen: Signal[Path] = Signal()
        #: the name the save dialog offers
        self.export_filename = "output.txt"
        self.set_texts(save="Save output", copy="Copy all")

    def set_texts(self, *, save: str, copy: str) -> None:
        """Describe the keys saving and copying the text, e.g. in the app's footer."""
        for key, action, text in ((COPY_KEY, "copy_all", copy), (SAVE_KEY, "save", save)):
            self._bindings.key_to_bindings.pop(key, None)
            self._bindings.bind(key, action, text)
        self.refresh_bindings()

    def action_copy_all(self) -> None:
        # its lines are the text's, the line being written last
        self.app.copy_to_clipboard("\n".join(self._lines))

    def action_save(self) -> None:
        self.app.push_screen(FileSave(default_file=self.export_filename), self._save_path_chosen)

    def _save_path_chosen(self, path: Path | None) -> None:
        if path is not None:
            self.save_path_chosen.emit(path)

    def set_max_lines(self, count: int) -> None:
        before = len(self._lines)
        self.max_lines = count + 1
        self._prune_max_lines()
        self._drop_styles(before)
        self.virtual_size = Size(self._width, len(self._lines))
        self.refresh()

    def keep(self, count: int) -> None:
        """Keep the last `count` lines, the line being written not counted: drop the oldest."""
        if self._drop_oldest(count):
            self.virtual_size = Size(self._width, len(self._lines))
            self._show_matches(is_moved=False)

    def _drop_oldest(self, count: int) -> bool:
        """Drop the oldest lines past `count`; tell whether some went."""
        excess = len(self._lines) - 1 - count
        if excess <= 0:
            return False
        del self._lines[:excess]
        del self._search.styles[:excess]
        self._dropped += excess
        return True

    def set_text(self, text: str, styles: Sequence[LineStyles] = ()) -> None:
        """Show `text` instead, from its end, its lines styled by `styles`, if given."""
        self.clear()
        self._dropped = 0
        self._mark = None
        self._is_held = False
        self._search.styles = []
        *lines, last_line = text.split("\n")
        self.add(lines, last_line, styles, kept=len(lines))
        self.scroll_end(animate=False, immediate=True, x_axis=False)

    def add(
        self,
        lines: list[str],
        last_line: str,
        styles: Sequence[LineStyles] = (),
        *,
        kept: int,
    ) -> None:
        """End the line being written with `lines`, then write `last_line` in its place.

        `styles`, if given, style these lines, `last_line` last. It keeps `kept` lines at
        most, as `keep` does.
        """
        follows = self.is_vertical_scroll_end and not self._is_held
        new = [*lines, last_line]
        replaced = max(len(self._lines) - 1, 0)
        self._lines[replaced:] = new
        self._search.styles[replaced:] = list(styles) or [() for _ in new]
        shown = len(self._lines)
        self._prune_max_lines()
        self._drop_styles(shown)
        self._drop_oldest(kept)
        width = max(cell_len(self._process_line(line)) for line in new)
        self._width = max(self._width, width)
        self.virtual_size = Size(self._width, len(self._lines))
        changed = min(len(new), len(self._lines))
        self.refresh_lines(len(self._lines) - changed, changed)
        if follows:
            self.scroll_end(animate=False, immediate=True, x_axis=False)
        else:
            self.refresh()  # the oldest lines dropped move the others up
        self._release()  # the new lines moved the end away
        self._show_matches(is_moved=False)

    def set_mark(self, line: int, color: str, *, is_moved: bool) -> None:
        """Mark the line `line` with the theme's `color`; show it in the middle if moved.

        `color` names a variable of the theme, such as "error-muted". Showing the line
        stops following the end: new lines no longer scroll to theirs.
        """
        self._mark = (self._dropped + line, color)
        self._show_matches(is_moved=False)
        if is_moved:
            self.scroll_to(y=max(line - self.size.height // 2, 0), animate=False, immediate=True)
            self._is_held = self.is_vertical_scroll_end

    def clear_mark(self) -> None:
        """Mark no line."""
        if self._mark is not None:
            self._mark = None
            self._show_matches(is_moved=False)

    @override
    def watch_scroll_y(self, old_value: float, new_value: float) -> None:
        super().watch_scroll_y(old_value, new_value)
        self._release()

    def _release(self) -> None:
        """Follow the end again from the next time it shows, once it no longer shows."""
        if not self.is_vertical_scroll_end:
            self._is_held = False

    @override
    def _size_updated(
        self, size: Size, virtual_size: Size, container_size: Size, layout: bool = True
    ) -> bool:
        # A smaller console no longer shows its end, a taller one can show it: neither is the
        # user's scroll, which alone says whether to follow it. Textual's `Resize` event comes
        # later, once it is too late to know whether the end showed.
        follows = self.is_vertical_scroll_end and not self._is_held
        before = self.outer_size
        is_updated = super()._size_updated(size, virtual_size, container_size, layout)
        if follows:
            self.scroll_end(animate=False, immediate=True, x_axis=False)
        elif size != before:
            # past the end until Textual moves it back
            self._is_held = self.scroll_y >= self.max_scroll_y
        return is_updated

    def _mark_style(self, y: int) -> Style | None:
        """Get the background of the line `y` if it's marked."""
        if self._mark is None or self._mark[0] != self._dropped + y:
            return None
        return Style(bgcolor=self.app.theme_variables[self._mark[1]])

    def _drop_styles(self, shown: int) -> None:
        """Drop the styles of the lines `Log` dropped, the oldest, of the `shown` before."""
        dropped = shown - len(self._lines)
        del self._search.styles[:dropped]
        self._dropped += dropped

    def set_query(self, query: str) -> None:
        """Highlight the matches of `query`, and show the first."""
        self._search.query = query
        self._current = 0
        self._current_match = None
        self._show_matches(is_moved=True)

    def step(self, *, is_backwards: bool = False) -> None:
        """Show the next match, or the previous one."""
        count = len(self._matches())
        if count > 0:
            self._current = (self._current + (-1 if is_backwards else 1)) % count
            self._current_match = None
            self._show_matches(is_moved=True)

    def _matches(self) -> list[tuple[int, int, int]]:
        return find_in_lines([self._process_line(line) for line in self._lines], self._search.query)

    def _show_matches(self, *, is_moved: bool) -> None:
        """Highlight the matches, and show the current one if `is_moved`."""
        matches = self._matches()
        if self._current_match is not None:  # lines came or went
            self._current = follow_match(matches, self._dropped, self._current_match)
        self._current = min(self._current, max(len(matches) - 1, 0))
        current = matches[self._current] if matches else None
        if current is not None:
            self._current_match = (self._dropped + current[0], current[1])
        self._search.current = None if current is None else current[:2]
        self._render_line_cache.clear()
        self.refresh()
        if is_moved and current is not None:
            self.scroll_to(y=max(current[0] - self.size.height // 2, 0), animate=False)
        self.matches_changed.emit(self._current + 1 if matches else 0, len(matches))

    @override
    def _render_line(self, y: int, scroll_x: int, width: int) -> Strip:
        mark = self._mark_style(y) if y < len(self._lines) else None
        if mark is None:
            return super()._render_line(y, scroll_x, width)
        # as `Log._render_line`, in the mark's background up to the width, not the text's
        style = self.rich_style + mark
        line = self._render_line_strip(y, style)
        return line.crop_extend(scroll_x, scroll_x + width, style).apply_offsets(scroll_x, y)

    @override
    def _render_line_strip(self, y: int, rich_style: Style) -> Strip:
        self._search.line = y
        return super()._render_line_strip(y, rich_style)


class ComposeConsoleBox(Enlargeable, Vertical):
    """A `ComposeConsole` under its search bar, which `/` shows and Escape hides.

    In the bar, typing searches and Enter shows the next match; `n` and `N` show the next
    and the previous one in the console too. `matches` shows their count. Escape hides the
    bar of an enlarged console before it puts the console back.
    """

    DEFAULT_CSS = """
    ComposeConsoleBox {
        height: 1fr;
        & > Horizontal {
            height: auto;
            display: none;
            & > Input { width: 1fr; }
            & > Label { padding: 1 1 0 1; }
        }
        &.-searching > Horizontal { display: block; }
    }
    """
    BINDINGS: ClassVar[list[BindingType]] = [
        # priority: the app runs it before it sends the next key, which would go to the console
        Binding("slash", "search", "Search", priority=True),
        Binding("escape", "close_search", show=False),
        Binding("n", "step", show=False),
        Binding("N", "step(True)", show=False),
    ]

    def __init__(self) -> None:
        super().__init__()
        self.log_view = ComposeConsole()
        self.search = Input()
        self.matches = Label(markup=False)

    @override
    def compose(self) -> ComposeResult:
        with Horizontal():
            yield self.search
            yield self.matches
        yield self.log_view

    def set_text_height(self, rows: int | None) -> None:
        """Make the text `rows` rows tall, under the search bar; None: the room it's given."""
        self.styles.height = None if rows is None else "auto"
        self.log_view.styles.height = rows

    def set_search_text(self, text: str) -> None:
        """Name the search, in its field and in the app's footer."""
        self.search.placeholder = text
        self._bindings.key_to_bindings.pop("slash", None)
        self._bindings.bind("slash", "search", text, priority=True)
        self.refresh_bindings()

    @override
    def check_action(self, action: str, parameters: tuple[object, ...]) -> bool | None:
        if action in ("close_search", "step"):
            return self.has_class("-searching")
        if action == "search":  # in the search, `/` is text
            return self.screen.focused is not self.search
        return super().check_action(action, parameters)

    def action_search(self) -> None:
        self.add_class("-searching")
        # at once, not with `focus`, which queues it behind the keys already typed
        self.screen.set_focus(self.search)

    def action_close_search(self) -> None:
        self.remove_class("-searching")
        self.search.value = ""  # its highlights go
        self.log_view.focus()

    def action_step(self, is_backwards: bool = False) -> None:  # noqa: FBT002 (Textual passes the action's argument by position)
        self.log_view.step(is_backwards=is_backwards)

    def on_input_changed(self, event: Input.Changed) -> None:
        event.stop()
        self.log_view.set_query(event.value)

    def on_input_submitted(self, event: Input.Submitted) -> None:
        event.stop()
        self.log_view.step()
