"""An app with a widget of its own on the web: a knob that a script draws (`WebWidget`)."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

import attrs
from typing_extensions import override

import composeui as cui
from composeui.core.signal import SignalNoArgs

_KNOB = cui.WebWidget(
    folder=Path(__file__).parent / "knob_files", script="knob.js", stylesheets=("knob.css",)
)


@cui.define_view(renderer_key="tests_knob.knob", web=_KNOB)
class KnobView(cui.View):
    """A knob that the user turns to pick a whole number."""

    title: str = "Knob"
    value: int = attrs.field(default=0, metadata={cui.JS_TWO_WAY: True})
    maximum: int = 100
    unit: str = "bar"
    _note: str = "kept on the server"
    value_changed: cui.Signal[int] = attrs.field(factory=cui.Signal)
    marked: cui.Signal[int] = attrs.field(factory=cui.Signal, metadata={cui.JS_EVENT: True})
    cleared: SignalNoArgs = attrs.field(factory=SignalNoArgs, metadata={cui.JS_EVENT: True})


@cui.define_view
class KnobMainView(cui.MainView):
    knob: KnobView = cui.child(KnobView, value=3)
    status: cui.LabelView = cui.child(cui.LabelView, text="Not turned")
    double: cui.ButtonView = cui.child(cui.ButtonView, text="Double")
    marks: cui.LabelView = cui.child(cui.LabelView, text="Marks:")

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.knob.value_changed.connect(self._show)
        self.double.clicked.connect(self._double)
        self.knob.marked.connect(self._mark)
        self.knob.cleared.connect(self._clear)

    def _show(self, value: int) -> None:
        self.status.text = f"Turned to {value}"

    def _mark(self, value: int) -> None:
        self.marks.text += f" {value} at {self.knob.value};"

    def _clear(self) -> None:
        self.marks.text = "Marks:"

    def _double(self) -> None:
        self.knob.value *= 2


@cui.define_view(renderer_key="tests_knob.row", web=_KNOB)
class KnobRowView(cui.FormSliderView):
    """A form row with a knob on the web, and ComposeUI's slider on the other backends."""

    title: str = "Turn"
    value: int = attrs.field(default=45, metadata={cui.JS_TWO_WAY: True})
    unit: str = "deg"


@cui.define_view(renderer_key="tests_knob.web_row", web=_KNOB)
class WebKnobRowView(cui.FormRowView):
    """A form row with a knob on the web only."""

    title: str = "Tilt"
    value: int = attrs.field(default=5, metadata={cui.JS_TWO_WAY: True})
    maximum: int = 10
    unit: str = "deg"
    value_changed: cui.Signal[int] = attrs.field(factory=cui.Signal)


@cui.define_view(renderer_key="tests_knob.slider", web=_KNOB)
class KnobSliderView(cui.SliderView):
    """A knob outside a form, and ComposeUI's slider on the other backends."""

    title: str = "Gain"
    value: int = attrs.field(default=7, metadata={cui.JS_TWO_WAY: True})
    unit: str = "dB"


@cui.define_view
class KnobForm(cui.FormView):
    name: cui.FormInputView = cui.child(cui.FormInputView, label="Name")
    angle: KnobRowView = cui.child(KnobRowView, label="Angle")
    tilt: WebKnobRowView = cui.child(WebKnobRowView, label="Tilt")


@cui.define_view
class KnobFormMainView(cui.MainView):
    form: KnobForm = cui.child(KnobForm)
    gain: KnobSliderView = cui.child(KnobSliderView)
    status: cui.LabelView = cui.child(cui.LabelView, text="Not turned")

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        angle = self.form.angle
        angle.set_validator(self._check_angle, angle.value_changed)
        angle.value_changed.connect(self._show)

    def _check_angle(self) -> Optional[str]:
        return "At most 90 deg" if self.form.angle.value > 90 else None

    def _show(self, value: int) -> None:
        self.status.text = f"Angle of {value}"
        if value == 0:
            self.form.angle.label = cui.FormLabel("Flat", help="Along the ground")
