"""Tests for the renderer contract every backend's renderers follow (`composeui.core.renderer`)."""

from __future__ import annotations

from typing import Any, Optional

import pytest
from typing_extensions import override

from composeui.core.renderer import (
    MissingRefreshAttributeFunctionError,
    NoRenderedObjectError,
    Renderer,
)
from composeui.core.view import LabelView, View, define_view


class _TextRenderer(Renderer[LabelView, list[str]]):
    """A renderer of a label's text into a list, the texts it showed."""

    def __init__(self, view: LabelView, attributes: tuple[str, ...] = ("text",)) -> None:
        super().__init__(view)
        self._refresh_dispatcher.update(dict.fromkeys(attributes, self._show))

    @override
    def render(self) -> None:
        if self._rendered_object is None:
            self._rendered_object = []

    @property
    def shown(self) -> list[str] | None:
        return self._rendered_object

    @staticmethod
    def _show(_view: LabelView, rendered_object: list[str], value: Any) -> None:
        rendered_object.append(str(value))


def test_a_renderer_shows_a_field_by_its_handler_once_rendered() -> None:
    renderer = _TextRenderer(LabelView(text="Ready"))
    with pytest.raises(NoRenderedObjectError):
        renderer.refresh()
    with pytest.raises(NoRenderedObjectError):
        renderer.refresh_attribute("text", "Busy")

    renderer.render()
    renderer.refresh()
    renderer.refresh_attribute("text", "Busy")

    assert renderer.shown == ["Ready", "Busy"]


def test_a_renderer_refuses_a_field_without_a_handler_or_not_the_view_s() -> None:
    renderer = _TextRenderer(LabelView(), attributes=("text", "no_such_field"))
    renderer.render()

    with pytest.raises(MissingRefreshAttributeFunctionError, match=r"LabelView\.is_visible"):
        renderer.refresh_attribute("is_visible", value=False)
    with pytest.raises(AttributeError, match="no_such_field"):
        renderer.refresh_attribute("no_such_field", "x")
    with pytest.raises(AttributeError, match="no_such_field"):
        renderer.refresh()  # its handler for a field the view hasn't


@define_view
class _NotedLabelView(LabelView):
    """A label with data of the app's own, and a place for a child view."""

    note: Any = None
    detail: Optional[LabelView] = None


@define_view(renderer_key="tests.geometry")
class _GeometryView(View):
    """A view with a renderer of its own."""

    path: str = ""


@define_view
class _CountedGeometryView(_GeometryView):
    """A view beside its base, with data: it sets no key of its own."""

    count: int = 0


@define_view(renderer_key="tests.geometry")
class _ScaledGeometryView(_CountedGeometryView):
    """A view that sets the key again: the renderer must show its fields too."""

    scale: float = 1.0


class _GeometryRenderer(Renderer[_GeometryView, list[str]]):
    """A renderer that shows the fields given, and forgot the others."""

    def __init__(self, view: _GeometryView, *shown: str) -> None:
        super().__init__(view)
        self._refresh_dispatcher.update(dict.fromkeys(shown, self._show))

    @override
    def render(self) -> None:
        self._rendered_object = []

    @property
    def shown(self) -> list[str] | None:
        return self._rendered_object

    @staticmethod
    def _show(_view: _GeometryView, rendered_object: list[str], value: Any) -> None:
        rendered_object.append(str(value))


def test_a_view_asks_its_renderer_to_show_its_fields_not_the_app_s_data() -> None:
    label = _NotedLabelView()
    renderer = _TextRenderer(label)
    renderer.render()
    label.renderer = renderer

    label.text = "Busy"
    label.note = "checked"
    with pytest.raises(MissingRefreshAttributeFunctionError, match=r"_NotedLabelView\.is_enabled"):
        label.is_enabled = False

    assert renderer.shown == ["Busy"]


@pytest.mark.parametrize(
    ("old", "new"),
    [(None, LabelView()), (LabelView(), None), (LabelView(), LabelView())],
    ids=["set", "removed", "replaced-by-an-equal-one"],
)
def test_a_view_shown_refuses_a_child_view_set_removed_or_replaced(
    old: LabelView | None, new: LabelView | None
) -> None:
    label = _NotedLabelView(detail=old)
    renderer = _TextRenderer(label)
    renderer.render()
    label.renderer = renderer

    with pytest.raises(MissingRefreshAttributeFunctionError, match=r"_NotedLabelView\.detail"):
        label.detail = new
    label.detail = old  # the view it shows already


@pytest.mark.parametrize(("shown", "texts"), [((), []), (("count",), ["1"])], ids=["data", "shown"])
def test_a_field_added_without_a_key_is_data_unless_the_renderer_shows_it(
    shown: tuple[str, ...], texts: list[str]
) -> None:
    view = _CountedGeometryView()
    renderer = _GeometryRenderer(view, *shown)
    renderer.render()
    view.renderer = renderer

    view.count += 1

    assert renderer.shown == texts


@pytest.mark.parametrize(
    ("name", "value"),
    [("is_visible", False), ("path", "part.step"), ("count", 1), ("scale", 2.0)],
)
def test_a_renderer_that_forgot_a_field_of_a_view_that_sets_its_key_raises(
    name: str, value: object
) -> None:
    view = _ScaledGeometryView()
    renderer = _GeometryRenderer(view)
    renderer.render()
    view.renderer = renderer

    with pytest.raises(MissingRefreshAttributeFunctionError, match=name):
        setattr(view, name, value)


def test_a_field_of_the_app_s_data_takes_values_that_equality_cannot_compare() -> None:
    numpy = pytest.importorskip("numpy")
    label = _NotedLabelView()
    first, second = numpy.zeros(3), numpy.ones(3)

    label.note = first  # not shown yet
    renderer = _TextRenderer(label)
    renderer.render()
    label.renderer = renderer
    label.note = second

    assert label.note is second


def test_a_renderer_outside_a_toolkit_calls_back_at_once() -> None:
    renderer = _TextRenderer(LabelView())
    called: list[None] = []

    renderer.call_on_main_thread(lambda: called.append(None))

    assert called == [None]
