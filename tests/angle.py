"""An app's view that names its own renderer classes, one per backend, without a package."""

from __future__ import annotations

import attrs

import composeui as cui


@cui.define_view(
    renderer_key="tests_angle.angle",
    web="tests.angle_web:WebAngle",
    qt="tests.angle_qt:QtAngle",
    textual="tests.angle_textual:TextualAngle",
)
class AngleView(cui.View):
    """An angle in degrees that the user turns."""

    value: int = 0
    value_changed: cui.Signal[int] = attrs.field(factory=cui.Signal)


@cui.define_view(renderer_key="tests_angle.row", qt="tests.angle_qt:QtAngle")
class AngleRow(cui.FormSliderView):
    """A form row with a widget of the app on Qt, and ComposeUI's slider elsewhere."""

    unit: str = "degrees"


@cui.define_view
class AngleForm(cui.FormView):
    angle: AngleRow = cui.child(AngleRow, label="Angle", maximum=360)


@cui.define_view
class AngleMainView(cui.MainView):
    angle: AngleView = cui.child(AngleView, value=45)
    form: AngleForm = cui.child(AngleForm)
