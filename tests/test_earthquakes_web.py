"""The earthquakes dashboard on the web: its sessions share one read, and export their rows."""

from __future__ import annotations

import contextlib
import io
import shutil
import time
from typing import TYPE_CHECKING, Any
from urllib.parse import parse_qs, urlsplit

import pytest
from typing_extensions import override

pytest.importorskip("polars")
pytest.importorskip("starlette")
import polars as pl
from starlette.testclient import TestClient

from composeui.webcore.webapplication import WebApplication
from examples.earthquakes import dashboard
from examples.earthquakes.dashboard import SAMPLE, EarthquakesDashboard
from tests.webcore.support import LOCAL_SERVER, _field_id, _page_tag, _widget_id

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path


@pytest.fixture(autouse=True)
def unread() -> Iterator[None]:
    """Read the sample again in the test, and again after it, in place of the shared one."""
    dashboard.read_sample.forget()
    yield
    dashboard.read_sample.forget()


class _DashboardApp(WebApplication[EarthquakesDashboard]):
    def __init__(self, views: list[EarthquakesDashboard]) -> None:
        super().__init__(build_main_view=EarthquakesDashboard)
        self._views = views

    @override
    def setup_session(self, main_view: EarthquakesDashboard) -> None:
        self._views.append(main_view)


def _client(app: Any) -> TestClient:
    return TestClient(app, base_url=LOCAL_SERVER, headers={"Sec-Fetch-Site": "same-origin"})


def _wait_for_the_sample(client: TestClient, page: EarthquakesDashboard) -> None:
    for _ in range(600):  # the page's poller: it brings the job's result to the views
        client.get("/_composeui/jobs")
        if page.loader.has_result:
            break
        time.sleep(0.05)
    else:
        msg = f"the sample did not load: {page.status.text}"
        raise AssertionError(msg)
    # the job's thread set the result under the session's lock, and its reactive methods may
    # still be filling the views: a request takes the lock once they're done
    client.get("/_composeui/jobs")


def test_a_user_unchecks_a_type_on_the_web_and_exports_the_rows_shown() -> None:
    views: list[EarthquakesDashboard] = []
    with _client(_DashboardApp(views).create_starlette_app()) as client:
        page_html = client.get("/").text
        (page,) = views
        _wait_for_the_sample(client, page)
        sample = pl.read_parquet(SAMPLE)
        assert page.metrics.count.value == f"{sample.height:,}"

        # a type's key is its text: a page posts it as it shows it
        client.post(
            f"/_composeui/widget/{_field_id(page.filters.event_types)}",
            data={"event": "toggle", "key": "earthquake"},  # unchecked: no "checked"
        )
        others = sample.filter(pl.col("Event type") != "earthquake")
        assert page.metrics.count.value == f"{others.height:,}"

        table_id = _widget_id(page.table.renderer)
        exported = client.get(
            f"/_composeui/widget/{table_id}/csv", params={"session": _page_tag(page_html)}
        )

    assert exported.status_code == 200
    assert "earthquakes.csv" in exported.headers["content-disposition"]
    rows = pl.read_csv(io.BytesIO(exported.content))
    assert sorted(rows.get_column("Place").to_list()) == sorted(others["Place"].to_list())


def test_an_address_opens_its_filters_and_its_sort_once_the_sample_is_there() -> None:
    query = "magnitude=6.0..&type=earthquake&table.sort=-Magnitude"
    views: list[EarthquakesDashboard] = []
    with _client(_DashboardApp(views).create_starlette_app()) as client:
        client.get(f"/?{query}")
        (page,) = views
        _wait_for_the_sample(client, page)

        strong = pl.read_parquet(SAMPLE).filter(
            pl.col("Magnitude") >= 6, pl.col("Event type") == "earthquake"
        )
        assert page.metrics.count.value == f"{strong.height:,}"
        assert (page.table.sort_column, page.table.sort_descending) == ("Magnitude", True)
        # the next choice keeps the rest in the address
        response = client.post(
            f"/_composeui/widget/{_field_id(page.filters.event_types)}",
            data={"event": "toggle", "key": "explosion", "checked": "on"},
        )
    address = response.headers["X-ComposeUI-Address"]
    assert parse_qs(urlsplit(address).query) == {
        "magnitude": ["6.0.."],
        "type": ["earthquake,explosion"],
        "table.sort": ["-Magnitude"],
    }


def test_four_web_sessions_read_the_sample_once_and_each_filters_its_own_rows(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # a copy of its own: a load that another test left running reads the sample, not this file
    sample = tmp_path / SAMPLE.name
    shutil.copyfile(SAMPLE, sample)
    monkeypatch.setattr(dashboard, "SAMPLE", sample)
    reads: list[object] = []
    read_parquet = pl.read_parquet

    def counted(source: Any) -> pl.DataFrame:
        if source == sample:
            reads.append(source)
        return read_parquet(source)

    monkeypatch.setattr(pl, "read_parquet", counted)
    views: list[EarthquakesDashboard] = []
    app = _DashboardApp(views).create_starlette_app()
    # a client per browser: each its own cookie, so its own session
    with contextlib.ExitStack() as stack:
        clients = [stack.enter_context(_client(app)) for _ in range(4)]
        for client in clients:
            client.get("/")
        for client, page in zip(clients, views):
            _wait_for_the_sample(client, page)

        assert len(views) == 4
        assert len(reads) == 1
        # a session's filter changes its rows only
        clients[0].post(
            f"/_composeui/widget/{_field_id(views[0].filters.event_types)}",
            data={"event": "toggle", "key": "earthquake"},
        )
        events = read_parquet(SAMPLE)
        others = events.filter(pl.col("Event type") != "earthquake")
        shown = [f"{others.height:,}"] + [f"{events.height:,}"] * 3
        assert [page.metrics.count.value for page in views] == shown
