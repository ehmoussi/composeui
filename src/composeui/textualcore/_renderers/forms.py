"""Textual forms and the widget lookup that assembles form rows."""

from __future__ import annotations

import weakref
from typing import Any

from textual.containers import Vertical
from textual.content import Content
from textual.widget import Widget
from textual.widgets import Label
from typing_extensions import override

from composeui.core.renderer import RendererContainer
from composeui.core.view import FormLabel, FormRowView, FormView, GroupFormView, View
from composeui.textualcore.textualrenderer import TextualWidgetRenderer


class TextualFormLabelRenderer(TextualWidgetRenderer[FormRowView, Label]):
    """A form row's label, then the row's help as a dimmed hint under it.

    A hint rather than a tooltip, which only the mouse shows. Hidden while the row has no
    label (`label` None).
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
            self._rendered_object = Label()

    def _refresh_label(
        self, view: FormRowView, rendered_object: Label, value: str | FormLabel | None
    ) -> None:
        label = FormLabel.of(value)
        if label is not None:
            rendered_object.update(self._content(label))
        self._refresh_visible(view, rendered_object, view.is_visible and label is not None)

    def _refresh_label_visible(
        self, view: FormRowView, rendered_object: Label, value: bool
    ) -> None:
        # shown with the row, while it has a label
        self._refresh_visible(view, rendered_object, value and view.label is not None)

    @staticmethod
    def _content(label: FormLabel) -> Content:
        if label.help == "":
            return Content(label.text)
        return Content.assemble(label.text, "\n", (label.help, "dim"))


#: the widgets of the form rows shown outside a form, by their rows' renderers: built once,
#: as a widget has one parent, and gone with the row
_ROW_WIDGETS: weakref.WeakKeyDictionary[RendererContainer[Any], Widget] = (
    weakref.WeakKeyDictionary()
)


def _widget_of(view: View) -> Widget | None:
    """Get the widget showing `view` in a layout; a form row's anywhere, as a form shows it.

    None when this backend doesn't render `view`.
    """
    renderer = view.renderer
    if isinstance(view, FormRowView) and isinstance(renderer, RendererContainer):
        widget = _ROW_WIDGETS.get(renderer)
        if widget is None:
            widget = TextualFormRenderer.row_widget(renderer)
            _ROW_WIDGETS[renderer] = widget
        return widget
    if isinstance(renderer, TextualWidgetRenderer):
        return renderer.widget
    return None


class TextualFormRenderer(TextualWidgetRenderer[FormView, Vertical]):
    @override
    def render(self) -> None:
        if self._rendered_object is None:
            # its rows and its other views, e.g. a table; a view this backend doesn't
            # register is left out
            rows = [
                widget
                for view in self._view.content_views
                if (widget := _widget_of(view)) is not None
            ]
            log = self._view.log_view.renderer
            assert isinstance(log, TextualWidgetRenderer)
            assert log.widget is not None
            rows.append(log.widget)
            self._rendered_object = Vertical(*rows)
            self._rendered_object.styles.height = "auto"

    @classmethod
    def row_widget(cls, row_renderer: RendererContainer[View]) -> Widget:
        """Get a new widget showing `row`: its label, above its field and its message."""
        widget = Vertical(
            cls._get_label_widget(row_renderer),
            cls._get_field_widget(row_renderer),
            cls._get_log_widget(row_renderer),
        )
        # `Vertical`'s default `height: 1fr` stretches to fill its parent
        # instead of sizing to its content, which quietly defeats
        # `VerticalScroll` (nothing ever appears to overflow the viewport).
        widget.styles.height = "auto"
        return widget

    @staticmethod
    def _get_field_widget(field_row_renderer: RendererContainer[View]) -> Widget:
        field_renderer = field_row_renderer.get_renderer("field")
        assert isinstance(field_renderer, TextualWidgetRenderer)
        assert isinstance(field_renderer.widget, Widget)
        return field_renderer.widget

    @staticmethod
    def _get_log_widget(field_row_renderer: RendererContainer[View]) -> Widget:
        log_renderer = field_row_renderer.get_renderer("log")
        assert isinstance(log_renderer, TextualWidgetRenderer)
        assert isinstance(log_renderer.widget, Label)
        return log_renderer.widget

    @staticmethod
    def _get_label_widget(field_row_renderer: RendererContainer[View]) -> Widget:
        label_renderer = field_row_renderer.get_renderer("label")
        assert isinstance(label_renderer, TextualFormLabelRenderer)
        assert label_renderer.widget is not None
        return label_renderer.widget


class TextualGroupFormRenderer(TextualFormRenderer):
    def __init__(self, view: GroupFormView) -> None:
        super().__init__(view)
        self._refresh_dispatcher.update(
            {
                "title": self._refresh_title,
            }
        )

    @override
    def render(self) -> None:
        is_first_render = self._rendered_object is None
        super().render()
        if is_first_render:
            assert self._rendered_object is not None
            # `border_title` has no effect without an actual border to attach it to -
            # without this, every group (e.g. pipeform.py's "Main Pipe"/"Incident Pipe")
            # renders as a plain, undecorated box indistinguishable from the rest of
            # the form, and adjacent groups run into each other with no separation.
            self._rendered_object.styles.border = ("round", "gray")
            self._rendered_object.styles.padding = (0, 1)

    @staticmethod
    def _refresh_title(_view: FormView, rendered_object: Vertical, value: str) -> None:
        rendered_object.border_title = Content(value)
