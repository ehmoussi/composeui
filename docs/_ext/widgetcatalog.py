"""The `widget-catalog` directive: a table of the views of `composeui.core.view`.

Built from the views' renderer keys and the backends' ``RENDERERS``, so a new view, or a
backend that renders it, enters the catalog without editing it.
"""

from __future__ import annotations

import importlib
import inspect
import pkgutil
from pathlib import Path
from typing import TYPE_CHECKING, Any, ClassVar

from docutils import nodes
from docutils.parsers.rst import directives
from sphinx.util.docutils import SphinxDirective
from widgetguide import guide_section

from composeui.core import _views as views_package
from composeui.core import view as view_module
from composeui.core.registry import RendererType

if TYPE_CHECKING:
    from types import ModuleType

    from sphinx.application import Sphinx

_KEY_ATTRIBUTES = {"views": "_renderer_key", "form-rows": "_field_renderer_key"}


def _family_modules() -> list[ModuleType]:
    """Get the modules of `composeui.core._views`, which define the views of each family."""
    return [
        importlib.import_module(f"{views_package.__name__}.{info.name}")
        for info in pkgutil.iter_modules(views_package.__path__)
    ]


def _catalog(key_attribute: str) -> list[tuple[str, str, str]]:
    """List the public views with a key in `key_attribute`: (name, key, summary).

    By family, the module that defines them, then in their order there.
    """
    public = set(view_module.__all__)
    views = [
        cls
        for module in _family_modules()
        for name, cls in vars(module).items()
        if inspect.isclass(cls)
        and name in public
        and cls.__module__ == module.__name__
        and issubclass(cls, view_module.View)
        and getattr(cls, key_attribute, None) is not None
    ]
    views.sort(key=lambda cls: (cls.__module__, inspect.getsourcelines(cls)[1]))
    rows = []
    for cls in views:
        # only the view's own docstring: an undocumented view says nothing rather than
        # its base's summary
        doc = inspect.cleandoc(cls.__dict__.get("__doc__") or "")
        rows.append((cls.__name__, getattr(cls, key_attribute), doc.split("\n\n")[0]))
    return rows


def _registered_keys() -> dict[RendererType, set[str]]:
    """Give the renderer keys that each backend registers, the web first, as in the guides."""
    return {
        renderer_type: set(importlib.import_module(renderer_type.value.renderers).RENDERERS)
        for renderer_type in sorted(RendererType, key=lambda one: one is not RendererType.WEB)
    }


class WidgetCatalog(SphinxDirective):
    option_spec: ClassVar[dict[str, Any]] = {
        "kind": lambda argument: directives.choice(argument, list(_KEY_ATTRIBUTES)),
    }

    def _preview(self, name: str, backend: RendererType, *, supported: bool) -> str:
        if not supported:
            return "—"
        label = f"{name} on {backend.name.title()}"
        path = f"images/widgets/{name}-{backend.name.lower()}.png"
        self.env.note_dependency(path)
        if not (Path(self.env.srcdir) / path).is_file():
            return "✓"
        return f"![{label}]({path})"

    def run(self) -> list[nodes.Node]:
        registered = _registered_keys()
        backends = "".join(f" {renderer_type.name.title()} |" for renderer_type in registered)
        # the directive is used in MyST pages, which parse nested text as Markdown
        lines = [
            f"| View |{backends}",
            "| --- |" + " :-: |" * len(registered),
        ]
        for name, key, summary in _catalog(_KEY_ATTRIBUTES[self.options["kind"]]):
            text = " ".join(summary.split()).replace("|", "\\|")
            shown = "".join(
                f" {self._preview(name, backend, supported=key in keys)} |"
                for backend, keys in registered.items()
            )
            details = (
                f"{{py:class}}`~composeui.core.view.{name}`<br>`{key}`<br>{text}<br>"
                f"[How to use it]({guide_section(name)})"
            )
            lines.append(f"| {details} |{shown}")
        content = self.parse_text_to_nodes("\n".join(lines))
        for root in content:
            for table in root.findall(nodes.table):
                table["classes"].append("widget-catalog")
            for image in root.findall(nodes.image):
                # Sphinx links images with a display size to their original file.
                image["width"] = "160px"
                image["loading"] = "lazy"
        return content  # type: ignore[no-any-return]


def setup(app: Sphinx) -> dict[str, Any]:
    app.add_directive("widget-catalog", WidgetCatalog)
    app.add_css_file("widget-catalog.css")
    return {"parallel_read_safe": True, "parallel_write_safe": True}
