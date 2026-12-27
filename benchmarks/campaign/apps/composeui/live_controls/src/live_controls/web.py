"""The web renderers of the controls: HTML with htmx attributes, styled by `explorer.css`."""

from __future__ import annotations

from typing import TYPE_CHECKING

from composeui.webcore.markup import Html
from composeui.webcore.webrenderer import WebRenderer
from typing_extensions import override

from live_controls import EachClickButtonView, LiveRangeView

if TYPE_CHECKING:
    from collections.abc import Mapping

    from markupsafe import Markup

_INPUT = Html(
    '<input id="{id}-{name}" type="range" name="{name}" min="{minimum:g}" max="{maximum:g}"'
    ' step="{step:g}" value="{value:g}" aria-label="{label}" autocomplete="off"'
    ' hx-post="/_composeui/widget/{id}" hx-trigger="input" hx-vals="{vals}"'
    ' hx-include="closest [data-cui]" hx-sync="closest [data-cui]:queue last" hx-swap="none">'
)


class WebLiveRangeRenderer(WebRenderer[LiveRangeView]):
    """The handles post both values. htmx holds the moves made during a request, and sends the
    last one after it."""

    _role = "live_range"

    def __init__(self, view: LiveRangeView) -> None:
        super().__init__(view)
        fields = ("value", "minimum", "maximum", "step", "low_text", "high_text")
        self._refresh_dispatcher.update(dict.fromkeys(fields, self._mark_dirty))

    @override
    def to_html(self, *, oob: bool = False) -> Markup:
        view = self._view
        handles = [
            _INPUT.format(
                id=self.widget_id,
                name=name,
                minimum=view.minimum,
                maximum=view.maximum,
                step=view.step,
                value=value,
                label=label,
                vals='{"event": "move"}',
            )
            for name, label, value in zip(
                ("low", "high"), (view.low_text, view.high_text), view.value, strict=True
            )
        ]
        return Html('<div {} role="group">{}{}</div>').format(
            self._root_attributes(oob=oob), *handles
        )

    @override
    def dispatch(self, event: str, form: Mapping[str, str]) -> None:
        view = self._view
        # a handle dragged past the other one becomes the other end
        value = tuple(sorted(float(form[name]) for name in ("low", "high")))
        if event != "move" or not view.minimum <= value[0] <= value[1] <= view.maximum:
            return
        if value != view.value:
            with self.stop_refresh():  # the page shows the handles already, and holds one
                view.value = value
            view.value_changed.emit(value)


class WebEachClickButtonRenderer(WebRenderer[EachClickButtonView]):
    """htmx holds the clicks made during a request, and sends them all, one after the other."""

    _role = "each_click_button"

    def __init__(self, view: EachClickButtonView) -> None:
        super().__init__(view)
        self._refresh_dispatcher.update({"text": self._mark_dirty})

    @override
    def to_html(self, *, oob: bool = False) -> Markup:
        return Html(
            '<button {} type="button" hx-post="/_composeui/widget/{}" hx-vals="{}"'
            ' hx-sync="this:queue all" hx-swap="none">{}</button>'
        ).format(
            self._root_attributes(oob=oob), self.widget_id, '{"event": "click"}', self._view.text
        )

    @override
    def dispatch(self, event: str, form: Mapping[str, str]) -> None:
        if event == "click":
            self._view.clicked.emit()


RENDERERS = {
    "live_controls.range": WebLiveRangeRenderer,
    "live_controls.button": WebEachClickButtonRenderer,
}
