"""A pipe form in French or English, its pages, menu and checks, runnable on every backend.

Shared by the backend tests of forms, fields, pages, menus and dialogs, and by the tests of
translation and reload: `python -m tests.pipeform --backend qt`.
"""

from __future__ import annotations

import enum
from pathlib import Path

from attrs import Factory
from typing_extensions import override

from composeui.core.application import run
from composeui.core.view import (
    ActionView,
    DialogKind,
    DialogView,
    FormCheckBoxView,
    FormComboBoxView,
    FormFloatInputView,
    FormInputView,
    FormLabel,
    FormRadioGroupView,
    FormTextAreaView,
    FormView,
    GroupFormView,
    LanguageMenu,
    MainView,
    MarkdownView,
    Menu,
    PageView,
    Router,
    T,
    TableView,
    child,
    define_view,
)


@define_view
class DimensionInputView(FormFloatInputView):
    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.value = 20.0
        self.minimum = 0
        self.decimals = 3


@define_view
class PipeDimensionView(GroupFormView):
    radius: DimensionInputView = Factory(DimensionInputView)
    width: DimensionInputView = Factory(DimensionInputView)
    half_length: DimensionInputView = Factory(DimensionInputView)

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.radius.label = self.tr("Radius")
        self.width.label = self.tr("Width")
        self.half_length.label = self.tr("Half Length")
        self.half_length.value = 200.0

    @property
    def dimensions(self) -> tuple[DimensionInputView, ...]:
        return (self.radius, self.width, self.half_length)


class EdgeType(enum.Enum):
    Normal = "Normal"
    Chamfer = "Chamfer"
    Fillet = "Fillet"


@define_view
class EdgeTypeView(FormRadioGroupView[EdgeType]):
    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.label = FormLabel(
            self.tr("Edge Type"), help=self.tr("How the edge joining the two pipes is finished")
        )
        self.values = {self.tr(edge_type.value): edge_type for edge_type in EdgeType}
        self.value = EdgeType.Normal


class Material(enum.Enum):
    Steel = "Steel"
    Copper = "Copper"
    Aluminum = "Aluminum"
    Pvc = "PVC"


@define_view
class MaterialView(FormComboBoxView[Material]):
    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.label = self.tr("Material")
        self.values = {self.tr(material.value): material for material in Material}
        self.value = Material.Steel


@define_view
class InsulatedView(FormCheckBoxView):
    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.label = self.tr("Insulation")
        self.text = self.tr("Insulated pipe")


@define_view
class ChamferDimensionView(GroupFormView):
    height: DimensionInputView = Factory(DimensionInputView)
    width: DimensionInputView = Factory(DimensionInputView)

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.title = self.tr("Chamfer")
        self.height.label = self.tr("Height")
        self.width.label = self.tr("Width")


@define_view
class FilletDimensionView(GroupFormView):
    radius: DimensionInputView = Factory(DimensionInputView)

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.title = self.tr("Fillet")
        self.radius.label = self.tr("Radius")


@define_view
class PipeNameRowView(FormInputView):
    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.label = self.tr("Name")
        self.set_validator(self._check_name, self.text_edited)
        self.run_validator()

    def _check_name(self) -> str | None:
        return self.tr("A name is mandatory") if self.text == "" else None


@define_view
class CommentRowView(FormTextAreaView):
    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.label = self.tr("Comment")
        self.placeholder = self.tr("Notes on the junction, on several lines")


@define_view
class PipeFormView(FormView):
    name: PipeNameRowView = Factory(PipeNameRowView)
    material: MaterialView = Factory(MaterialView)
    insulated: InsulatedView = Factory(InsulatedView)
    insulation_thickness: DimensionInputView = Factory(DimensionInputView)

    main_pipe: PipeDimensionView = Factory(PipeDimensionView)
    incident_pipe: PipeDimensionView = Factory(PipeDimensionView)

    edge_type: EdgeTypeView = Factory(EdgeTypeView)

    chamfer: ChamferDimensionView = Factory(ChamferDimensionView)
    fillet: FilletDimensionView = Factory(FilletDimensionView)

    comment: CommentRowView = Factory(CommentRowView)

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.insulation_thickness.label = self.tr("Insulation Thickness")
        self.main_pipe.title = self.tr("Main Pipe")
        self.incident_pipe.title = self.tr("Incident Pipe")
        # Insulation: its thickness only matters for an insulated pipe
        self.insulation_thickness.value = 10.0
        self.insulated.toggled.connect(self._enable_insulation_thickness)
        self._enable_insulation_thickness(self.insulated.is_checked)
        # Main Pipe
        self.main_pipe.radius.value = 50.0
        # two independent cross-field checks, combined into one shared `log_view`
        # each names the rows it is about: their fields show as invalid while it fails
        self.add_validator(
            self._check_main_pipe_fits_incident,
            self.main_pipe.radius.editing_finished,
            self.main_pipe.width.editing_finished,
            self.incident_pipe.half_length.editing_finished,
            rows=(self.main_pipe.radius, self.main_pipe.width, self.incident_pipe.half_length),
        )
        self.add_validator(
            self._check_incident_radius_not_greater_than_main,
            self.incident_pipe.radius.editing_finished,
            self.main_pipe.radius.editing_finished,
            rows=(self.incident_pipe.radius, self.main_pipe.radius),
        )
        # Edge Type
        self.edge_type.value_changed.connect(self._display_edge_options)
        self._display_edge_options(self.edge_type.value)
        # Fillet
        self.fillet.radius.value = 20.0

    def _check_main_pipe_fits_incident(self) -> str | None:
        main_radius = self.main_pipe.radius.value
        main_width = self.main_pipe.width.value
        incident_half_length = self.incident_pipe.half_length.value
        if (
            main_radius is None
            or main_width is None
            or incident_half_length is None
            or (main_radius + main_width) > incident_half_length
        ):
            message = self.tr(
                "The sum of the radius and width of the main pipe can't be greater than "
                "the half length of the incident pipe: ({radius} + {width} > {half_length})"
            )
            return message.format(
                radius=main_radius, width=main_width, half_length=incident_half_length
            )
        return None

    def _check_incident_radius_not_greater_than_main(self) -> str | None:
        incident_radius = self.incident_pipe.radius.value
        main_radius = self.main_pipe.radius.value
        if incident_radius is None or main_radius is None or incident_radius > main_radius:
            message = self.tr(
                "The incident radius can't be greater than the main radius: "
                "({incident_radius} > {main_radius})"
            )
            return message.format(incident_radius=incident_radius, main_radius=main_radius)
        return None

    def _enable_insulation_thickness(self, is_insulated: bool) -> None:
        self.insulation_thickness.is_enabled = is_insulated

    def _display_edge_options(self, edge_type: EdgeType | None) -> None:
        if edge_type == EdgeType.Chamfer:
            self.chamfer.is_visible = True
            self.fillet.is_visible = False
        elif edge_type == EdgeType.Fillet:
            self.chamfer.is_visible = False
            self.fillet.is_visible = True
        else:
            self.chamfer.is_visible = False
            self.fillet.is_visible = False


@define_view
class InputsPageView(PageView):
    route = "inputs"
    page_title = T("Inputs")

    pipe_form: PipeFormView = Factory(PipeFormView)


@define_view
class ResultsPageView(PageView):
    route = "results"
    page_title = T("Results")
    #: both pipes' dimensions side by side, read-only
    summary: TableView = child(
        TableView, headers=[T("Pipe"), T("Radius"), T("Width"), T("Half Length")]
    )


@define_view
class HelpPageView(PageView):
    route = "help"
    page_title = T("Help")
    help: MarkdownView = child(
        MarkdownView,
        text=T(
            "# Pipe Form\n\n"
            "Two pipes meet at a junction: describe them on **Inputs**, then compare them "
            "on **Results**.\n\n"
            "- **Inputs**: each pipe's name, dimensions, edge and material.\n"
            "- **Results**: both pipes' dimensions side by side.\n\n"
            "*Pipe > Reset Dimensions* (`Ctrl+R`) puts both pipes back to their starting "
            "dimensions."
        ),
    )


@define_view
class PipePagesView(Router):
    inputs: InputsPageView = Factory(InputsPageView)
    results: ResultsPageView = Factory(ResultsPageView)
    help: HelpPageView = Factory(HelpPageView)


@define_view
class PipeMenu(Menu):
    reset_dimensions: ActionView = Factory(ActionView)

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.title = self.tr("Pipe")
        self.reset_dimensions.text = self.tr("Reset Dimensions")
        self.reset_dimensions.shortcut = "Ctrl+r"


@define_view
class ResetDimensionsDialog(DialogView):
    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.kind = DialogKind.CONFIRM
        self.title = self.tr("Reset the dimensions")
        self.text = self.tr("Both pipes go back to their starting dimensions.")
        self.accept_text = self.tr("Reset")


@define_view
class PipeMainView(MainView):
    app_title = T("Pipe Form")
    extension = ".pipe"
    translations_dir = Path(__file__).parent / "locales" / "pipeform"

    pipe_menu: PipeMenu = Factory(PipeMenu)
    # its languages from the catalogs: `translations_dir`'s, and the source's
    language_menu: LanguageMenu = Factory(LanguageMenu)
    pages: PipePagesView = Factory(PipePagesView)
    confirm_reset: ResetDimensionsDialog = Factory(ResetDimensionsDialog)

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        pipe_form = self.pages.inputs.pipe_form
        pipe_form.edge_type.value_changed.connect(self._display_message_status_bar)
        for pipe in (pipe_form.main_pipe, pipe_form.incident_pipe):
            for dimension in pipe.dimensions:
                dimension.editing_finished.connect(self._update_summary)
        # the dimensions are only reset once the user confirms
        self.pipe_menu.reset_dimensions.triggered.connect(self.confirm_reset.open)
        self.confirm_reset.accepted.connect(self._reset_dimensions)
        self._update_summary()

    def _reset_dimensions(self) -> None:
        pipe_form = self.pages.inputs.pipe_form
        initial = PipeFormView()
        for pipe, initial_pipe in (
            (pipe_form.main_pipe, initial.main_pipe),
            (pipe_form.incident_pipe, initial.incident_pipe),
        ):
            for dimension, initial_dimension in zip(pipe.dimensions, initial_pipe.dimensions):
                dimension.value = initial_dimension.value
        # set in code, the values finish no editing: check and summarize them here
        pipe_form.validate()
        self._update_summary()
        self.status_bar.show_message(self.tr("Dimensions reset"))

    def _update_summary(self) -> None:
        def text(value: float | None) -> str:
            return "" if value is None else f"{value:g}"

        pipe_form = self.pages.inputs.pipe_form
        self.pages.results.summary.rows = [
            [
                pipe.title,
                text(pipe.radius.value),
                text(pipe.width.value),
                text(pipe.half_length.value),
            ]
            for pipe in (pipe_form.main_pipe, pipe_form.incident_pipe)
        ]

    def _display_message_status_bar(self, value: EdgeType | None) -> None:
        assert value is not None  # the user picks a radio button, never none
        message = self.tr("Edge type changed: {edge_type}")
        self.status_bar.show_message(message.format(edge_type=self.tr(value.value)))


def main() -> None:
    run(PipeMainView)


if __name__ == "__main__":
    main()
