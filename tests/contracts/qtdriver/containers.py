"""The tabs, expanders, splitters, lists and layouts, on Qt."""

from __future__ import annotations

from collections import defaultdict
from typing import TYPE_CHECKING, Optional

from qtpy.QtCore import QCoreApplication, QPoint, Qt
from qtpy.QtWidgets import QGroupBox, QLabel, QSplitter, QTabBar, QTabWidget

from composeui.core.view import PageView
from composeui.qtcore.widgets.qexpander import QExpander
from tests.contracts.driver import check_worked
from tests.contracts.qtdriver.base import QtBase, _drawn, _widget
from tests.qtcore.support import _move_pressed, _press, _release

if TYPE_CHECKING:
    from composeui.core.view import ExpanderView, SplitterView, TabView, View


class QtContainers(QtBase):
    def shown_lines(self, view: View) -> list[list[str]]:
        if isinstance(view, PageView) and view.renderer is None:  # built as it is first shown
            check_worked(view)
            return []
        container = _widget(view)
        QCoreApplication.processEvents()  # the layouts place what changed just now
        lines: defaultdict[int, list[tuple[int, str]]] = defaultdict(list)
        for label in container.findChildren(QLabel):
            if label.isVisible():
                corner = label.mapTo(container, QPoint(0, 0))
                lines[corner.y()].append((corner.x(), label.text()))
        return [[text for _, text in sorted(line)] for _, line in sorted(lines.items())]

    def frame_title(self, view: View) -> Optional[str]:
        layout = _widget(view)
        return _drawn(layout.title()) if isinstance(layout, QGroupBox) else None

    def tabs(self, view: TabView) -> list[str]:
        for tab in view.tabs:
            check_worked(tab)
        tab_widget = _tab_widget(view)
        bar = tab_widget.tabBar()
        tabs: list[str] = []
        for index in range(tab_widget.count()):
            if not tab_widget.isTabVisible(index):
                continue
            badge = bar.tabButton(index, QTabBar.ButtonPosition.RightSide)
            tabs.append(
                ("> " if index == tab_widget.currentIndex() else "")
                + _drawn(tab_widget.tabText(index))
                + (f" {badge.text()}" if isinstance(badge, QLabel) else "")
                + ("" if bar.isEnabled() and bar.isTabEnabled(index) else " (off)")
            )
        return tabs

    async def click_tab(self, view: TabView, title: str) -> None:
        tab_widget = _tab_widget(view)
        titles = [_drawn(tab_widget.tabText(index)) for index in range(tab_widget.count())]
        bar = tab_widget.tabBar()
        place = bar.tabRect(titles.index(title)).center()
        self._qtbot.mouseClick(bar, Qt.MouseButton.LeftButton, pos=place)

    def expander_title(self, view: ExpanderView) -> tuple[str, bool]:
        header = _expander(view).header
        return _drawn(header.text()), header.arrowType() == Qt.ArrowType.DownArrow

    async def click_expander(self, view: ExpanderView) -> None:
        self._qtbot.mouseClick(_expander(view).header, Qt.MouseButton.LeftButton)

    def pane_shares(self, view: SplitterView) -> list[int]:
        QCoreApplication.processEvents()  # the splitter shares its length again
        sizes = _splitter(view).sizes()
        return [round(100 * size / sum(sizes)) for size in sizes]

    async def drag_border(self, view: SplitterView, border: int, percent: int) -> None:
        splitter = _splitter(view)
        QCoreApplication.processEvents()  # the splitter places its borders
        handle = splitter.handle(border + 1)  # the first one is before the first pane, hidden
        pixels = round(percent * sum(splitter.sizes()) / 100)
        is_across = splitter.orientation() == Qt.Orientation.Vertical
        start = handle.rect().center()
        end = start + (QPoint(0, pixels) if is_across else QPoint(pixels, 0))
        _press(handle, start)
        if percent != 0:
            _move_pressed(handle, end)
        _release(handle, start)  # the border followed the mouse

    async def press_border(self, view: SplitterView, border: int, step: int) -> None:
        splitter = _splitter(view)
        QCoreApplication.processEvents()  # the splitter places its borders
        back, on = (
            (Qt.Key.Key_Up, Qt.Key.Key_Down)
            if splitter.orientation() == Qt.Orientation.Vertical
            else (Qt.Key.Key_Left, Qt.Key.Key_Right)
        )
        handle = splitter.handle(border + 1)
        handle.setFocus()
        self._qtbot.keyClick(handle, on if step > 0 else back)


def _tab_widget(view: View) -> QTabWidget:
    tab_widget = _widget(view)
    assert isinstance(tab_widget, QTabWidget)
    return tab_widget


def _expander(view: View) -> QExpander:
    expander = _widget(view)
    assert isinstance(expander, QExpander)
    return expander


def _splitter(view: View) -> QSplitter:
    splitter = _widget(view)
    assert isinstance(splitter, QSplitter)
    return splitter
