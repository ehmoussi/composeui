"""A console: plain text that grows at its end, scrolled to it unless the user scrolled up."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, cast

from qtpy.QtCore import QEvent, Qt, Signal
from qtpy.QtGui import QColor, QFont, QFontDatabase, QTextCharFormat, QTextCursor, QTextFormat
from qtpy.QtWidgets import (
    QHBoxLayout,
    QLineEdit,
    QPlainTextEdit,
    QSizePolicy,
    QTextEdit,
    QToolButton,
    QVBoxLayout,
    QWidget,
)
from typing_extensions import override

from composeui.core._views.content import TextSearch, matches_text
from composeui.core.view import find_in_lines
from composeui.qtcore.widgets.qplaintext import plain_label, plain_title

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping, Sequence

    from qtpy.QtGui import QKeyEvent, QPaintEvent, QResizeEvent

    from composeui.core.view import TextStyle

    #: a line's styled parts: start, end and style
    LineStyles = Sequence[tuple[int, int, TextStyle]]

#: the background of a match, then of the current one; black text, on a light or dark palette
_MATCH_COLOR = QColor("#fde68a")
_CURRENT_COLOR = QColor("#f59e0b")
#: Qt's QWIDGETSIZE_MAX, which qtpy doesn't export: no maximum height
_QWIDGETSIZE_MAX = 16777215


class QSearchText(QPlainTextEdit):
    """Plain text in a fixed-width font, which a search finds in.

    `set_query` highlights the matches of a search (`find_in_lines`), and shows the first;
    `step` shows the next, or the previous, around the ends. A change of the text keeps the
    current match, or the next one if it went (`follow_match`).
    `matches_changed` emits the current match's number, from 1, and the count: 0 and 0
    without a match.
    """

    matches_changed = Signal(int, int)

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
        self._finder = TextSearch()
        #: the lines dropped since the text was set, the oldest ones
        self._dropped = 0

    def set_query(self, query: str) -> None:
        """Highlight the matches of `query`, and show the first."""
        self._finder.start(query)
        self._show_matches(is_moved=True)

    def step(self, *, is_backwards: bool = False) -> None:
        """Show the next match, or the previous one."""
        if self._finder.step(len(self._matches()), is_backwards=is_backwards):
            self._show_matches(is_moved=True)

    def _matches(self) -> list[tuple[int, int, int]]:
        document = self.document()
        lines = [document.findBlockByNumber(n).text() for n in range(document.blockCount())]
        return find_in_lines(lines, self._finder.query)

    def _show_matches(self, *, is_moved: bool) -> None:
        """Highlight the matches, and show the current one if `is_moved`."""
        matches = self._matches()
        shown = self._finder.follow(matches, self._dropped)
        selections: list[QTextEdit.ExtraSelection] = []
        for number, (line, start, end) in enumerate(matches, 1):
            position = self.document().findBlockByNumber(line).position()
            selection = QTextEdit.ExtraSelection()
            selection.cursor = QTextCursor(self.document())
            selection.cursor.setPosition(position + start)
            selection.cursor.setPosition(position + end, QTextCursor.MoveMode.KeepAnchor)
            is_current = number == shown
            selection.format.setBackground(_CURRENT_COLOR if is_current else _MATCH_COLOR)
            selection.format.setForeground(QColor(Qt.GlobalColor.black))
            selections.append(selection)
        self.setExtraSelections([*self._marks(), *selections])  # the matches over the marks
        if is_moved and shown > 0:
            current = selections[shown - 1].cursor
            cursor = QTextCursor(current)
            cursor.setPosition(current.selectionStart())
            self.setTextCursor(cursor)
            self.ensureCursorVisible()
        self.matches_changed.emit(shown, len(matches))

    def _marks(self) -> list[QTextEdit.ExtraSelection]:
        """Get the selections drawn under the matches."""
        return []


class QConsole(QSearchText):
    """Read-only plain text, a block per line, the last being written.

    `set_max_lines` keeps that many lines, the line being written not counted: Qt drops
    the oldest blocks; `keep` drops them down to a count, as a filter's lines go. The user
    selects and copies the text. Each line's styled parts, if given, take their colors,
    weight, slant and underline. New lines keep the search's current match, or the next one
    if it went with the oldest lines. `set_mark` marks a line, its whole width, until the
    line goes, the text is set or `clear_mark`, in a color it takes again when the palette
    changes, as a theme's does from light to dark.
    """

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.setReadOnly(True)
        #: the line marked, from the text's first line ever, and its background's color
        self._mark: tuple[int, Callable[[], QColor]] | None = None
        #: a line was shown, or the console resized while the user read above the end: new
        #: lines don't scroll to the end, even when it shows, until the end no longer shows
        #: and the user scrolls back to it
        self._is_held = False
        #: the line marked is to be shown in the middle once the console has its size: it was
        #: marked before the user could see it, as in a tab not opened yet
        self._is_mark_late = False
        self.verticalScrollBar().valueChanged.connect(self._release)

    def set_mark(self, line: int, color: Callable[[], QColor], *, is_moved: bool) -> None:
        """Mark the block `line` with a background of `color()`; show it in the middle if moved.

        Showing it stops following the end: new lines no longer scroll to theirs.
        """
        self._mark = (self._dropped + line, color)
        self._show_matches(is_moved=False)
        if is_moved:
            self._is_mark_late = not self.isVisible()
            self._center_line(line)

    def _center_line(self, line: int) -> None:
        """Scroll to the block `line`, in the middle, and stop following the end."""
        self.setTextCursor(QTextCursor(self.document().findBlockByNumber(line)))
        self.centerCursor()
        self._is_held = True
        self._release()

    @override
    def paintEvent(self, event: QPaintEvent) -> None:
        # the first one since the line was marked: the console has its size at last
        is_late, self._is_mark_late = self._is_mark_late, False
        if is_late and self._mark is not None and self._mark[0] >= self._dropped:
            self._center_line(self._mark[0] - self._dropped)
        super().paintEvent(event)

    def clear_mark(self) -> None:
        """Mark no line."""
        if self._mark is not None:
            self._mark = None
            self._show_matches(is_moved=False)

    def _release(self) -> None:
        """Follow the end again from the next time it shows, once it no longer shows."""
        if not self._shows_end():
            self._is_held = False

    def _shows_end(self) -> bool:
        bar = self.verticalScrollBar()
        return bar.value() == bar.maximum()

    def _follows_end(self) -> bool:
        """Tell whether new lines scroll to the end."""
        return self._shows_end() and not self._is_held

    @override
    def resizeEvent(self, event: QResizeEvent) -> None:
        # a smaller console no longer shows its end, a taller one can show it: neither is the
        # user's scroll, which alone says whether to follow it
        follows = self._follows_end()
        super().resizeEvent(event)
        if follows:
            self._scroll_to_end()
        else:
            self._is_held = self._shows_end()

    @override
    def _marks(self) -> list[QTextEdit.ExtraSelection]:
        if self._mark is None or self._mark[0] < self._dropped:  # its line went
            return []
        selection = QTextEdit.ExtraSelection()
        block = self.document().findBlockByNumber(self._mark[0] - self._dropped)
        selection.cursor = QTextCursor(block)
        selection.format.setBackground(self._mark[1]())
        full_width = QTextFormat.Property.FullWidthSelection
        selection.format.setProperty(full_width, True)  # noqa: FBT003 (Qt's positional value)
        return [selection]

    @override
    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.PaletteChange:  # a theme's light or dark colors
            self._show_matches(is_moved=False)

    def set_max_lines(self, count: int) -> None:
        before = self.blockCount()
        self.setMaximumBlockCount(count + 1)
        self._dropped += before - self.blockCount()

    def keep(self, count: int) -> None:
        """Keep the last `count` lines, the line being written not counted: drop the oldest."""
        if self._drop_oldest(count):
            self._show_matches(is_moved=False)

    def _drop_oldest(self, count: int) -> bool:
        """Drop the oldest lines past `count`; tell whether some went."""
        excess = self.blockCount() - 1 - count
        if excess <= 0:
            return False
        cursor = QTextCursor(self.document())
        cursor.movePosition(
            QTextCursor.MoveOperation.NextBlock, QTextCursor.MoveMode.KeepAnchor, excess
        )
        cursor.removeSelectedText()
        self._dropped += excess
        return True

    def set_text(self, text: str, styles: Sequence[LineStyles] = ()) -> None:
        """Show `text` instead, from its end, its lines styled by `styles`, if given."""
        self.setCurrentCharFormat(QTextCharFormat())  # else the text takes the last one's
        self.setPlainText(text)
        self._style_lines(0, styles)
        self._dropped = 0
        self._mark = None
        self._is_mark_late = False
        self._is_held = False
        self._scroll_to_end()
        self._show_matches(is_moved=False)

    def add(
        self,
        lines: list[str],
        last_line: str,
        styles: Sequence[LineStyles] = (),
        *,
        kept: int,
    ) -> None:
        """End the line being written with `lines`, then write `last_line` in its place.

        `styles`, if given, style these lines, `last_line` last. The text keeps its place
        on the screen unless the end was shown. It keeps `kept` lines at most, as `keep`
        does.
        """
        follows = self._follows_end()
        cursor = QTextCursor(self.document())
        cursor.movePosition(QTextCursor.MoveOperation.End)
        cursor.movePosition(QTextCursor.MoveOperation.StartOfBlock, QTextCursor.MoveMode.KeepAnchor)
        before = self.blockCount()
        # plain: else it takes the style of the text it replaces
        cursor.insertText("\n".join([*lines, last_line]), QTextCharFormat())
        self._dropped += before + len(lines) - self.blockCount()
        styled = min(len(styles), self.blockCount())  # the oldest new lines may have gone too
        self._style_lines(self.blockCount() - styled, styles[len(styles) - styled :])
        self._drop_oldest(kept)
        if follows:
            self._scroll_to_end()
        self._release()  # the new lines moved the end away
        self._show_matches(is_moved=False)

    def _style_lines(self, first: int, styles: Sequence[LineStyles]) -> None:
        """Style the lines from the block `first` on, by `styles`, one per line."""
        document = self.document()
        for number, line_styles in enumerate(styles, start=first):
            position = document.findBlockByNumber(number).position()
            for start, end, style in line_styles:
                cursor = QTextCursor(document)
                cursor.setPosition(position + start)
                cursor.setPosition(position + end, QTextCursor.MoveMode.KeepAnchor)
                cursor.setCharFormat(_char_format(style))

    def _scroll_to_end(self) -> None:
        bar = self.verticalScrollBar()
        bar.setValue(bar.maximum())


def _char_format(style: TextStyle) -> QTextCharFormat:
    """Get the format of text in `style`."""
    text_format = QTextCharFormat()
    if style.foreground is not None:
        text_format.setForeground(QColor(style.foreground))
    if style.background is not None:
        text_format.setBackground(QColor(style.background))
    if style.is_bold:
        text_format.setFontWeight(QFont.Weight.Bold)
    text_format.setFontItalic(style.is_italic)
    text_format.setFontUnderline(style.is_underlined)
    return text_format


class QSearchField(QLineEdit):
    """A search's field: Enter emits `stepped`, with Shift for backwards; Escape clears it."""

    stepped = Signal(bool)

    @override
    def event(self, event: QEvent) -> bool:
        # before the window's shortcuts, which would take Escape first
        if (
            event.type() == QEvent.Type.ShortcutOverride
            and cast("QKeyEvent", event).key() == Qt.Key.Key_Escape
            and self.text() != ""
        ):
            event.accept()
            return True
        return super().event(event)

    @override
    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.stepped.emit(bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier))
        elif event.key() == Qt.Key.Key_Escape:
            self.clear()
        else:
            super().keyPressEvent(event)


class QSearchBox(QWidget):
    """A `QSearchText` under its controls: a search at the left, Copy and Save at the right.

    `search` and the count of its `matches` first; `copy` and `save` at the right, as a
    large table's export.
    """

    def __init__(self, text: QSearchText) -> None:
        super().__init__()
        self.text = text
        # a child before the controls: first in the focus chain, a window opens with the focus
        # in the text
        text.setParent(self)
        self.search = QSearchField()
        self.search.setClearButtonEnabled(True)
        self.matches = plain_label()
        self.copy = QToolButton()
        self.save = QToolButton()
        #: the row of the controls, above the text
        self.controls = controls = QHBoxLayout()
        controls.addWidget(self.search)
        controls.addWidget(self.matches)
        controls.addStretch(1)
        for button in (self.copy, self.save):
            button.setAutoRaise(True)
            controls.addWidget(button)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addLayout(controls)
        layout.addWidget(self.text, 1)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.search.textChanged.connect(self.text.set_query)
        self.search.stepped.connect(lambda is_backwards: self.text.step(is_backwards=is_backwards))

    def set_text_height(self, height: int | None) -> None:
        """Make the text `height` pixels tall; None: as tall as the room it's given."""
        if height is None:
            self.text.setMinimumHeight(0)
            self.text.setMaximumHeight(_QWIDGETSIZE_MAX)
        else:
            self.text.setFixedHeight(height)
        # a set height takes none of the column's spare height
        vertical = QSizePolicy.Policy.Expanding if height is None else QSizePolicy.Policy.Fixed
        self.setSizePolicy(QSizePolicy.Policy.Expanding, vertical)

    def set_texts(self, texts: Mapping[str, str]) -> None:
        """Name the controls, by what they're for (see `CONSOLE_TEXTS` and `EDITOR_TEXTS`)."""
        self.save.setText(plain_title(f"{texts.get('save', '')}…"))
        self.copy.setText(plain_title(texts.get("copy", "")))
        self.search.setPlaceholderText(texts.get("search", ""))

    def show_matches(self, current: int, count: int, texts: Mapping[str, str]) -> None:
        """Show the search's count of matches, in `texts`' words: none without a search."""
        self.matches.setText(matches_text(texts, self.search.text(), current, count))


class QConsoleBox(QSearchBox):
    """A `QConsole` under its controls."""

    text: QConsole

    def __init__(self) -> None:
        super().__init__(QConsole())
