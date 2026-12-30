"""The entry of a router's page: a button of its action, its badge, and the side list of them."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from qtpy.QtCore import QRect, Qt
from qtpy.QtGui import QIcon, QPalette
from qtpy.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QSizePolicy,
    QStyle,
    QStyleOptionToolButton,
    QStylePainter,
    QToolBar,
    QToolButton,
    QVBoxLayout,
    QWidget,
)
from typing_extensions import override

from composeui.qtcore.widgets.qplaintext import TITLE_FLAGS, plain_label

if TYPE_CHECKING:
    from qtpy.QtGui import QAction, QPaintEvent

#: a badge, of a page's entry or of a tab: a gray tint, which reads in a light or a dark
#: palette, with rounded ends; a radius over half the height would draw none
BADGE_STYLE = (
    "QLabel {{ border-radius: {radius}px; padding: 0px 6px;"
    " background: rgba(128, 128, 128, 0.25); }}"
)


class _RowButton(QToolButton):
    """A tool button as wide as its row, its icon and text on the left, as a list's rows."""

    @override
    def paintEvent(self, _event: QPaintEvent) -> None:
        painter = QStylePainter(self)
        option = QStyleOptionToolButton()
        self.initStyleOption(option)
        # the button's own icon: PySide's `option.icon` is cleared with the option's
        text, icon = option.text, self.icon()
        option.text = ""
        option.icon = QIcon()
        # the panel only: hovered, pressed or checked
        painter.drawComplexControl(QStyle.ComplexControl.CC_ToolButton, option)
        margin = self.style().pixelMetric(QStyle.PixelMetric.PM_ButtonMargin)
        area = self.rect().adjusted(margin, 0, -margin, 0)
        if not icon.isNull():
            size = self.iconSize()
            mode = QIcon.Mode.Normal if self.isEnabled() else QIcon.Mode.Disabled
            pixmap = icon.pixmap(size, mode)
            top = area.top() + (area.height() - size.height()) // 2
            painter.drawPixmap(area.left(), top, pixmap)
            area = QRect(area).adjusted(size.width() + margin, 0, 0, 0)
        painter.drawItemText(
            area,
            TITLE_FLAGS,
            self.palette(),
            self.isEnabled(),
            text,
            QPalette.ColorRole.ButtonText,
        )


class _TabButton(QToolButton):
    """A tool button drawn as a tab: a text, underlined for the page shown, without a frame."""

    #: the height of the line under the page shown
    _LINE = 2

    @override
    def paintEvent(self, _event: QPaintEvent) -> None:
        painter = QStylePainter(self)
        option = QStyleOptionToolButton()
        self.initStyleOption(option)
        # neither pressed nor checked: only the pointer draws a panel
        option.state &= ~(QStyle.StateFlag.State_On | QStyle.StateFlag.State_Sunken)
        palette = self.palette()
        if not self.isChecked():
            option.palette.setColor(
                QPalette.ColorRole.ButtonText, palette.color(QPalette.ColorRole.PlaceholderText)
            )
        painter.drawComplexControl(QStyle.ComplexControl.CC_ToolButton, option)
        if self.isChecked():
            line = self.rect().adjusted(0, self.height() - self._LINE, 0, 0)
            painter.fillRect(line, palette.color(QPalette.ColorRole.Highlight))


class QPageEntry(QWidget):
    """A page's entry: a button of the page's action, then its badge, if any.

    The button follows the action: its text, icon, enabled and checked states. Its `holder`,
    the router's toolbar or side list, shows it.
    """

    def __init__(
        self,
        action: QAction,
        holder: QPageToolBar | QPageList,
        button: QToolButton,
        **kwargs: Any,
    ) -> None:
        super().__init__(**kwargs)
        self.holder = holder
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        self.button = button
        self.button.setAutoRaise(True)
        self.button.setDefaultAction(action)
        self._action = action
        self._badge = plain_label()
        self._badge.setVisible(False)
        layout.addWidget(self.button)
        layout.addWidget(self._badge)
        #: its group's heading in a side list; empty, none
        self.section = ""

    @property
    def badge(self) -> str:
        return self._badge.text()

    def set_badge(self, badge: str) -> None:
        """Show `badge` after the button; empty, none. Screen readers read it with the text."""
        self._badge.setText(badge)
        self._badge.setStyleSheet(
            BADGE_STYLE.format(radius=self._badge.fontMetrics().height() // 2)
        )
        self._badge.setVisible(badge != "")
        # a name takes no mark: the action's text before its `plain_title`
        title = self._action.text().replace("&&", "&")
        self.button.setAccessibleName(f"{title} {badge}" if badge else "")


class QPageToolBar(QToolBar):
    """The toolbar of a router's pages, which the window docks: their entries in a row.

    The entries of the pages inside a page (`is_inner`) are drawn as tabs, apart from the main
    pages' above them.
    """

    def __init__(self, *, is_inner: bool = False, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self._is_inner = is_inner
        self.setMovable(False)
        self.toggleViewAction().setVisible(False)  # no way to close it
        #: the toolbar's action of each entry, which shows it
        self._shown_by: dict[QPageEntry, QAction] = {}

    def add_entry(self, action: QAction) -> QPageEntry:
        """Add the entry of a page's `action` at the end of the row, and return it."""
        button = _TabButton() if self._is_inner else QToolButton()
        # as the toolbar shows an action's button: its icon alone, if it has one
        button.setToolButtonStyle(self.toolButtonStyle())
        self.toolButtonStyleChanged.connect(button.setToolButtonStyle)
        entry = QPageEntry(action, self, button)
        self._shown_by[entry] = self.addWidget(entry)
        return entry

    def set_section(self, entry: QPageEntry, section: str) -> None:
        entry.section = section  # the toolbar shows no section

    def set_entry_visible(self, entry: QPageEntry, is_visible: bool) -> None:
        self._shown_by[entry].setVisible(is_visible)


class QPageList(QWidget):
    """The side list of a router's pages: its entries, under the heading of their section.

    The entries that follow one another with the same section go under one heading; a
    section whose entries are all hidden hides its heading too.
    """

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self._layout = QVBoxLayout(self)
        # apart from the sidebar's content below it
        self._layout.setContentsMargins(0, 0, 0, 12)
        self._layout.setSpacing(0)
        self._entries: list[QPageEntry] = []
        #: each section's heading, and the entries under it
        self._sections: list[tuple[QLabel, list[QPageEntry]]] = []

    def add_entry(self, action: QAction) -> QPageEntry:
        """Add the entry of a page's `action` at the end of the list, and return it."""
        button = _RowButton()
        button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        entry = QPageEntry(action, self, button)
        self._entries.append(entry)
        self.lay_out()
        return entry

    def set_section(self, entry: QPageEntry, section: str) -> None:
        entry.section = section
        self.lay_out()

    def set_entry_visible(self, entry: QPageEntry, is_visible: bool) -> None:
        entry.setVisible(is_visible)
        self._show_headings()

    def lay_out(self) -> None:
        """Put the entries in order, a heading before each group with a section."""
        while self._layout.count() > 0:
            self._layout.takeAt(0)
        for heading, _ in self._sections:
            heading.deleteLater()
        self._sections = []
        section: str | None = None
        for entry in self._entries:
            if entry.section != section:
                section = entry.section
                if section != "":
                    heading = plain_label()
                    heading.setText(section)
                    font = heading.font()
                    font.setBold(True)
                    heading.setFont(font)
                    # its text in line with the entries' (`_RowButton`)
                    margin = self.style().pixelMetric(QStyle.PixelMetric.PM_ButtonMargin)
                    heading.setContentsMargins(margin, 8, margin, 2)
                    self._sections.append((heading, []))
                    self._layout.addWidget(heading)
            self._layout.addWidget(entry)
            if section:
                self._sections[-1][1].append(entry)
        self._show_headings()

    def _show_headings(self) -> None:
        for heading, entries in self._sections:
            heading.setVisible(any(not entry.isHidden() for entry in entries))
