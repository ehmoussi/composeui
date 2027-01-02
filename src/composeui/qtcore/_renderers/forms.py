"""Qt form renderers and the shared form-row widget cache."""

from __future__ import annotations

import weakref
from typing import Any, cast

from qtpy.QtWidgets import QFormLayout, QGroupBox, QLabel, QVBoxLayout, QWidget
from typing_extensions import override

from composeui.core.renderer import RendererContainer
from composeui.core.view import (
    DialogView,
    FormLabel,
    FormRowView,
    FormView,
    GroupFormView,
    View,
)
from composeui.qtcore.qtrenderer import QtWidgetRenderer
from composeui.qtcore.widgets.qformlabel import QFormLabel
from composeui.qtcore.widgets.qleastformlayout import QLeastFormLayout
from composeui.qtcore.widgets.qplaintext import plain_title


class QtFormLabelRenderer(QtWidgetRenderer[FormRowView, QFormLabel]):
    """A form row's label beside its field, hidden while the row has none (`label` None).

    In a form's layout, a row without a label lays its field across both columns: the
    label taking or leaving its place moves the row (see `_place`).
    """

    _is_row_part = True

    def __init__(self, view: FormRowView) -> None:
        super().__init__(view)
        self._refresh_dispatcher.update(
            {"label": self._refresh_label, "is_visible": self._refresh_label_visible}
        )

    @override
    def render(self) -> None:
        if self._rendered_object is None:
            self._rendered_object = QFormLabel()
            self.refresh()

    def _refresh_label(
        self, view: FormRowView, rendered_object: QFormLabel, value: str | FormLabel | None
    ) -> None:
        label = FormLabel.of(value)
        rendered_object.set_text("" if label is None else label.text)
        rendered_object.set_help("" if label is None else label.help)
        rendered_object.set_help_button_text("" if label is None else label.help_button_text)
        self._place(rendered_object, shown=label is not None)
        self._refresh_visible(view, rendered_object, view.is_visible and label is not None)

    def _refresh_label_visible(
        self, view: FormRowView, rendered_object: QFormLabel, value: bool
    ) -> None:
        # shown with the row, while it has a label
        self._refresh_visible(view, rendered_object, value and view.label is not None)

    def _place(self, rendered_object: QFormLabel, *, shown: bool) -> None:
        """Put the label in its row's form layout, or take it out, as `shown` says.

        Nothing before the row is in a layout: `QtFormRenderer.add_row` reads the label then.
        """
        assert isinstance(self._view.renderer, RendererContainer)  # a row's label's
        field = self._view.renderer.get_renderer("field")
        assert isinstance(field, QtWidgetRenderer)  # a row's field, rendered by this backend
        # none while the field isn't rendered yet, or not in its row's layout yet
        field_widget = field.qt_object if isinstance(field.qt_object, QWidget) else None
        field_container = None if field_widget is None else field_widget.parentWidget()
        holder = None if field_container is None else field_container.parentWidget()
        layout = None if holder is None else holder.layout()
        if field_container is None or not isinstance(layout, QFormLayout):
            return
        row = _row_of(layout, field_container)
        if row == -1 or (_row_of(layout, rendered_object) != -1) == shown:
            return
        # the row's widgets stay children of the layout's widget, taken out of the layout
        layout.takeRow(row)
        if shown:
            layout.insertRow(row, rendered_object, field_container)
        else:
            layout.insertRow(row, field_container)


def _row_of(layout: QFormLayout, widget: QWidget) -> int:
    """Get the row of `layout` holding `widget`, -1 if none."""
    position = cast("tuple[int, QFormLayout.ItemRole]", layout.getWidgetPosition(widget))
    return position[0]


class QtFormRenderer(QtWidgetRenderer[FormView, QWidget]):
    @override
    def render(self) -> None:
        if self._rendered_object is None:
            if isinstance(self._view, GroupFormView):
                self._rendered_object = QGroupBox()
            else:
                self._rendered_object = QWidget()
            layout = QLeastFormLayout()
            self._rendered_object.setLayout(layout)
            for view in self._view.content_views:
                if isinstance(view, FormRowView) and isinstance(view.renderer, RendererContainer):
                    self.add_row(layout, view, view.renderer)
                # another view, e.g. a table, as wide as the form; a dialog opens over the
                # window instead (see `containers._adopt_dialogs`)
                elif (widget := _widget_of(view)) is not None and not isinstance(view, DialogView):
                    layout.addRow(widget)
                # else a view this backend doesn't register: left out
            log = self._view.log_view.renderer
            assert isinstance(log, QtWidgetRenderer)
            assert isinstance(log.qt_object, QWidget)
            layout.addRow(log.qt_object)
            self.refresh()

    @classmethod
    def add_row(
        cls, layout: QFormLayout, row: FormRowView, row_renderer: RendererContainer[View]
    ) -> None:
        """Add `row` to `layout`: its label, beside its field above its message."""
        field_container = QWidget()
        field_container_layout = QVBoxLayout(field_container)
        # avoid extra row spacing
        field_container_layout.setContentsMargins(0, 0, 0, 0)
        field_container_layout.addWidget(cls._get_field_object(row_renderer))
        field_container_layout.addWidget(cls._get_log_object(row_renderer))
        if row.label is not None:
            layout.addRow(cls._get_label_object(row_renderer), field_container)
        else:
            # the label, hidden, a child of the form's widget before its field: Tab goes from
            # its "?" button, if it gets one, to its field
            cls._get_label_object(row_renderer).setParent(layout.parentWidget())
            layout.addRow(field_container)  # across both columns

    @staticmethod
    def _get_field_object(field_row_renderer: RendererContainer[View]) -> QWidget:
        field_renderer = field_row_renderer.get_renderer("field")
        assert isinstance(field_renderer, QtWidgetRenderer)
        assert isinstance(field_renderer.qt_object, QWidget)
        return field_renderer.qt_object

    @staticmethod
    def _get_log_object(field_row_renderer: RendererContainer[View]) -> QWidget:
        log_renderer = field_row_renderer.get_renderer("log")
        assert isinstance(log_renderer, QtWidgetRenderer)
        assert isinstance(log_renderer.qt_object, QLabel)
        return log_renderer.qt_object

    @staticmethod
    def _get_label_object(field_row_renderer: RendererContainer[View]) -> QFormLabel:
        label_renderer = field_row_renderer.get_renderer("label")
        assert isinstance(label_renderer, QtFormLabelRenderer)
        assert label_renderer.qt_object is not None
        return label_renderer.qt_object


class QtGroupFormRenderer(QtFormRenderer):
    def __init__(self, view: GroupFormView) -> None:
        super().__init__(view)
        self._refresh_dispatcher.update(
            {
                "title": self._refresh_title,
            }
        )

    @staticmethod
    def _refresh_title(_view: FormView, rendered_object: QWidget, value: str) -> None:
        assert isinstance(rendered_object, QGroupBox)
        rendered_object.setTitle(plain_title(value))


#: the widgets of the form rows shown outside a form, by their rows' renderers: built once,
#: as a widget has one parent, and gone with the row
_ROW_WIDGETS: weakref.WeakKeyDictionary[RendererContainer[Any], QWidget] = (
    weakref.WeakKeyDictionary()
)


def _widget_of(view: View) -> QWidget | None:
    """Get the widget showing `view` in a layout; a form row's anywhere, as a form shows it.

    None when this backend doesn't render `view`.
    """
    renderer = view.renderer
    if isinstance(view, FormRowView) and isinstance(renderer, RendererContainer):
        widget = _ROW_WIDGETS.get(renderer)
        if widget is None:
            widget = QWidget()
            layout = QLeastFormLayout(widget)
            # the layout holding the row already insets it
            layout.setContentsMargins(0, 0, 0, 0)
            QtFormRenderer.add_row(layout, view, renderer)
            _ROW_WIDGETS[renderer] = widget
        return widget
    if isinstance(renderer, QtWidgetRenderer) and isinstance(renderer.qt_object, QWidget):
        return renderer.qt_object
    return None
