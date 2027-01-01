"""The charts, pie charts, heatmaps and color legends, on the web.

The page's script draws a chart and a heatmap from the text of its `data-chart`, and posts what
the user does there.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any

from tests.contracts.webdriver.base import WebBase

if TYPE_CHECKING:
    from composeui.core.view import View
    from tests.contracts.webdriver.base import _Part


class WebCharts(WebBase):
    #: the number of the region that the user zoomed from, and the x range zoomed to
    _zoomed: tuple[int, tuple[float, float]] = (-1, (0, 0))

    def figure_title(self, view: View) -> str:
        captions = [part for part in self._tree(view).walk() if part.tag == "figcaption"]
        return "".join(caption.all_text for caption in captions)

    def axis_titles(self, view: View) -> tuple[str, str]:
        spec = self._chart_spec(view)
        return spec["x"]["label"], spec["y"]["label"]

    def color_legend(self, view: View) -> list[str]:
        root = self._tree(view)
        holders = [part for part in (root, *root.walk()) if _is_legend(part)]
        if len(holders) == 0:
            return []
        (holder,) = holders
        # its title, if any, over the bar and its values
        return [part.text for part in holder.walk() if part.text.strip() != ""]

    def slices(self, view: View) -> list[str]:
        return [part.all_text for part in self._tree(view).walk() if part.tag == "li"]

    def series_shown(self, view: View) -> list[str]:
        series = self._chart_spec(view)["series"]
        return [each["name"] for each in series if not each.get("hidden")]

    async def click_series(self, view: View, name: str) -> None:
        series = self._chart_spec(view)["series"]
        (clicked,) = [each for each in series if each["name"] == name]
        hidden = json.dumps({clicked["key"]: not clicked.get("hidden")})
        self._send_figure(view, {"event": "series", "hidden": hidden})

    async def click_plot(self, view: View, x: float, y: float) -> None:
        self._send_figure(view, {"event": "click", "x": str(x), "y": str(y)})

    async def zoom_plot(self, view: View, x: tuple[float, float], y: tuple[float, float]) -> None:
        assert self._holding(view, "data-chart-drag") == "zoom"  # else the page's script moves it
        region = json.loads(self._holding(view, "data-chart-region"))
        ends = {"x_min": x[0], "x_max": x[1], "y_min": y[0], "y_max": y[1]}
        form = {"event": "region", "number": str(region["number"])}
        self._zoomed = (region["number"], x)
        self._send_figure(view, {**form, **{name: str(end) for name, end in ends.items()}})

    def plot_range(self, view: View) -> tuple[float, float]:
        region = json.loads(self._holding(view, "data-chart-region"))
        number, zoomed = self._zoomed
        # the page's script keeps the user's zoom until the number changes
        low, high = zoomed if region["number"] == number else region["x"]
        return float(low), float(high)

    def _send_figure(self, view: View, form: dict[str, str]) -> None:
        plots = [part for part in self._tree(view).walk() if "data-chart" in part.attributes]
        # the page's script sends nothing for a disabled one
        if not any("data-chart-disabled" in part.attributes for part in plots):
            self._send(view, form)

    def _chart_spec(self, view: View) -> Any:
        return json.loads(self._holding(view, "data-chart"))

    def _holding(self, view: View, name: str) -> str:
        """Get the value of the attribute `name` of an element of `view`."""
        (value,) = [
            part.attributes[name] for part in self._tree(view).walk() if name in part.attributes
        ]
        return value or ""


def _is_legend(part: _Part) -> bool:
    """Tell whether `part` holds the colors' bar and their title, one over the other."""
    return any(
        "data-color-bar" in bar.attributes for child in part.children for bar in child.children
    ) and not any(_is_legend(child) for child in part.children)
