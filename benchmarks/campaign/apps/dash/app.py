"""Campaign explorer: a team looks for the few heat sinks to build among thousands of runs.

The browser has every run, and filters, sorts and draws them: see `assets/`. The server gives the
runs, the warm-up curves one by one, and the decisions, which it keeps in a file.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import TYPE_CHECKING, Any

import dash_ag_grid as dag
from dash import (
    ClientsideFunction,
    Dash,
    Input,
    LocalSharedStorage,
    Output,
    State,
    callback,
    clientside_callback,
    ctx,
    dcc,
    html,
    set_props,
)
from fastapi import Response

import figures
from campaign import RESULTS, SIZES, TIMES
from decisions import Decisions, Request
from filters import FILTERS
from runs import CAMPAIGNS, DECIMALS

if TYPE_CHECKING:
    from dash.development.base_component import Component

#: the topic that tells that there are new decisions
TOPIC = "decisions"
#: milliseconds between two questions of a page to the server, which find a lost connection
HEARTBEAT = 2_000
CHARTS = ["mass", "pressure", "heights", "powers", "warm-up", "parallel"]
ACTIONS = ["keep", "reject", "clear", "undo", "redo"]
SLIDERS = [f"filter-{index}" for index in range(len(FILTERS))]

data = Path(os.environ.get("DATA", "data"))
data.mkdir(parents=True, exist_ok=True)
decisions = Decisions(data / "decisions.sqlite")

app = Dash(
    __name__,
    title="Campaign explorer",
    update_title=None,
    compress=True,
    backend="fastapi",
    shared_storage=LocalSharedStorage(),
)
server = app.server


# --- The layout ----------------------------------------------------------------------------------


def _slider(index: int, name: str) -> Component:
    first, last, step = FILTERS[name]
    return html.Div(
        [
            html.Label(name),
            html.Output(id=f"{SLIDERS[index]}-text"),
            dcc.RangeSlider(
                first,
                last,
                step,
                value=[first, last],
                marks=None,
                updatemode="drag",
                allow_direct_input=False,
                id=SLIDERS[index],
            ),
        ],
        className="filter",
    )


def _chart(title: str, name: str, figure: Any, legend: Any = (), **options: Any) -> Component:
    graph = dcc.Graph(
        id=name,
        figure=figure,
        # the points at the resolution of the screen, and not at twice this
        config={
            "displayModeBar": False,
            "responsive": True,
            "doubleClick": False,
            "plotGlPixelRatio": 1,
        },
        **options,
    )
    return html.Section(
        [html.H2([title, *legend]), html.Div(graph, id=f"{name}-box", className="plot")],
        className=f"chart {name}",
        role="group",
        **{"aria-label": title},
    )


#: outside of the charts, which would draw it again at each change
LEGEND = [
    html.Span([html.Span(mark, style={"color": color}), f" {name}"], className="legend")
    for name, mark, color in (
        ("Rejected", "✖", figures.REJECTED),
        ("Kept", "◆", figures.KEPT),
        ("Shown", "●", figures.SHOWN),
        ("Not shown", "●", figures.HIDDEN),
    )
]


def _table() -> Component:
    names = ["Run", *DECIMALS]
    return html.Section(
        dag.AgGrid(
            id="table",
            columnDefs=[
                *({"field": str(index), "headerName": name} for index, name in enumerate(names)),
                {
                    "colId": "decision",
                    "headerName": "Decision",
                    "valueGetter": {"function": "decisionOf(params)"},
                },
            ],
            defaultColDef={
                "flex": 1,
                "minWidth": 60,
                "sortable": True,
                "sortingOrder": ["asc", "desc"],
                "resizable": False,
                "suppressMovable": True,
                "suppressHeaderMenuButton": True,
                "wrapHeaderText": True,
                "autoHeaderHeight": True,
            },
            rowModelType="infinite",
            eventListeners={
                "rowClicked": ["pickRow(params)"],
                "modelUpdated": ["markCurrentRow()"],
            },
            dashGridOptions={
                "theme": "themeBalham",
                "animateRows": False,
                "suppressCellFocus": True,
                "suppressHeaderFocus": True,
                "suppressColumnVirtualisation": True,
                "ensureDomOrder": True,
                "rowHeight": 24,
                "rowSelection": {
                    "mode": "singleRow",
                    "checkboxes": False,
                    "enableClickSelection": False,
                },
            },
            style={"height": "100%"},
        ),
        id="runs",
        className="table",
        tabIndex=0,
        role="region",
        **{"aria-label": "Runs"},
    )


def _button(name: str, action: str) -> Component:
    return html.Button(name, id=action)


app.layout = html.Main(
    [
        html.Header(
            [
                html.H1("Campaign explorer"),
                html.Label("Campaign", htmlFor="size"),
                dcc.Dropdown(
                    list(SIZES), next(iter(SIZES)), id="size", clearable=False, searchable=False
                ),
                html.Span(id="count", className="count"),
                html.Span(id="connection", className="warning", role="status"),
                html.Button("Copy link", id="copy-link"),
                html.Button("Download CSV", id="download-csv"),
            ]
        ),
        html.Aside(
            [
                *(_slider(index, name) for index, name in enumerate(FILTERS)),
                html.Button("Reset filters", id="reset"),
                html.Hr(),
                html.Div(id="pointed-text", className="pointed-text"),
                html.Div(id="current-text", className="current-text"),
                html.Div(
                    [
                        _button("Keep", "keep"),
                        _button("Reject", "reject"),
                        _button("Clear", "clear"),
                    ],
                    className="buttons",
                ),
                html.Div(id="decisions-text"),
                html.Div([_button("Undo", "undo"), _button("Redo", "redo")], className="buttons"),
                html.Div(id="undo-text", className="warning", role="status"),
            ]
        ),
        _chart(
            "Mass and temperature",
            "mass",
            figures.points("Mass (g)", "Final temperature (°C)"),
            LEGEND,
            clear_on_unhover=True,
        ),
        _chart(
            "Pressure and cost",
            "pressure",
            figures.points("Pressure drop (Pa)", "Cost (€)"),
            LEGEND,
            clear_on_unhover=True,
        ),
        _chart("Fin heights", "heights", figures.histogram("Fin height (mm)", 10, 60, 25)),
        _chart("Powers", "powers", figures.histogram("Power (W)", 20, 120, 20)),
        _chart("Warm-up", "warm-up", figures.warm_up(TIMES.tolist())),
        _chart("Parallel axes", "parallel", figures.parallel()),
        _table(),
        dcc.Download(id="download"),
        dcc.Interval(id="heartbeat", interval=HEARTBEAT),
        # what the browser needs to know of the runs
        dcc.Store(
            id="columns",
            data={
                "decimals": DECIMALS,
                "filters": FILTERS,
                "addresses": {
                    size: f"runs/{index}?{CAMPAIGNS[size].digest}"
                    for index, size in enumerate(SIZES)
                },
            },
        ),
        # the campaign whose runs the page has
        dcc.Store(id="campaign"),
        # what the page and the server tell each other
        dcc.Store(id="wanted-curve"),
        dcc.Store(id="curve"),
        dcc.Store(id="outbox"),
        dcc.Store(id="answer"),
        dcc.Store(id="news"),
    ],
    id="page",
)


# --- The server ----------------------------------------------------------------------------------


@server.get("/runs/{index}")
def send_runs(index: int) -> Response:
    """Send the columns of a campaign, which the browser keeps."""
    runs = CAMPAIGNS[list(SIZES)[index]]
    headers = {"Content-Encoding": "gzip", "Cache-Control": "public, max-age=31536000, immutable"}
    return Response(runs.packed, media_type="application/octet-stream", headers=headers)


@callback(Output("curve", "data"), Input("wanted-curve", "data"), prevent_initial_call=True)
def send_curve(wanted: dict[str, Any]) -> dict[str, Any]:
    curve = CAMPAIGNS[wanted["size"]].campaign.curve(wanted["run"])
    return {**wanted, "temperatures": curve.tolist()}


@callback(Output("answer", "data"), Input("outbox", "data"), prevent_initial_call=True)
def save_decisions(outbox: dict[str, Any]) -> dict[str, Any]:
    """Save the decisions of a page, and give it those that it does not know."""
    requests: list[Request] = outbox["requests"]
    refused = []
    if requests:
        refused = decisions.save(outbox["page"], requests)
        ctx.shared_storage.publish(TOPIC, True)
    return {
        "saved": [request["number"] for request in requests],
        "refused": refused,
        "since": outbox["since"],
        "changes": decisions.since(outbox["since"]),
    }


@callback(persistent=True, websocket=True)
async def follow_decisions() -> None:
    """Tell a page the decisions of the team, as they come."""
    version = 0
    with ctx.shared_storage.subscribe(TOPIC) as news:
        changes = decisions.since(version)
        set_props("news", {"data": {"since": version, "changes": changes}})
        async for _ in news:
            version = max([version, *(change["version"] for change in changes)])
            changes = decisions.since(version)
            if changes:
                set_props("news", {"data": {"since": version, "changes": changes}})


# --- The browser ---------------------------------------------------------------------------------


def _in_browser(function: str, *arguments: Any, **options: Any) -> None:
    clientside_callback(ClientsideFunction("explorer", function), *arguments, **options)


sliders = [Output(slider, "value") for slider in SLIDERS]
results = [Output(slider, "value", allow_duplicate=True) for slider in SLIDERS[: len(RESULTS)]]
charts = [State(name, "figure") for name in CHARTS]

_in_browser(
    "start",
    Output("size", "value"),
    Input("page", "id"),
    State("size", "value"),
    State("columns", "data"),
    *charts,
)
_in_browser(
    "openCampaign",
    Output("campaign", "data"),
    Input("size", "value"),
    prevent_initial_call=True,
)
_in_browser(
    "resetFilters",
    *sliders,
    Input("campaign", "data"),
    Input("reset", "n_clicks"),
    prevent_initial_call=True,
)
_in_browser("press", *(Input(name, "n_clicks") for name in ACTIONS), prevent_initial_call=True)
_in_browser("narrow", *results, Input("parallel", "restyleData"), prevent_initial_call=True)
_in_browser("filter", *(Input(slider, "value") for slider in SLIDERS), prevent_initial_call=True)
_in_browser("selectMass", Input("mass", "relayoutData"), prevent_initial_call=True)
_in_browser("selectPressure", Input("pressure", "relayoutData"), prevent_initial_call=True)
_in_browser("clearMass", Input("mass-box", "n_clicks"), prevent_initial_call=True)
_in_browser("clearPressure", Input("pressure-box", "n_clicks"), prevent_initial_call=True)
_in_browser(
    "point", Input("mass", "hoverData"), Input("pressure", "hoverData"), prevent_initial_call=True
)
_in_browser("receiveCurve", Input("curve", "data"), prevent_initial_call=True)
_in_browser("receive", Input("answer", "data"), Input("news", "data"), prevent_initial_call=True)
_in_browser(
    "checkConnection",
    Output("connection", "children"),
    Input("heartbeat", "n_intervals"),
    prevent_initial_call=True,
)
_in_browser("copyLink", Input("copy-link", "n_clicks"), prevent_initial_call=True)
_in_browser(
    "downloadCsv",
    Output("download", "data"),
    Input("download-csv", "n_clicks"),
    prevent_initial_call=True,
)
