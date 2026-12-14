"""A main view whose slider moves a drawing."""

from __future__ import annotations

from typing_extensions import override

from composeui.core.view import (
    ArrowShape,
    DrawingView,
    FillPattern,
    LabelRowFloatSliderView,
    MainView,
    PolygonShape,
    TextAnchor,
    TextShape,
    child,
    define_view,
)

#: the color of the hatch of the ground under the load
GROUND = "#dc2626"


@define_view
class DrawingMainView(MainView):
    app_title = "Drawing"
    extension = ".drawing"

    position: LabelRowFloatSliderView = child(
        LabelRowFloatSliderView, label="Position", value=1.0, minimum=0.0, maximum=4.0, step=0.5
    )
    drawing: DrawingView = child(
        DrawingView, bounds=(0.0, 0.0, 4.0, 2.0), description="A moving load", height=300
    )

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.position.value_changed.connect(self._move)
        self._move(self.position.value)

    def _move(self, position: float) -> None:
        self.drawing.shapes = [
            PolygonShape(
                [(0, 0), (4, 0), (4, 0.3), (0, 0.3)],
                fill=True,
                fill_color=GROUND,
                fill_pattern=FillPattern.HATCHED,
            ),
            ArrowShape((position, 1.5), (position, 0.5)),
            TextShape((position, 1.7), "Load", anchor=TextAnchor.MIDDLE),
        ]
