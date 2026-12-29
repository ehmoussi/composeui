"""Load documented examples and supply the context of incomplete snippets."""

from __future__ import annotations

import atexit
import functools
import importlib
import re
import sys
import tempfile
import types
from pathlib import Path
from typing import TYPE_CHECKING, cast

import attrs
from widget_previews import Preview

from composeui.core import view as views

if TYPE_CHECKING:
    from collections.abc import Callable

_DOCS = Path(__file__).parent
#: a script of an example, which names its file in its first line
_SCRIPT = re.compile(r"^```javascript\n(/\* ([\w./]+) \*/\n.*?)^```$", re.MULTILINE | re.DOTALL)

#: a module of an app that a section shows, which the text before it names
_APP_MODULE = re.compile(
    r"^`(my_app/[\w/]+\.py)`:\n\n```python\n(.*?)^```$", re.MULTILINE | re.DOTALL
)
#: a script or a stylesheet of that app, which names its file in its first line
_APP_FILE = re.compile(
    r"^```(?:javascript|css)\n(/\* (my_app/[\w./]+) \*/\n.*?)^```$", re.MULTILINE | re.DOTALL
)


@functools.cache
def _script_folder(section: str) -> Path:
    """Write the scripts of a section in a folder, the same at each build of the example."""
    folder = tempfile.TemporaryDirectory(prefix="composeui-guide-")
    atexit.register(folder.cleanup)
    for code, name in _SCRIPT.findall(section):
        path = Path(folder.name, name)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(code, encoding="utf-8")
    return Path(folder.name)


def _namespace(
    chapter: str, heading: str, context: dict[str, object] | None = None
) -> dict[str, object]:
    page = _DOCS / "user-guide" / f"{chapter}.md"
    if not page.is_file():
        page = _DOCS / "widgets" / f"{chapter}.md"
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
    if section is not None and _SCRIPT.search(section[1]) is not None:
        # the example finds its scripts beside its own file
        module.__file__ = str(_script_folder(section[1]) / "app.py")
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


@functools.cache
def _app_folder(page: str, heading: str) -> Path:
    """Write the files of the `my_app` that a section shows, once, for an import of its modules."""
    text = (_DOCS / page).read_text(encoding="utf-8").partition(f"### {heading}\n")[2]
    section = re.split(r"^#{2,3} ", text, maxsplit=1, flags=re.MULTILINE)[0]
    files = _APP_MODULE.findall(section)
    files += [(name, code) for code, name in _APP_FILE.findall(section)]
    folder = tempfile.TemporaryDirectory(prefix="composeui-guide-")
    atexit.register(folder.cleanup)
    for name, code in files:
        path = Path(folder.name, name)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(code, encoding="utf-8")
    return Path(folder.name)


def board() -> views.MainView:
    """Get the board of cards of the technical guide."""
    folder = _app_folder("technical-guide/extending.md", "Put views in a widget of your own")
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))
    main_view: type[views.MainView] = importlib.import_module("my_app.board").BoardMainView
    main_view.has_file_menu = False
    return main_view()


def status() -> views.MainView:
    """Show the Saved message from the status bar example."""
    app = Preview(sample=views.LabelView())
    app.status_bar.timeout = 0
    return sample("main-view", "The status bar", "main_view", context={"main_view": app})


def status_zones() -> views.MainView:
    """Show the zones' example as the end of its code leaves it."""
    app = cast("views.MainView", _namespace("main-view", "Status bar zones")["main_view"])
    (zones,) = (view for view in app.children_views if isinstance(view, views.StatusZones))
    app.status_bar.timeout = 0
    app.status_bar.show_message(app.status_bar.message)  # again, without its timer
    return Preview(sample=zones, status_bar=app.status_bar, minimum_width=0, minimum_height=0)


def notification() -> views.MainView:
    """Show the error from the notification example."""
    return sample(
        "main-view",
        "Notifications",
        "main_view",
        context={"main_view": Preview(sample=views.LabelView())},
    )


def log_message() -> views.MainView:
    """Show the warning from the log message example."""
    log = views.LogView()
    return sample(
        "showing-results",
        "Log message",
        "log",
        context={"main_view": types.SimpleNamespace(import_log=log), "log": log},
    )


@attrs.frozen
class Run:
    id: str
    radius: float


def select_station(view: views.View) -> None:
    """Select a station on the map, which selects its row in the table."""
    places = next(child for child in view.children_views if isinstance(child, views.MapView))
    places.selected_keys = ["B07"]
    places.selection_changed.emit(places.selected_keys)


def results_page(view: views.View) -> None:
    """Fill the table on the Results page and open the page."""
    router = cast("views.Router", view)
    results = router.page("results")
    assert results is not None
    table = next(child for child in results.children_views if isinstance(child, views.TableView))
    table.rows = [["Main pipe", "50"], ["Branch pipe", "25"]]
    router.navigate("results")


def inner_results_page(view: views.View) -> None:
    """Open the Results page of the example of pages inside a page."""
    main_view = cast("views.MainView", view)
    router = next(child for child in main_view.children_views if isinstance(child, views.Router))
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
        child for child in view.children_views if isinstance(child, views.FormFilePathInputView)
    )
    field.text = "inputs/model.med"


def expand_pipe(view: views.View) -> None:
    """Expand the first pipe of the list example."""
    (pipes,) = (child for child in view.children_views if isinstance(child, views.ListView))
    cast("views.ExpanderView", pipes.item_views[0]).is_expanded = True


def pick_folder_entries(view: views.View) -> None:
    """Give the file-picker example two entries to show."""
    dialog = cast("views.ContentDialogView[views.VerticalView]", view)
    entries = next(
        child for child in dialog.content.children_views if isinstance(child, views.TableView)
    )
    entries.rows = [["studies"], ["main.pipe"]]
