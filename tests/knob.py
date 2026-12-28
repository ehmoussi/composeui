"""An app with a widget of its own on the web: a knob that a script draws (`WebWidget`)."""

from __future__ import annotations

from pathlib import Path

import attrs
from typing_extensions import override

import composeui as cui


@cui.define_view(
    renderer_key="tests_knob.knob",
    web=cui.WebWidget(
        folder=Path(__file__).parent / "knob_files", script="knob.js", stylesheets=("knob.css",)
    ),
)
class KnobView(cui.View):
    """A knob that the user turns to pick a whole number."""

    title: str = "Knob"
    value: int = attrs.field(default=0, metadata={cui.JS_TWO_WAY: True})
    maximum: int = 100
    unit: str = "bar"
    _note: str = "kept on the server"
    value_changed: cui.Signal[int] = attrs.field(factory=cui.Signal)


@cui.define_view
class KnobMainView(cui.MainView):
    knob: KnobView = cui.child(KnobView, value=3)
    status: cui.LabelView = cui.child(cui.LabelView, text="Not turned")
    double: cui.ButtonView = cui.child(cui.ButtonView, text="Double")

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.knob.value_changed.connect(self._show)
        self.double.clicked.connect(self._double)

    def _show(self, value: int) -> None:
        self.status.text = f"Turned to {value}"

    def _double(self) -> None:
        self.knob.value *= 2
