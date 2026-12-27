"""Pipe in 3D: the stresses of a thick pipe, step by step."""

from __future__ import annotations

from pathlib import Path

import attrs

import composeui as cui
from meshes import (
    PIPE,
    Choice,
    Shape,
    field_name,
    get_limits,
    get_whole_pipe,
    moves_name,
    open_pipe,
    prepare,
)
from part import FIELDS, LAST_STEP, SIZES

NO_VALUE = "Value:"
STYLE = Path(__file__).parent / "style"
#: from above the end z = 400, which shows the bore and the length
START = cui.MeshCamera(position=(588, 346, 788), focal_point=(0, -15, 195), view_up=(0, 1, 0))
#: along the axis, with room under the pipe for its largest deformation
FRONT = cui.MeshCamera(position=(0, 0, 1120), focal_point=(0, 0, 200), view_up=(0, 1, 0))
#: from blue to red, without the dark ends of `ColorScale.rainbow`, which the shading blackens
COLORS = cui.ColorScale(["#2c6fdb", "#22b8cf", "#51cf66", "#ffd43b", "#e03131"])


@cui.define_view
class NumberRow(cui.FormFloatInputView):
    """A number from `minimum` to `maximum`, which are given."""

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.set_validator(self.check, self.text_edited)

    @property
    def number(self) -> float:
        """Get the value, or the nearest one that the field allows; 0 for an empty field."""
        return min(max(self.value or 0, self.minimum), self.maximum)

    def check(self) -> str | None:
        is_right = self.value is not None and self.value == self.number
        return None if is_right else f"From {self.minimum:g} to {self.maximum:g}"


@cui.define_view
class Controls(cui.SidebarView):
    """The values to show, and the scales to show them at."""

    size: cui.FormComboBoxView[str] = cui.child(
        cui.FormComboBoxView[str],
        label="Size",
        values={size: size for size in SIZES},
        value="Small",
    )
    field: cui.FormComboBoxView[str] = cui.child(
        cui.FormComboBoxView[str],
        label="Field",
        values={field: field for field in FIELDS},
        value=FIELDS[0],
    )
    step: cui.FormIntInputView = cui.child(
        cui.FormIntInputView, label="Step", minimum=0, maximum=LAST_STEP, value=LAST_STEP
    )
    step_slider: cui.FormSliderView = cui.child(
        cui.FormSliderView, label="Slide the step", maximum=LAST_STEP, value=LAST_STEP
    )
    low: cui.FormFloatInputView = cui.child(cui.FormFloatInputView, label="Low", decimals=2)
    high: cui.FormFloatInputView = cui.child(cui.FormFloatInputView, label="High", decimals=2)
    deformation: NumberRow = cui.child(
        NumberRow, label="Deformation", minimum=0, maximum=200, value=0, decimals=2
    )

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.high.set_validator(self.check_range, self.low.text_edited, self.high.text_edited)

    @property
    def range(self) -> tuple[float, float]:
        """Get the limits of the colors: the field's own while the user's are wrong."""
        if self.check_range() is None:
            return self.low.value, self.high.value
        return get_limits(self.size.value, self.field.value)

    def check_range(self) -> str | None:
        low, high = self.low.value, self.high.value
        is_right = low is not None and high is not None and low < high
        return None if is_right else "Give two limits, the lowest first"


@cui.define_view
class Display(cui.VerticalView):
    """What of the pipe to show, and from where."""

    front: cui.ButtonView = cui.child(
        cui.ButtonView, text="Front view", variant=cui.ButtonVariant.SECONDARY
    )
    edges: cui.CheckBoxView = cui.child(cui.CheckBoxView, text="Edges")
    undeformed: cui.CheckBoxView = cui.child(cui.CheckBoxView, text="Undeformed shape")
    inner: cui.CheckBoxView = cui.child(cui.CheckBoxView, text="Inner layer", is_checked=True)
    outer: cui.CheckBoxView = cui.child(cui.CheckBoxView, text="Outer layer", is_checked=True)
    cut: cui.CheckBoxView = cui.child(cui.CheckBoxView, text="Cut")
    position: NumberRow = cui.child(
        NumberRow, label="Cut position (mm)", minimum=-80, maximum=80, value=0, decimals=2
    )


@cui.define_view
class Workspace(cui.HorizontalView):
    pipe: cui.MeshView = attrs.field(
        default=cui.child(
            cui.MeshView,
            title="Pipe",
            description="The pipe in 3D, colored by the field",
            color_scale=COLORS,
            other_cells=cui.OtherCells.HIDDEN,
            camera=START,
            save_image_text="Save image",
        ),
        metadata={cui.FILL: True, cui.STRETCH: 5},
    )
    display: Display = attrs.field(default=cui.child(Display), metadata={cui.STRETCH: 1})


@cui.define_view
class State(cui.StatusZones):
    #: the stylesheet shows it in place of `shown` while the browser fetches a mesh
    loading: cui.LabelView = cui.child(cui.LabelView)
    shown: cui.LabelView = cui.child(cui.LabelView)
    value: cui.LabelView = cui.child(cui.LabelView, text=NO_VALUE)


@cui.define_view
class PipeMainView(cui.MainView):
    app_title = "Pipe in 3D"
    has_file_menu = False
    width = cui.PageWidth.FULL

    controls: Controls = cui.child(Controls)
    workspace: Workspace = attrs.field(default=cui.child(Workspace), metadata={cui.FILL: True})
    state: State = cui.child(State)

    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        controls = self.controls
        self.opener = self.build_task(open_pipe, debounce=0.0)
        self.reset_limits()
        controls.field.value_changed.connect(self.reset_limits)
        controls.step.text_edited.connect(self.follow_number)
        controls.step_slider.value_changed.connect(self.follow_slider)
        self.workspace.display.front.clicked.connect(self.look_from_front)
        self.workspace.pipe.clicked.connect(self.show_value)

    def reset_limits(self) -> None:
        controls = self.controls
        limits = get_limits(controls.size.value, controls.field.value)
        controls.low.value, controls.high.value = limits
        controls.high.run_validator()  # removes its message, if any

    def follow_number(self) -> None:
        step = self.controls.step.value
        if step is not None and 0 <= step <= LAST_STEP:
            self.controls.step_slider.value = step

    def follow_slider(self, step: int) -> None:
        self.controls.step.value = step

    def look_from_front(self) -> None:
        self.workspace.pipe.camera = FRONT

    def show_value(self, pick: cui.MeshPick) -> None:
        """Show the value at the node nearest to the click."""
        pipe = self.workspace.pipe
        if pipe.mesh is not None and pipe.shown_field in pipe.mesh.fields:
            value = pipe.mesh.fields[pipe.shown_field].values[pick.point]
            self.state.value.text = f"{NO_VALUE} {value:.1f}"

    def choice(self) -> Choice:
        controls, display = self.controls, self.workspace.display
        return Choice(
            controls.size.value,
            controls.field.value,
            controls.step_slider.value,
            (display.inner.is_checked, display.outer.is_checked),
            display.position.number if display.cut.is_checked else None,
        )

    @cui.reactive
    def open_choice(self) -> None:
        choice = self.choice()
        if choice.is_whole:
            self.opener.cancel()
        else:
            self.opener.start_latest(choice)

    @cui.reactive
    def show_choice(self) -> None:
        choice, controls, pipe = self.choice(), self.controls, self.workspace.pipe
        scale = controls.deformation.number
        if choice.is_whole:
            mesh = get_whole_pipe(choice.size, choice.field, choice.step, moves=bool(scale))
            shape = Shape(choice, mesh)
        else:
            shape = self.opener.result
        self.state.loading.text = f"Loading {choice.size}"
        if shape is None or shape.choice != choice:  # the task still makes it
            self.state.shown.text = f"Loading {choice.size}"
            return
        pipe.mesh = shape.mesh
        pipe.shown_field = field_name(choice.size, choice.field, choice.step)
        pipe.field_range = low, high = controls.range
        # without a deformation, a new step sends the values only
        pipe.deformation = moves_name(choice.step) if scale else None
        pipe.deformation_scale = scale
        self.state.shown.text = (
            f"Shown: {choice.size}, {choice.field}, step {choice.step}, {low:.2f} to {high:.2f}"
        )

    @cui.reactive
    def forget_value(self) -> None:
        """Remove the value of the last click at each new mesh: another step, or another shape."""
        if self.workspace.pipe.mesh is not None:
            self.state.value.text = NO_VALUE

    @cui.reactive
    def show_lines(self) -> None:
        pipe, display = self.workspace.pipe, self.workspace.display
        pipe.edges = display.edges.is_checked
        pipe.shown_groups = [] if display.undeformed.is_checked else [PIPE]


if __name__ == "__main__":
    prepare()
    cui.run(PipeMainView, web_style=cui.WebStyle(folder=STYLE, stylesheets=("pipe.css",)))
