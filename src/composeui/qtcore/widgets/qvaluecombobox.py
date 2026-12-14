from __future__ import annotations

from typing import TYPE_CHECKING, Any, Generic, Optional, TypeVar

from qtpy.QtCore import QSignalBlocker, Qt, Signal, Slot
from qtpy.QtGui import QFont, QPainter, QPalette
from qtpy.QtWidgets import (
    QApplication,
    QComboBox,
    QFrame,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QVBoxLayout,
    QWidget,
)
from typing_extensions import override

if TYPE_CHECKING:
    from qtpy.QtGui import QKeyEvent, QMouseEvent, QPaintEvent

TValue = TypeVar("TValue")

#: the keys of the search field that move in the list under it
_LIST_KEYS = (Qt.Key.Key_Up, Qt.Key.Key_Down, Qt.Key.Key_PageUp, Qt.Key.Key_PageDown)


class _SearchField(QLineEdit):
    """The search field of a combobox's list: the arrow keys move in the list, Enter picks."""

    picked = Signal()
    escaped = Signal()

    def __init__(self, choices: QListWidget) -> None:
        super().__init__()
        self._choices = choices
        self.setClearButtonEnabled(True)

    @override
    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() in _LIST_KEYS:
            QApplication.sendEvent(self._choices, event)
        elif event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.picked.emit()
        elif event.key() == Qt.Key.Key_Escape:
            self.escaped.emit()
        else:
            super().keyPressEvent(event)


class _SearchPopup(QFrame):
    """A combobox's list with a search field above it, in a pop-up window.

    `picked` gives the label of the choice that the user clicked, or the one current when
    they pressed Enter.
    """

    picked = Signal(str)

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent, Qt.WindowType.Popup)
        self._owner = parent
        self.setFrameShape(QFrame.Shape.StyledPanel)
        self.choices = QListWidget()
        self.choices.setMaximumHeight(300)
        self.search_field = _SearchField(self.choices)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.addWidget(self.search_field)
        layout.addWidget(self.choices)
        self.choices.itemClicked.connect(self._pick_item)
        self.search_field.picked.connect(self._pick_current)
        self.search_field.escaped.connect(self.hide)

    @override
    def paintEvent(self, event: QPaintEvent) -> None:
        # in the palette's mid color, not Fusion's frame: darker than the window, the frame
        # doesn't show on a dark window, which the pop-up covers
        painter = QPainter(self)
        painter.setPen(self.palette().color(QPalette.ColorRole.Mid))
        painter.drawRect(self.rect().adjusted(0, 0, -1, -1))

    def show_choices(self, labels: list[str], more: str, current: str) -> None:
        """Show the choices `labels`, then the line `more` unless it's empty."""
        self.choices.clear()
        self.choices.addItems(labels)
        if more != "":
            line = QListWidgetItem(more)
            line.setFlags(Qt.ItemFlag.NoItemFlags)  # not a choice
            font = QFont(line.font())
            font.setItalic(True)
            line.setFont(font)
            self.choices.addItem(line)
        self.choices.setCurrentRow(labels.index(current) if current in labels else 0)

    @override
    def mousePressEvent(self, event: QMouseEvent) -> None:  # pragma: no cover
        # a press outside closes the pop-up, and Qt then replays it: not over the combobox,
        # whose click would open it again, as Qt's own combobox list does. Only a window
        # system's grab sends a pop-up the presses outside it: never offscreen, as the tests run
        position = self._owner.mapFromGlobal(event.globalPosition().toPoint())
        self.setAttribute(
            Qt.WidgetAttribute.WA_NoMouseReplay, self._owner.rect().contains(position)
        )
        super().mousePressEvent(event)

    @Slot(QListWidgetItem)
    def _pick_item(self, item: QListWidgetItem) -> None:
        if item.flags() & Qt.ItemFlag.ItemIsEnabled:
            self.picked.emit(item.text())

    @Slot()
    def _pick_current(self) -> None:
        item = self.choices.currentItem()
        if item is not None:
            self._pick_item(item)


class QValueComboBox(QComboBox, Generic[TValue]):
    """A combobox that maps display labels to typed values.

    With a search (`set_has_search`), its list is a pop-up of its own: a search field, whose
    text `searched` gives, above the choices that `show_choices` shows.
    """

    # Emitted with the newly selected value whenever the current item changes
    current_value_changed = Signal(object)
    #: the text of the search field, as the user edited it
    searched = Signal(str)
    #: the user opened the list with a search
    opened = Signal()

    def __init__(self, values: dict[str, TValue], *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.set_values(values)
        self.currentIndexChanged.connect(self._emit_current_value_changed)
        self.search_popup: Optional[_SearchPopup] = None
        self._shown: tuple[list[str], str] = ([], "")

    def set_current_value(self, value: TValue | None) -> None:
        """Select the item of `value`: none for None, unless None is one of the items."""
        # not `findData`, which finds no item holding None
        index = next((i for i in range(self.count()) if self.itemData(i) == value), -1)
        self.setCurrentIndex(index)

    def set_values(self, values: dict[str, TValue]) -> None:
        """Replace all items with the given label-to-value mapping."""
        with QSignalBlocker(self):
            self.clear()
            for text, user_data in values.items():
                self.addItem(text, userData=user_data)

    def set_has_search(self, *, has_search: bool) -> None:
        """Open a list with a search field, or the combobox's own list."""
        if has_search and self.search_popup is None:
            self.search_popup = _SearchPopup(self)
            self.search_popup.search_field.textEdited.connect(self.searched)
            self.search_popup.picked.connect(self._pick)
        elif not has_search and self.search_popup is not None:
            self.search_popup.hide()
            self.search_popup.deleteLater()
            self.search_popup = None

    def set_search(self, text: str) -> None:
        """Show `text` in the search field, as the code set it."""
        if self.search_popup is not None and self.search_popup.search_field.text() != text:
            self.search_popup.search_field.setText(text)

    def set_search_text(self, text: str) -> None:
        """Show `text` as the search field's placeholder."""
        if self.search_popup is not None:
            self.search_popup.search_field.setPlaceholderText(text)

    def show_choices(self, labels: list[str], more: str) -> None:
        """Show these choices in the list with a search, then the line `more`."""
        self._shown = (labels, more)
        if self.search_popup is not None:
            self.search_popup.show_choices(labels, more, self.currentText())

    @override
    def showPopup(self) -> None:
        popup = self.search_popup
        if popup is None:
            super().showPopup()
            return
        self.show_choices(*self._shown)  # the current choice in the list
        popup.setMinimumWidth(self.width())
        position = self.mapToGlobal(self.rect().bottomLeft())
        top = self.mapToGlobal(self.rect().topLeft()).y()
        height = popup.sizeHint().height()
        screen = self.screen().availableGeometry()
        # no room under the combobox, but more above: above it, as Qt's own list opens
        room_below = screen.bottom() - position.y()
        if height > room_below and top - screen.top() > room_below:
            position.setY(max(screen.top(), top - height))
        popup.move(position)
        popup.show()
        popup.search_field.setFocus()
        self.opened.emit()

    @override
    def hidePopup(self) -> None:
        if self.search_popup is not None:
            self.search_popup.hide()
        super().hidePopup()

    @Slot(str)
    def _pick(self, label: str) -> None:
        """Pick the choice `label` in the list with a search, as the user did."""
        self.hidePopup()
        self.setCurrentIndex(self.findText(label))

    @Slot(int)
    def _emit_current_value_changed(self, index: int) -> None:
        """Emit current_value_changed when currentIndexChanged is triggered."""
        user_data = self.itemData(index, role=Qt.ItemDataRole.UserRole)
        self.current_value_changed.emit(user_data)
