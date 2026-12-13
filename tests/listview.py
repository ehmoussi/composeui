"""Pipes shown as an expander each, shared by the core and backend tests of `ListView`."""

from __future__ import annotations

import functools
import itertools
from typing import TYPE_CHECKING

import attrs
from typing_extensions import override

from composeui.core.translation import T
from composeui.core.view import (
    ButtonVariant,
    ButtonView,
    ExpanderView,
    LabelView,
    ListView,
    MainView,
    View,
    child,
    define_view,
)

if TYPE_CHECKING:
    from collections.abc import Hashable


@attrs.frozen
class Pipe:
    name: str
    length: float


@define_view
class PipeExpander(ExpanderView):
    length: LabelView = child(LabelView)
    delete: ButtonView = child(ButtonView, text=T("Delete"), variant=ButtonVariant.DANGER)


@define_view
class PipeList(ListView[Pipe]):
    @override
    def build_item(self, item: Pipe) -> View:
        view = PipeExpander(title=item.name)
        self.update_item(view, item)
        view.delete.clicked.connect(functools.partial(self._delete, item.name))
        return view

    @override
    def item_key(self, item: Pipe) -> Hashable:
        return item.name

    @override
    def update_item(self, view: View, item: Pipe) -> bool:
        assert isinstance(view, PipeExpander)
        view.length.text = f"Length: {item.length:g} m"
        return True

    def _delete(self, name: str, main_view: PipesMainView) -> None:
        """Remove the pipe `name`; the main view tells it, as the record's own view is gone."""
        remaining = [pipe for pipe in self.items if pipe.name != name]
        self.items = remaining
        main_view.status_bar.show_message(f"Deleted {name}")


@define_view
class PipesMainView(MainView):
    app_title = "Pipes"
    extension = ".pipes"

    add: ButtonView = child(ButtonView, text="Add a pipe")
    pipes: PipeList = attrs.Factory(PipeList)

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.add.clicked.connect(self._add)

    def _add(self) -> None:
        """Add a pipe first, ahead of the others."""
        self.pipes.items = [Pipe("Feed", 1), *self.pipes.items]


#: two pipes to start with
PIPES = [Pipe("Main line", 12), Pipe("Return", 3)]


#: numbers each run of `ReplacedPipesMainView`'s query: its pipes are new each time
_RUNS = itertools.count()
#: the pipes that each run of the query gives
RUN_PIPES = 10


@define_view
class ReplacedPipesMainView(PipesMainView):
    """Pipes whose records Refresh replaces with new ones, as a query run again does."""

    refresh: ButtonView = child(ButtonView, text="Refresh")

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.refresh.clicked.connect(self.run_query)
        self.run_query()

    def run_query(self) -> None:
        """Replace the pipes with the next run's, none of them shown before."""
        run = next(_RUNS)
        self.pipes.items = [Pipe(f"Pipe {run}.{index}", index) for index in range(RUN_PIPES)]


@define_view
class CachedPipeList(PipeList):
    """Pipes whose views it keeps, by name: a pipe shown again gets its view back."""

    @override
    def build_item(self, item: Pipe) -> View:
        cache: dict[str, View] = self.__dict__.setdefault("_cache", {})
        if item.name not in cache:
            cache[item.name] = super().build_item(item)
        return cache[item.name]


@define_view
class CachedPipesMainView(MainView):
    """Pipes that Hide filters out, but the first, and Show shows again, with their views."""

    app_title = "Pipes"
    extension = ".pipes"

    hide: ButtonView = child(ButtonView, text="Hide")
    show: ButtonView = child(ButtonView, text="Show")
    pipes: CachedPipeList = attrs.Factory(CachedPipeList)

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.pipes.items = PIPES
        self.hide.clicked.connect(lambda: setattr(self.pipes, "items", PIPES[1:]))
        self.show.clicked.connect(lambda: setattr(self.pipes, "items", PIPES))
