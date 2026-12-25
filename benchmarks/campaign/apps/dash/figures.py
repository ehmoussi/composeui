"""The charts without their data, which `assets/` fills in the browser, and their colors."""

from __future__ import annotations

from typing import Any

import plotly.graph_objects as go

from campaign import RESULTS
from filters import FILTERS

INK, MUTED, GRID = "#1f2933", "#52606d", "#e4e7eb"
HIDDEN, SHOWN = "#d5dae0", "#4a86cf"
KEPT, REJECTED = "#0b8457", "#d1373c"
#: the colors of the two runs that stand out, which nothing else in the page has
CURRENT, POINTED = "#111111", "#ff8c00"

Axis = tuple[str, float, float]


def points(x: str, y: str) -> go.Figure:
    """Draw a mark for each run: all of them, those shown, then the kept and the rejected ones.

    The first shape is the selection, and the annotations are the marks of the current and of the
    pointed run: they move without a new calculation of the 50,000 marks. These two are no shapes,
    because a shape with a size in pixels gives wrong coordinates to the next one that is drawn.
    """
    figure = go.Figure(
        layout=_layout(
            x,
            y,
            dragmode="drawrect",
            hovermode="closest",
            hoverdistance=10,
            newshape={"line": {"color": MUTED, "width": 1.5}, "fillcolor": "rgba(0,0,0,0)"},
            shapes=[
                {
                    "type": "rect",
                    "visible": False,
                    "line": {"color": MUTED, "width": 1.5},
                    "fillcolor": "rgba(82,96,109,0.08)",
                }
            ],
            annotations=[_mark(CURRENT), _mark(POINTED)],
        )
    )
    for axis, name in ((figure.layout.xaxis, x), (figure.layout.yaxis, y)):
        axis.range = FILTERS[name][:2]
        axis.fixedrange = True
    figure.add_scattergl(name="Not shown", marker={"color": HIDDEN})
    figure.add_scattergl(name="Shown", marker={"color": SHOWN})
    decided = {"size": 10, "line": {"color": "white", "width": 1}}
    figure.add_scattergl(name="Kept", marker={**decided, "color": KEPT, "symbol": "diamond"})
    figure.add_scattergl(name="Rejected", marker={**decided, "color": REJECTED, "symbol": "x"})
    figure.update_traces(mode="markers", x=[], y=[], hoverinfo="none")
    # only the runs shown can be pointed
    figure.data[0].hoverinfo = "skip"
    return figure


def histogram(x: str, low: float, high: float, bars: int) -> go.Figure:
    """Draw the bars of the runs shown."""
    width = (high - low) / bars
    figure = go.Figure(layout=_layout(x, "Runs", bargap=0.08))
    middles = [low + width * (index + 0.5) for index in range(bars)]
    figure.add_bar(x=middles, y=[0] * bars, marker={"color": SHOWN}, hoverinfo="skip")
    figure.update_xaxes(range=[low, high], fixedrange=True)
    figure.update_yaxes(rangemode="tozero", fixedrange=True, nticks=5)
    return figure


def parallel() -> go.Figure:
    """Draw a vertical axis per result, and a line per run shown."""
    figure = go.Figure(layout=_layout("", "", margin={"l": 44, "r": 32, "t": 48, "b": 18}))
    figure.add_parcoords(
        line={"color": SHOWN},
        labelfont={"size": 10},
        tickfont={"size": 9},
        # the ends of the axes would be over their names
        rangefont={"size": 1, "color": "rgba(0,0,0,0)"},
        dimensions=[
            {"label": name.replace(" ", "<br>", 1), "range": FILTERS[name][:2], "values": []}
            for name in RESULTS
        ],
    )
    return figure


def warm_up(times: list[float]) -> go.Figure:
    """Draw the curves of the current and of the pointed run."""
    figure = go.Figure(
        layout=_layout(
            "Time (s)",
            "Temperature (°C)",
            hovermode=False,
        )
    )
    for color in (CURRENT, POINTED):
        figure.add_scatter(x=times, y=[], mode="lines", line={"color": color, "width": 2})
    figure.update_xaxes(range=[times[0], times[-1]], fixedrange=True)
    # the highest curve of both campaigns ends at 228 °C
    figure.update_yaxes(range=[20, 240], fixedrange=True, nticks=5)
    return figure


def _mark(color: str) -> dict[str, Any]:
    """Get an empty frame of 16 pixels, around a point that the browser gives."""
    return {
        "visible": False,
        "text": " ",
        "showarrow": False,
        "width": 10,
        "height": 10,
        "borderwidth": 3,
        "borderpad": 1,
        "bordercolor": color,
    }


def _layout(x: str, y: str, **options: Any) -> dict[str, Any]:
    axis = {
        "gridcolor": GRID,
        "linecolor": GRID,
        "zeroline": False,
        "type": "linear",
        "ticks": "outside",
    }
    axis |= {"tickcolor": GRID, "automargin": False}
    return {
        "template": None,
        "font": {"family": "system-ui, sans-serif", "size": 11, "color": MUTED},
        "margin": {"l": 48, "r": 12, "t": 8, "b": 38},
        "paper_bgcolor": "white",
        "plot_bgcolor": "white",
        "showlegend": False,
        "xaxis": {**axis, "title": {"text": x, "standoff": 6}},
        "yaxis": {**axis, "title": {"text": y, "standoff": 6}},
        **options,
    }
