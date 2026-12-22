"""Build sample apps for the widget catalog screenshots, from the widget gallery's views."""

from __future__ import annotations

import functools
from typing import TYPE_CHECKING

import attrs
from typing_extensions import override

from composeui.core import view as v
from examples import gallery
from examples.gallery import Panes as SampleSplitter
from examples.gallery import SampleForm

if TYPE_CHECKING:
    from collections.abc import Callable

__all__ = [
    "Preview",
    "SampleForm",
    "SamplePage",
    "SampleSplitter",
    "open_dialog",
    "preview_factory",
]


@v.define_view
class Preview(v.MainView):
    app_title = "Widget preview"
    has_file_menu = False

    sample: v.View

    @property
    @override
    def languages(self) -> list[str]:
        return ["en", "fr"]


@v.define_view
class SampleSidebar(v.SidebarView):
    filter: v.InputView = v.child(v.InputView, text="North wing")


@v.define_view
class SamplePage(v.PageView):
    route = "overview"
    page_title = "Overview"

    heading: v.LabelView = v.child(v.LabelView, text="North wing", role=v.TextRole.TITLE)
    description: v.LabelView = v.child(v.LabelView, text="3 rooms ready for inspection")


@v.define_view
class ResultsPage(v.PageView):
    route = "results"
    page_title = "Results"

    result: v.LabelView = v.child(v.LabelView, text="Inspection complete")


@v.define_view
class SampleRouter(v.Router):
    overview: SamplePage = attrs.Factory(SamplePage)
    results: ResultsPage = attrs.Factory(ResultsPage)


def badged_pages() -> SampleRouter:
    router = SampleRouter()
    router.results.badge = "2"
    return router


def _samples() -> dict[str, Callable[[], v.View]]:
    """Get what makes the sample of each view: the gallery's card, or a view of its window.

    A field shows alone, without the gallery's buttons beside it. The gallery's own router
    and sidebar hold all its pages: a smaller router stands for them.
    """
    families = gallery.Families()
    pages = [page for page in families.pages if isinstance(page, gallery.Family)]
    samples = {sample.name: sample.make for page in pages for sample in page.cards.items}
    samples.update({sample.name: sample.make for sample in gallery.field_samples()})
    toolbar = functools.partial(gallery.Toolbar, title="Gallery")
    samples.update(
        {
            "Menu": functools.partial(gallery.Messages, title="Messages"),
            "FileMenu": v.FileMenu,
            "LanguageMenu": v.LanguageMenu,
            "ThemeMenu": v.ThemeMenu,
            "ToolBar": toolbar,
            "ActionView": toolbar,
            "SeparatorAction": toolbar,
            "PickFileAction": toolbar,
            "Ribbon": gallery.Ribbon,
            "RibbonTab": gallery.Ribbon,
            "RibbonGroup": gallery.Ribbon,
            "StatusZones": gallery.Zones,
            "StatusBar": lambda: v.StatusBar(message="Inspection saved", timeout=0),
            "NotificationBar": lambda: v.NotificationBar(message="Inspection saved"),
            "SidebarView": lambda: SampleSidebar(title="Filter rooms"),
            "PageView": SamplePage,
            "PageAction": badged_pages,
            "Router": SampleRouter,
            "MainView": SampleRouter,
        }
    )
    return samples


_SAMPLES = _samples()


def preview_factory(name: str) -> Callable[[], v.MainView]:
    make_sample = _SAMPLES[name]

    def build() -> v.MainView:
        sample = make_sample()
        if isinstance(sample, v.FormRowView):
            sample = SampleForm(field=sample)
        content = v.LabelView(text="North wing inspection")
        if isinstance(sample, v.StatusBar):
            return Preview(sample=content, status_bar=sample, minimum_width=0, minimum_height=0)
        if isinstance(sample, v.NotificationBar):
            return Preview(sample=content, notification=sample, minimum_width=0, minimum_height=0)
        return Preview(sample=sample, minimum_width=0, minimum_height=0)

    return build


def open_dialog(app: v.MainView, _model: object) -> None:
    if isinstance(app, Preview) and isinstance(app.sample, v.DialogView):
        app.sample.open()
