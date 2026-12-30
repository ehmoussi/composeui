"""Tests of the Qt forms and their rows."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, cast

from qtpy.QtCore import Qt
from qtpy.QtWidgets import (
    QFormLayout,
    QSlider,
    QWidget,
)

from composeui.core.registry import RendererType
from composeui.core.renderer import RendererContainer
from composeui.core.view import (
    FormLabel,
)
from composeui.qtcore.qtrenderer import QtWidgetRenderer
from composeui.qtcore.widgets.qformlabel import QFormLabel
from tests.folderform import StudyMainView
from tests.knob import KnobFormMainView
from tests.pipeform import PipeMainView
from tests.unlabelled import NoteMainView

if TYPE_CHECKING:
    from pytestqt.qtbot import QtBot


from tests.qtcore.support import _field_widget, _widget


def _qt_part(row: Any, part: str) -> QWidget:
    """Get the widget of one of a form row's parts: "label", "field" or "log"."""
    assert isinstance(row.renderer, RendererContainer)
    renderer = row.renderer.get_renderer(part)
    assert isinstance(renderer, QtWidgetRenderer)
    assert isinstance(renderer.qt_object, QWidget)
    return renderer.qt_object


def test_a_row_s_help_shows_on_hover_and_its_button_takes_the_keyboard(qtbot: QtBot) -> None:
    view = PipeMainView()
    view.render(RendererType.QT)
    qtbot.addWidget(_widget(view))
    edge_type = view.pages.inputs.pipe_form.edge_type
    label = _qt_part(edge_type, "label")
    assert isinstance(label, QFormLabel)
    button = label.help_button

    assert label.toolTip() == "How the edge joining the two pipes is finished"
    assert button.accessibleName() == "Help"
    assert button.focusPolicy() & Qt.FocusPolicy.TabFocus  # Tab reaches it

    edge_type.label = "Edge Type"
    assert label.toolTip() == ""


def test_the_other_views_of_a_form_span_it(qtbot: QtBot) -> None:
    view = StudyMainView()
    view.render(RendererType.QT)
    qtbot.addWidget(_widget(view))
    form = view.open_dialog.form
    layout = _widget(form).layout()
    assert isinstance(layout, QFormLayout)

    rows = [layout.getWidgetPosition(_widget(child)) for child in (form.buttons, form.entries)]

    assert rows == [(1, QFormLayout.ItemRole.SpanningRole), (2, QFormLayout.ItemRole.SpanningRole)]


def test_a_row_without_a_label_spans_its_form(qtbot: QtBot) -> None:
    view = NoteMainView()
    view.render(RendererType.QT)
    form = _widget(view.form)
    qtbot.addWidget(_widget(view))
    layout = form.layout()
    assert isinstance(layout, QFormLayout)

    row = layout.itemAt(0, QFormLayout.ItemRole.SpanningRole)

    assert layout.itemAt(0, QFormLayout.ItemRole.LabelRole) is None
    assert row is not None
    row_widget = row.widget()
    assert row_widget is not None
    assert row_widget.isAncestorOf(_field_widget(view.form.note))


def test_a_row_given_a_label_moves_its_field_beside_it_and_spans_again_without(
    qtbot: QtBot,
) -> None:
    view = NoteMainView()
    view.render(RendererType.QT)
    qtbot.addWidget(_widget(view))
    layout = _widget(view.form).layout()
    assert isinstance(layout, QFormLayout)
    note = view.form.note
    field_row = _field_widget(note).parentWidget()
    assert isinstance(note.renderer, RendererContainer)
    label = note.renderer.get_renderer("label")
    assert isinstance(label, QtWidgetRenderer)

    def row_of(widget: QWidget | None) -> tuple[int, QFormLayout.ItemRole]:
        assert widget is not None
        return cast("tuple[int, QFormLayout.ItemRole]", layout.getWidgetPosition(widget))

    note.label = "Note"

    # in its place, above the author's row
    assert row_of(label.qt_object) == (0, QFormLayout.ItemRole.LabelRole)
    assert row_of(field_row) == (0, QFormLayout.ItemRole.FieldRole)
    assert row_of(_field_widget(view.form.author).parentWidget())[0] == 1

    note.label = FormLabel("Note", help="What the room is for")

    # Tab goes from the "?" button to its field, not past it
    form_label = label.qt_object
    assert isinstance(form_label, QFormLabel)
    after_help = form_label.help_button.nextInFocusChain()
    note_field, author_field = _field_widget(note), _field_widget(view.form.author)
    while after_help not in (note_field, author_field):
        assert after_help is not None
        after_help = after_help.nextInFocusChain()
    assert after_help is note_field

    note.label = None

    assert row_of(field_row) == (0, QFormLayout.ItemRole.SpanningRole)
    assert row_of(label.qt_object)[0] == -1
    assert label.qt_object is not None
    assert label.qt_object.isHidden()


def test_a_row_drawn_by_a_script_on_the_web_shows_composeui_s_field(qtbot: QtBot) -> None:
    view = KnobFormMainView()
    view.render(RendererType.QT)
    qtbot.addWidget(_widget(view))
    angle = view.form.angle
    label = _qt_part(angle, "label")
    assert isinstance(label, QFormLabel)
    slider = _qt_part(angle, "field")
    assert isinstance(slider, QSlider)
    assert slider.value() == 45

    slider.setValue(91)
    assert (angle.value, view.status.text) == (91, "Angle of 91")
    assert angle.log_message == "At most 90 deg"

    # the fields that only the script shows: nothing to show here, and no error
    angle.unit = "rad"
    view.gain.unit = "%"
    angle.value = 10
    assert slider.value() == 10
