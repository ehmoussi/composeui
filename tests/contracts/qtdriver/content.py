"""The texts, images, consoles, metrics and messages, on Qt."""

from __future__ import annotations

from typing import TYPE_CHECKING, Literal, Optional, cast
from unittest import mock

from qtpy.QtCore import Qt
from qtpy.QtGui import QFont, QTextCharFormat, QTextCursor, QTextFormat
from qtpy.QtWidgets import (
    QFileDialog,
    QLabel,
    QProgressBar,
    QStatusBar,
    QTextBrowser,
    QToolButton,
)

from composeui.qtcore.widgets.qconsole import QConsoleBox
from composeui.qtcore.widgets.qimagelabel import QImageLabel
from composeui.qtcore.widgets.qmetric import QMetric
from tests.contracts.driver import check_worked
from tests.contracts.qtdriver.base import QtBase, _label, _widget
from tests.contracts.support import color_name, look_of, status_groups

if TYPE_CHECKING:
    from pathlib import Path

    from qtpy.QtWidgets import QWidget

    from composeui.core.view import MainView, View


class QtContent(QtBase):
    def notification_message(self, view: View) -> str:
        bar = _widget(view)
        if not bar.isVisible():
            return ""
        label = bar.findChild(QLabel)
        assert isinstance(label, QLabel)
        assert label.text() != ""  # a bar that takes room holds a message
        return label.text()

    async def close_notification(self, view: View) -> None:
        button = _widget(view).findChild(QToolButton)
        assert isinstance(button, QToolButton)
        self._qtbot.mouseClick(button, Qt.MouseButton.LeftButton)

    def status_message(self, view: View) -> str:
        bar = _widget(view)
        assert isinstance(bar, QStatusBar)
        return bar.currentMessage()

    def status_zones(self, view: MainView) -> list[str]:
        for group in status_groups(view):
            check_worked(group)
        bar = _widget(view.status_bar)
        zones = [
            (label.x(), label.text()) for label in bar.findChildren(QLabel) if label.isVisible()
        ]
        zones += [
            (progress.x(), str(progress.value()))
            for progress in bar.findChildren(QProgressBar)
            if progress.isVisible()
        ]
        return [shown for _x, shown in sorted(zones)]

    def log_text(self, view: View) -> str:
        return _label(view).text()

    def label_text(self, view: View) -> str:
        label = _label(view)
        assert label.textFormat() == Qt.TextFormat.PlainText  # else it can draw another text
        return label.text()

    def markdown_blocks(self, view: View) -> list[tuple[str, str]]:
        browser = _widget(view)
        assert isinstance(browser, QTextBrowser)
        blocks = []
        block = browser.document().firstBlock()
        while block.isValid():
            level = block.blockFormat().headingLevel()
            kind = f"h{level}" if level > 0 else "text" if block.textList() is None else "item"
            blocks.append((kind, block.text()))
            block = block.next()
        return blocks

    def image_text(self, view: View) -> str:
        label = _widget(view)
        assert isinstance(label, QImageLabel)
        assert label._image.isNull()  # noqa: SLF001 (what it draws in place of its text)
        assert label.textFormat() == Qt.TextFormat.PlainText  # else it can draw another text
        return label.text()

    def drawing_text(self, view: View) -> str:
        return _widget(view).accessibleDescription()

    def progress(self, view: View) -> Optional[tuple[int, int]]:
        bar = _widget(view)
        assert isinstance(bar, QProgressBar)
        assert bar.minimum() == 0
        # an empty range is Qt's bar for a task of unknown length
        return None if bar.maximum() == 0 else (bar.value(), bar.maximum())

    def metric_texts(self, view: View) -> list[str]:
        labels = [label for label in _widget(view).findChildren(QLabel) if label.isVisible()]
        for label in labels:  # else it can draw another text
            assert label.textFormat() == Qt.TextFormat.PlainText
        return [label.text() for label in sorted(labels, key=lambda label: label.y())]

    def badge_color(self, view: View) -> Literal["green", "red", "gray"]:
        metric = _widget(view)
        assert isinstance(metric, QMetric)
        assert metric.badge.isVisible()
        metric.badge.ensurePolished()  # its palette takes its style's color
        color = metric.badge.palette().color(metric.badge.foregroundRole())
        return color_name(color.red(), color.green(), color.blue())

    def console_text(self, view: View) -> str:
        return _console(view).text.toPlainText()

    def marked_lines(self, view: View) -> list[str]:
        marked = []
        for selection in _console(view).text.extraSelections():
            # PySide's stubs type these fields as `...`
            cursor = cast("QTextCursor", selection.cursor)
            text_format = cast("QTextCharFormat", selection.format)
            if text_format.boolProperty(QTextFormat.Property.FullWidthSelection):
                marked.append(cursor.block().text())
        return marked

    def styled_parts(self, view: View) -> list[tuple[str, str]]:
        parts = []
        block = _console(view).text.document().firstBlock()
        while block.isValid():
            for part in block.textFormats():
                # PySide's stubs type these fields as `...`
                start, length = cast("int", part.start), cast("int", part.length)
                look = _look(cast("QTextCharFormat", part.format))
                if look != "":
                    parts.append((block.text()[start : start + length], look))
            block = block.next()
        return parts

    async def save_console(self, view: View, folder: Path) -> Path:
        picked: list[Path] = []

        def pick(_parent: QWidget, _caption: str, name: str) -> tuple[str, str]:
            picked.append(folder / name)
            return str(picked[0]), ""

        with mock.patch.object(QFileDialog, "getSaveFileName", pick):
            self._qtbot.mouseClick(_console(view).save, Qt.MouseButton.LeftButton)
        (path,) = picked
        return path


def _console(view: View) -> QConsoleBox:
    box = _widget(view)
    assert isinstance(box, QConsoleBox)
    return box


def _look(text_format: QTextCharFormat) -> str:
    color, background = text_format.foreground(), text_format.background()
    return look_of(
        None if color.style() == Qt.BrushStyle.NoBrush else color.color().name(),
        None if background.style() == Qt.BrushStyle.NoBrush else background.color().name(),
        is_bold=text_format.fontWeight() == QFont.Weight.Bold,
        is_italic=text_format.fontItalic(),
        is_underlined=text_format.fontUnderline(),
    )
