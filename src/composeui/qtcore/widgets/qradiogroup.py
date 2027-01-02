from __future__ import annotations

from typing import TYPE_CHECKING, Any, Union

from qtpy.QtCore import Signal, Slot
from qtpy.QtWidgets import (
    QAbstractButton,
    QButtonGroup,
    QRadioButton,
    QVBoxLayout,
    QWidget,
)
from typing_extensions import override

from composeui.qtcore.taborder import put_in_tab_order, tab_anchor
from composeui.qtcore.widgets.qflowlayout import QFlowLayout
from composeui.qtcore.widgets.qplaintext import plain_title

if TYPE_CHECKING:
    from qtpy.QtGui import QResizeEvent


class QRadioGroup(QWidget):
    """Radio buttons side by side, wrapping onto the next line, or one above the other.

    It is as high as its buttons take at its width (`_fit_height`). `value_changed` reports
    the value of the button the user clicks.
    """

    value_changed = Signal(object)

    def __init__(self, values: dict[str, Any], *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        outer = QVBoxLayout()
        outer.setContentsMargins(0, 0, 0, 0)
        self.setLayout(outer)
        self._is_vertical = False
        self._tab_anchor = tab_anchor(self)
        self._buttons = QWidget()
        self._layout: Union[QFlowLayout, QVBoxLayout] = self._make_layout()
        self._buttons.setLayout(self._layout)
        outer.addWidget(self._buttons)
        self._button_group = QButtonGroup(self)
        self._button_group.setExclusive(True)
        self._button_group.idClicked.connect(self._emit_value_changed_signal)
        self._values: dict[str, Any] = {}
        self.set_values(values)

    def _make_layout(self) -> Union[QFlowLayout, QVBoxLayout]:
        if self._is_vertical:
            layout = QVBoxLayout()
            layout.setContentsMargins(0, 0, 0, 0)
            return layout
        # the buttons packed at the start, as on the web, and as wide as one line asks
        return QFlowLayout(one_line_hint=True)

    def set_vertical(self, is_vertical: bool) -> None:
        """Put the buttons one above the other, or side by side."""
        if is_vertical == self._is_vertical:
            return
        self._is_vertical = is_vertical
        old = self._buttons
        for button in self._button_group.buttons():
            self._layout.removeWidget(button)  # the old layout places them no more
        self._buttons = QWidget()
        self._layout = self._make_layout()
        self._buttons.setLayout(self._layout)
        for button in self._button_group.buttons():
            self._add(button)  # the same buttons: they keep their state
        layout = self.layout()
        assert layout is not None
        layout.replaceWidget(old, self._buttons)
        # detached at once, as a button in `set_values`
        old.setParent(None)
        old.deleteLater()
        put_in_tab_order(self._tab_anchor, self._button_group.buttons())
        self._fit_height()

    def _add(self, button: QAbstractButton) -> None:
        if isinstance(self._layout, QFlowLayout):
            self._layout.insert_widget(self._layout.count(), button)
        else:
            self._layout.addWidget(button)

    def set_values(self, values: dict[str, Any]) -> None:
        """Rebuild the radio buttons for a new set of options."""
        for button in self._button_group.buttons():
            self._button_group.removeButton(button)
            self._layout.removeWidget(button)
            # detached at once: `deleteLater` alone leaves it a visible child, drawn
            # next to the new buttons until the event loop gets to deleting it
            button.setParent(None)
            button.deleteLater()
        self._values = values
        for i, value_text in enumerate(self._values):
            button = QRadioButton(plain_title(value_text))
            self._add(button)
            self._button_group.addButton(button, i)
        put_in_tab_order(self._tab_anchor, self._button_group.buttons())
        self._fit_height()

    def _fit_height(self) -> None:
        """Be as high as the buttons' lines at the group's width, or as their column.

        Not left to the layout that holds it: a form's row gives a group that wraps the
        height of one line after some changes, and a column gives a group its spare height.
        """
        if isinstance(self._layout, QFlowLayout):
            self.setFixedHeight(self._layout.heightForWidth(self.width()))
        else:
            self.setFixedHeight(self._layout.sizeHint().height())

    @override
    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._fit_height()  # a narrower group wraps its buttons onto more lines

    def set_value(self, value: Any) -> None:
        for button_id, value_raw in enumerate(self._values.values()):
            if value == value_raw:
                self._button_group.button(button_id).setChecked(True)
                return
        # an exclusive group refuses to leave no button checked
        self._button_group.setExclusive(False)
        for button in self._button_group.buttons():
            button.setChecked(False)
        self._button_group.setExclusive(True)

    @Slot()
    def _emit_value_changed_signal(self, button_id: int) -> None:
        """Emit the value changed signal."""
        self.value_changed.emit(list(self._values.values())[button_id])
