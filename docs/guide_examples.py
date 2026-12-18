"""Load documented examples and supply the context of incomplete snippets."""

from __future__ import annotations

import re
import sys
import types
from pathlib import Path
from typing import TYPE_CHECKING, cast

import attrs
from typing_extensions import override
from widget_previews import Preview

from composeui.core import view as views

if TYPE_CHECKING:
    from collections.abc import Callable

_GUIDE = Path(__file__).parent / "user-guide"


def _namespace(
    chapter: str, heading: str, context: dict[str, object] | None = None
) -> dict[str, object]:
    page = _GUIDE / f"{chapter}.md"
    text = page.read_text(encoding="utf-8")
    section = re.search(
        rf"^#{{1,3}} {re.escape(heading)}\n(.*?)(?=^#{{2,3}} |\Z)", text, re.MULTILINE | re.DOTALL
    )
    snippet = re.search(r"```python\n(.*?)\n```", section[1], re.DOTALL) if section else None
    if snippet is None:
        msg = f"{page}: no Python example under {heading!r}"
        raise ValueError(msg)
    # attrs resolves each snippet's annotations from the module where it defines its views.
    module = types.ModuleType(f"_guide_{chapter}_{heading}")
    module.__dict__.update(context or {})
    sys.modules[module.__name__] = module
    exec(compile(snippet[1], str(page), "exec"), module.__dict__)  # noqa: S102 (the repo's examples)
    return module.__dict__


def sample(
    chapter: str,
    heading: str,
    name: str,
    *,
    context: dict[str, object] | None = None,
    setup: Callable[[views.View], None] | None = None,
) -> views.MainView:
    """Get the named view from the Python example under a guide heading."""
    namespace = _namespace(chapter, heading, context)
    view = namespace[name]
    if isinstance(view, attrs.Factory):
        view = view.factory()
    if isinstance(view, type) and issubclass(view, views.View):
        if issubclass(view, views.MainView):
            view.has_file_menu = False
        view = view()
    if not isinstance(view, views.View):
        msg = f"{heading}: {name} must be a view"
        raise TypeError(msg)
    if setup is not None:
        setup(view)
    return view if isinstance(view, views.MainView) else Preview(sample=view)


def status() -> views.MainView:
    """Show the Saved message from the status bar example."""
    app = Preview(sample=views.LabelView())
    app.status_bar.timeout = 0
    return sample("building-views", "The status bar", "main_view", context={"main_view": app})


def status_zones() -> views.MainView:
    """Show the zones' example as the end of its code leaves it."""
    app = cast("views.MainView", _namespace("building-views", "Status bar zones")["main_view"])
    (zones,) = (view for view in app.children_views if isinstance(view, views.StatusZones))
    app.status_bar.timeout = 0
    app.status_bar.show_message(app.status_bar.message)  # again, without its timer
    return Preview(sample=zones, status_bar=app.status_bar, minimum_width=0, minimum_height=0)


def notification() -> views.MainView:
    """Show the error from the notification example."""
    return sample(
        "building-views",
        "Notifications",
        "main_view",
        context={"main_view": Preview(sample=views.LabelView())},
    )


def log_message() -> views.MainView:
    """Show the warning from the log message example."""
    log = views.LogView()
    return sample(
        "widgets",
        "Log message",
        "log",
        context={"main_view": types.SimpleNamespace(import_log=log), "log": log},
    )


@views.define_view
class FormPage(views.PageView):
    route = "form"
    page_title = "Form"


@views.define_view
class NewRecordForm(views.FormView):
    name: views.LabelRowInputView = views.child(views.LabelRowInputView, label="Name")


@views.define_view
class Pages(views.Router):
    form: FormPage = attrs.Factory(FormPage)


@attrs.frozen
class Run:
    id: str
    radius: float


@attrs.frozen
class Reading:
    sensor: str
    temperature: float


@views.define_view
class CurveChart(views.ChartView):
    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.title = "Pressure Drop"
        self.x = views.Axis("Flow rate", unit="L/s")
        self.y = views.Axis("Pressure drop", unit="kPa")
        self.height = 235
        self.series = [
            views.Series.line("Computed", [1, 2, 3, 4], [4, 9, 15, 23], color="#3158d4"),
            views.Series.scatter("Measured", [1, 2, 3, 4], [4.2, 8.9, 14.8, 23.6], color="#d87916"),
        ]


@views.define_view
class Measurements(views.TableView):
    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.headers = ["Flow rate (L/s)", "Measured (kPa)", "Computed (kPa)"]
        self.rows = [
            ["1", "4.2", "4.0"],
            ["2", "8.9", "9.0"],
            ["3", "14.8", "15.0"],
            ["4", "23.6", "23.0"],
        ]


def vertical_splitter() -> views.MainView:
    """Provide the chart and measurements assumed by the vertical splitter example."""
    return sample(
        "organizing-the-window",
        "Panes one above the other",
        "ResultSplitter",
        context={
            "attrs": attrs,
            "define_view": views.define_view,
            "SplitterView": views.SplitterView,
            "CurveChart": CurveChart,
            "Measurements": Measurements,
            "STRETCH": views.STRETCH,
        },
    )


@attrs.frozen
class Pipe:
    name: str
    length: float


def results_page(view: views.View) -> None:
    """Fill the table on the Results page and open the page."""
    router = cast("views.Router", view)
    results = router.page("results")
    assert results is not None
    table = next(child for child in results.children_views if isinstance(child, views.TableView))
    table.rows = [["Main pipe", "50"], ["Branch pipe", "25"]]
    router.navigate("results")


def badge_results(view: views.View) -> None:
    """Fill the Results page of the side list's example, badge it and open it."""
    main_view = cast("views.MainView", view)
    router = next(child for child in main_view.children_views if isinstance(child, views.Router))
    results_page(router)
    results = router.page("results")
    assert results is not None
    results.badge = "2"


def expand_order(view: views.View) -> None:
    """Expand order 101 in the table from the guide."""
    table = next(child for child in view.children_views if isinstance(child, views.RecordTableView))
    table.expanded_rows = [0]


def run_records(view: views.View) -> None:
    """Give the record table sample values for its Run and Radius columns."""
    cast("views.RecordTableView[Run]", view).records = [Run("A", 12.5), Run("B", 8.0)]


def editor_contents(view: views.View) -> None:
    """Provide sample command text for the study editor."""
    editor = next(child for child in view.children_views if isinstance(child, views.TextEditorView))
    editor.text = "DEBUT()\n\n# Study commands\n\nFIN()\n"


def show_curve(view: views.View) -> None:
    """Keep the rendered curve in view while the example's logo file is absent."""
    images = [child for child in view.children_views if isinstance(child, views.ImageView)]
    images[0].is_visible = False


def relative_path(view: views.View) -> None:
    """Show the relative path used in the example's explanation."""
    field = next(
        child for child in view.children_views if isinstance(child, views.LabelRowFilePathInputView)
    )
    field.text = "inputs/model.med"


def list_pipes(view: views.View) -> None:
    """Give the list example two pipe records to show."""
    pipes = cast("views.ListView[Pipe]", view)
    pipes.items = [Pipe("Feed", 12), Pipe("Drain", 8)]
    cast("views.ExpanderView", pipes.item_views[0]).is_expanded = True


def pick_folder_entries(view: views.View) -> None:
    """Give the file-picker example two entries to show."""
    dialog = cast("views.ContentDialogView[views.VerticalView]", view)
    entries = next(
        child for child in dialog.content.children_views if isinstance(child, views.TableView)
    )
    entries.rows = [["studies"], ["main.pipe"]]


def source_readings() -> views.MainView:
    """Supply the readings assumed by the large table example."""
    app = types.SimpleNamespace()

    records = [Reading("A12", 21.3), Reading("B04", 19.65), Reading("C33", 23.45)]
    # The guide declares the field as it would in a view, then assigns its source at runtime.
    app.readings = views.SourceTableView()
    scope = _namespace(
        "tables", "A large table", {"Reading": Reading, "records": records, "main_view": app}
    )
    factory = cast("attrs.Factory[views.SourceTableView]", scope["readings"])
    sample_view = factory.factory()
    sample_view.source = app.readings.source
    return Preview(sample=sample_view)
