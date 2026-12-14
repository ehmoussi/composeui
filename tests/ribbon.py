"""A ribbon of three tabs, shared by the backend tests of ribbons."""

from __future__ import annotations

from attrs import Factory
from typing_extensions import override

from composeui.core.view import (
    ActionView,
    LabelView,
    MainView,
    Ribbon,
    RibbonGroup,
    RibbonTab,
    ToolBar,
    define_view,
)


@define_view
class StudyGroup(RibbonGroup):
    new: ActionView = Factory(ActionView)
    check: ActionView = Factory(ActionView)

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.title = "Study"
        self.new.text = "New"
        self.check.text = "Check"


@define_view
class GeometryGroup(RibbonGroup):
    mesh: ActionView = Factory(ActionView)

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.title = "Geometry"
        self.mesh.text = "Mesh"
        self.mesh.shortcut = "Ctrl+m"


@define_view
class ProjectTab(RibbonTab):
    study: StudyGroup = Factory(StudyGroup)
    geometry: GeometryGroup = Factory(GeometryGroup)

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.title = "Project"


@define_view
class RunGroup(RibbonGroup):
    run: ActionView = Factory(ActionView)
    results: ActionView = Factory(ActionView)

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.title = "Run"
        self.run.text = "Run"
        self.run.shortcut = "Ctrl+r"
        self.results.text = "Results"
        self.results.is_checkable = True


@define_view
class ComputeTab(RibbonTab):
    run: RunGroup = Factory(RunGroup)

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.title = "Compute"


@define_view
class FilesGroup(RibbonGroup):
    report: ActionView = Factory(ActionView)

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.title = "Files"
        self.report.text = "Report"


@define_view
class ExportTab(RibbonTab):
    files: FilesGroup = Factory(FilesGroup)

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.title = "Export"


@define_view
class AppRibbon(Ribbon):
    project: ProjectTab = Factory(ProjectTab)
    compute: ComputeTab = Factory(ComputeTab)
    export: ExportTab = Factory(ExportTab)


@define_view
class ToolsBar(ToolBar):
    undo: ActionView = Factory(ActionView)

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.undo.text = "Undo"


@define_view
class HelpBar(ToolBar):
    manual: ActionView = Factory(ActionView)

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.manual.text = "Manual"


@define_view
class RibbonMainView(MainView):
    app_title = "Ribbon"

    # a toolbar on each side of the ribbon, which keeps a row of its own
    tools: ToolsBar = Factory(ToolsBar)
    ribbon: AppRibbon = Factory(AppRibbon)
    help: HelpBar = Factory(HelpBar)
    last: LabelView = Factory(LabelView)

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        project = self.ribbon.project
        project.study.check.triggered.connect(lambda: self._did("Checked"))
        project.geometry.mesh.triggered.connect(lambda: self._did("Meshed"))
        self.ribbon.compute.run.run.triggered.connect(lambda: self._did("Ran"))

    def _did(self, text: str) -> None:
        self.last.text = text
