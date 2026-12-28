"""The Vélib' dashboard: the feed read once for every session, its alarms and its history."""

from __future__ import annotations

import contextlib
import gzip
import json
import runpy
import threading
import time
import zoneinfo
from datetime import datetime, timedelta, timezone
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING, Any, Callable, Optional

import pytest

import composeui as cui
from composeui.core.application import Application
from composeui.core.services import running_services
from composeui.core.view import MainView, Tone
from examples import velib
from examples.velib import (
    ACKNOWLEDGE_COLUMN,
    STATE_COLUMN,
    AlarmKind,
    AlarmState,
    Reading,
    Station,
    Supervision,
    VelibView,
)

if TYPE_CHECKING:
    from collections.abc import Generator, Iterator

    from typing_extensions import Self

SAMPLE = Path(velib.__file__).with_name("velib-sample.json.gz")
OUTLINES = SAMPLE.with_name("velib-districts.json.gz")
START = datetime(2026, 12, 19, 7, tzinfo=timezone.utc)  # 08:00 in Paris


class Feed:
    """The recorded feed: a read gives the reading at `position`, or raises `error`."""

    def __init__(self) -> None:
        with gzip.open(SAMPLE, "rt", encoding="utf-8") as sample:
            recorded = json.load(sample)
        self.information: dict[str, Any] = recorded["station_information"]
        self.statuses: list[dict[str, Any]] = recorded["station_status"]
        with gzip.open(OUTLINES, "rt", encoding="utf-8") as outlines:
            self.districts: Any = json.load(outlines)
        self.position = 0
        self.error: Optional[Callable[[], Exception]] = None
        self.reads = 0
        self.districts_reads = 0
        self._lock = threading.Lock()  # the service's thread reads while the test changes

    def read_json(self, url: str) -> Any:
        with self._lock:
            if url == velib.DISTRICTS:
                self.districts_reads += 1
                return self.districts
            if self.error is not None:
                raise self.error()  # a new one at each read, as a real failure
            if url == velib.FEED + "station_information.json":
                return self.information
            self.reads += 1
            return self.statuses[self.position]

    def time(self, position: int) -> str:
        """Get the time of the reading at `position`, in Paris, as the dashboard shows it."""
        stamp = self.statuses[position]["lastUpdatedOther"]
        return f"{datetime.fromtimestamp(stamp, velib.PARIS):%H:%M}"

    def go_to(self, position: int) -> None:
        with self._lock:
            self.position = position

    def fail(self, error: Optional[Callable[[], Exception]]) -> None:
        with self._lock:
            self.error = error


def _refuse(*_args: object, **_kwargs: object) -> None:
    msg = "A test of the Vélib' example reads the network"
    raise AssertionError(msg)


@pytest.fixture(autouse=True, scope="module")
def _no_network() -> Iterator[None]:
    # for the whole module: a service's read can end after its test
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(velib, "urlopen", _refuse)
        yield


@pytest.fixture
def feed(monkeypatch: pytest.MonkeyPatch) -> Feed:
    """Serve the recorded feed, read again at once: the test says when it changes."""
    recorded = Feed()
    monkeypatch.setattr(velib, "read_json", recorded.read_json)
    monkeypatch.setattr(velib, "READ_EVERY", 0.01)
    monkeypatch.setattr(velib, "WATCH_EVERY", 0.01)
    return recorded


def station(code: str, bikes: int, docks: int, *, renting: bool = True) -> Station:
    return Station(code, f"Station {code}", 48.85, 2.35, bikes, 0, docks, renting)


def reading(minute: int, *stations: Station) -> Reading:
    return Reading(START + timedelta(minutes=minute), stations)


def alarms(supervision: Supervision) -> list[tuple[str, AlarmKind, AlarmState, int, bool]]:
    """Get each alarm's station, kind, state, minute it started, and whether it's acknowledged."""
    return [
        (
            alarm.code,
            alarm.kind,
            alarm.state,
            (alarm.since - START) // timedelta(minutes=1),
            alarm.acknowledged,
        )
        for alarm in supervision.situation.alarms
    ]


def test_without_the_time_zones_the_app_says_what_to_install(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def missing(key: str) -> zoneinfo.ZoneInfo:
        raise zoneinfo.ZoneInfoNotFoundError(key)

    monkeypatch.setattr(zoneinfo, "ZoneInfo", missing)  # as on Windows without tzdata
    with pytest.raises(SystemExit, match=r"pip install tzdata"):
        runpy.run_path(velib.__file__)


EMPTY, FULL = AlarmKind.EMPTY, AlarmKind.FULL
WARNING, CRITICAL, NORMAL = AlarmState.WARNING, AlarmState.CRITICAL, AlarmState.NORMAL


def test_an_empty_or_full_station_raises_an_alarm_that_turns_critical_after_15_minutes() -> None:
    supervision = Supervision()
    for minute in (0, 14, 15):
        supervision.add(
            reading(minute, station("A", 0, 20), station("B", 5, 0), station("C", 5, 5))
        )
        state = CRITICAL if minute == 15 else WARNING
        assert alarms(supervision) == [("A", EMPTY, state, 0, False), ("B", FULL, state, 0, False)]


def test_a_warning_whose_station_is_back_ends_on_its_own() -> None:
    supervision = Supervision()
    supervision.add(reading(0, station("A", 0, 20)))
    supervision.add(reading(14, station("A", 0, 20)))

    supervision.add(reading(15, station("A", 3, 17)))

    assert alarms(supervision) == []


def test_a_critical_alarm_whose_station_is_back_waits_for_its_acknowledgement() -> None:
    supervision = Supervision()
    supervision.add(reading(0, station("A", 0, 20)))
    supervision.add(reading(15, station("A", 0, 20)))
    supervision.add(reading(16, station("A", 3, 17)))
    assert alarms(supervision) == [("A", EMPTY, NORMAL, 0, False)]
    supervision.add(reading(17, station("A", 4, 16)))
    assert alarms(supervision) == [("A", EMPTY, NORMAL, 0, False)]

    supervision.acknowledge("A", START)

    assert alarms(supervision) == []


def test_a_warning_needs_no_acknowledgement() -> None:
    supervision = Supervision()
    supervision.add(reading(0, station("A", 0, 20)))
    version = supervision.situation.version

    supervision.acknowledge("A", START)

    assert alarms(supervision) == [("A", EMPTY, WARNING, 0, False)]
    assert supervision.situation.version == version


def test_an_acknowledged_alarm_stays_until_its_station_is_back() -> None:
    supervision = Supervision()
    supervision.add(reading(0, station("A", 0, 20)))
    supervision.add(reading(15, station("A", 0, 20)))
    supervision.acknowledge("A", START)
    assert alarms(supervision) == [("A", EMPTY, CRITICAL, 0, True)]
    supervision.add(reading(20, station("A", 0, 20)))
    assert alarms(supervision) == [("A", EMPTY, CRITICAL, 0, True)]

    supervision.add(reading(21, station("A", 1, 19)))

    assert alarms(supervision) == []


@pytest.mark.parametrize(
    ("again", "kind"),
    [(station("A", 0, 20), EMPTY), (station("A", 20, 0), FULL)],
    ids=["empty again", "full"],
)
def test_an_alarm_that_starts_again_before_its_acknowledgement_is_critical_at_once(
    again: Station, kind: AlarmKind
) -> None:
    supervision = Supervision()
    supervision.add(reading(0, station("A", 0, 20)))
    supervision.add(reading(15, station("A", 0, 20)))
    supervision.add(reading(16, station("A", 3, 17)))  # back: its alarm waits
    supervision.add(reading(17, again))
    # the alarm that waited is gone: the new one waits in its place, once its station is back
    assert alarms(supervision) == [("A", kind, CRITICAL, 17, False)]
    supervision.add(reading(18, station("A", 3, 17)))
    assert alarms(supervision) == [("A", kind, NORMAL, 17, False)]
    version = supervision.situation.version

    # a click on the row the page showed before: the alarm of minute 0
    supervision.acknowledge("A", START)

    assert alarms(supervision) == [("A", kind, NORMAL, 17, False)]
    assert supervision.situation.version == version


def test_an_acknowledged_empty_station_that_turns_full_raises_a_new_alarm() -> None:
    supervision = Supervision()
    supervision.add(reading(0, station("A", 0, 20)))
    supervision.add(reading(15, station("A", 0, 20)))
    supervision.acknowledge("A", START)

    supervision.add(reading(16, station("A", 20, 0)))

    assert alarms(supervision) == [("A", FULL, WARNING, 16, False)]


@pytest.mark.parametrize(
    ("first", "second"),
    [
        # 02:59 in summer time, then 02:00 in winter time: a minute later
        (datetime(2026, 10, 25, 0, 59, tzinfo=timezone.utc), timedelta(minutes=1)),
        # 01:59 in winter time, then 03:00 in summer time: a minute later
        (datetime(2026, 3, 29, 0, 59, tzinfo=timezone.utc), timedelta(minutes=1)),
    ],
    ids=["autumn", "spring"],
)
def test_a_change_of_the_clock_keeps_the_readings_and_the_age_of_the_alarms(
    first: datetime, second: timedelta
) -> None:
    supervision = Supervision()
    for moment in (first, first + second):
        supervision.add(Reading(moment, (station("A", 0, 20),)))

    assert len(supervision.situation.totals) == 2
    assert [alarm.state for alarm in supervision.situation.alarms] == [WARNING]


def test_a_read_after_a_failure_clears_the_error_even_with_the_same_stations() -> None:
    supervision = Supervision()
    supervision.add(reading(0, station("A", 3, 17)))
    supervision.fail(OSError("timed out"))
    assert supervision.situation.error == "timed out"
    version = supervision.situation.version
    supervision.fail(OSError("timed out"))  # the same failure, tried again
    assert supervision.situation.version == version

    supervision.add(reading(0, station("A", 3, 17)))

    assert supervision.situation.error == ""


@pytest.mark.parametrize(
    "stations",
    [tuple(station(code, 0, 20, renting=False) for code in "ABC"), ()],
    ids=["closed", "missing"],
)
def test_a_closed_or_missing_station_ends_its_alarm(stations: tuple[Station, ...]) -> None:
    supervision = Supervision()
    supervision.add(reading(0, station("A", 0, 20), station("B", 0, 20)))
    supervision.add(reading(15, station("A", 0, 20), station("B", 0, 20), station("C", 0, 20)))
    supervision.acknowledge("B", START)

    supervision.add(reading(16, *stations))

    # as for a station back to normal: only the critical alarm not acknowledged waits
    assert alarms(supervision) == [("A", EMPTY, NORMAL, 0, False)]


@pytest.mark.usefixtures("feed")  # the service that its chart asks reads the recording
def test_the_alarms_waiting_show_in_the_table_and_the_active_ones_on_the_map() -> None:
    supervision = Supervision()
    for minute in (0, 15):
        supervision.add(reading(minute, station("A", 0, 20), station("B", 20, 0)))
    supervision.add(reading(16, station("A", 3, 17), station("B", 20, 0), station("C", 0, 9)))
    view = VelibView()

    with running_services(velib.velib):
        view.show(supervision.situation)
        _end(view)  # its chart's job, which asks the service

    table = view.tabs.alarms.table
    states = [
        (alarm.code, table.cell_styles[row, STATE_COLUMN].badge)
        for row, alarm in enumerate(table.records)
    ]
    assert states == [("B", Tone.ERROR), ("C", Tone.WARNING), ("A", Tone.SUCCESS)]
    assert table.rows[2][STATE_COLUMN] == "Normal"
    # the user acknowledges the alarms that are or were critical, not a warning
    buttons = [table.cell_styles[row, ACKNOWLEDGE_COLUMN].is_enabled for row in range(3)]
    assert buttons == [True, False, True]
    assert view.tabs.alarms.badge == "2"
    assert len(view.overview.places.points) == 2


def test_a_reading_that_the_feed_gives_again_changes_nothing() -> None:
    supervision = Supervision()
    supervision.add(reading(0, station("A", 0, 20)))
    situation = supervision.situation

    supervision.add(reading(0, station("A", 5, 15)))

    assert supervision.situation is situation


def test_a_district_takes_its_share_of_empty_stations_without_those_closed() -> None:
    ring = [(2.3, 48.8), (2.4, 48.8), (2.4, 48.9)]
    outlines = [cui.MapArea(polygons=[[ring]], key=number) for number in (1, 16, 20)]
    stations = (
        station("1001", 0, 20, renting=False),
        station("16001", 0, 20),
        station("16002", 20, 0),
        station("16003", 5, 5),
        station("16107", 5, 5),
        station("20001", 3, 3),
        station("21016", 0, 20),  # in the suburbs
    )
    assert [each.district for each in stations] == [1, 16, 16, 16, 16, 20, None]
    supervision = Supervision()
    supervision.add(reading(0, *stations))
    assert list(supervision.situation.districts) == []

    supervision.draw_districts(outlines)  # their outlines come after the first reading

    assert [(area.value, area.text) for area in supervision.situation.districts] == [
        (None, "District 1: 0 of 0 stations empty"),
        (0.25, "District 16: 1 of 4 stations empty"),
        (0, "District 20: 0 of 1 stations empty"),
    ]
    supervision.add(reading(1, station("16001", 0, 20), station("16002", 0, 20)))
    assert [area.value for area in supervision.situation.districts] == [None, 1, None]

    supervision = Supervision()
    supervision.draw_districts(outlines)  # before the first reading, which then colors them
    assert list(supervision.situation.districts) == []
    supervision.add(reading(0, *stations))
    assert [area.value for area in supervision.situation.districts] == [None, 0.25, 0]


def test_the_history_keeps_the_last_readings_with_a_gap_where_a_station_was_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(velib, "HISTORY", 3)
    supervision = Supervision()
    supervision.add(reading(0, station("A", 1, 9)))
    supervision.add(reading(1, station("A", 2, 8), station("B", 7, 3)))
    supervision.add(reading(2, station("B", 8, 2)))
    supervision.add(
        reading(3, station("A", 4, 6), station("B", 9, 1), station("C", 5, 5, renting=False))
    )

    # a station that the service never read: one that a session kept from a previous run
    history = supervision.history_of(["A", "B", "unknown"])

    assert history.times == tuple(START + timedelta(minutes=minute) for minute in (1, 2, 3))
    assert [(name, list(bikes)) for name, bikes in history.bikes] == [
        ("Station A", [2, -1, 4]),
        ("Station B", [7, 8, 9]),
    ]
    # the bikes of a closed station can't be rented: not counted
    assert [total.bikes for total in supervision.situation.totals] == [9, 8, 13]


def test_a_reading_gives_each_station_its_bikes_by_kind_and_its_free_docks(feed: Feed) -> None:
    described = feed.information["data"]["stations"]
    feed.information = {"data": {"stations": described[1:]}}  # one station not described yet
    status = feed.statuses[0]["data"]["stations"][1]
    status["num_bikes_available_types"] = [{"ebike": 3}]  # no mechanical bike listed
    main_view = MainView()
    readings: list[Reading] = []
    main_view.jobs.start(velib.read_feed).finished.connect(readings.append)
    main_view.jobs.wait()

    (read,) = readings
    stations = {station.code: station for station in read.stations}
    assert described[0]["stationCode"] not in stations
    assert len(stations) == len(feed.statuses[0]["data"]["stations"]) - 1
    assert read.time.timestamp() == feed.statuses[0]["lastUpdatedOther"]
    assert read.time.utcoffset() == timedelta(0)  # in UTC: Paris's time goes back in autumn
    assert stations[status["stationCode"]] == Station(
        status["stationCode"],
        described[1]["name"],
        described[1]["lat"],
        described[1]["lon"],
        0,
        3,
        status["num_docks_available"],
        is_renting=status["is_renting"] == 1,
    )


def test_a_feed_with_unexpected_data_fails_its_read_and_says_why(feed: Feed) -> None:
    feed.statuses[0]["data"]["stations"][0]["num_bikes_available_types"] = None
    main_view = MainView()
    errors: list[Exception] = []
    main_view.jobs.start(velib.read_feed).failed.connect(errors.append)
    main_view.jobs.wait()

    # a failed read, which the repeating task tries again, not a bug that stops it
    (error,) = errors
    assert isinstance(error, ValueError)
    assert str(error).startswith("The feed's data isn't as expected (TypeError:")


class _Response:
    def __init__(self, body: bytes, encoding: Optional[str]) -> None:
        self._body = body
        self.headers = {} if encoding is None else {"Content-Encoding": encoding}

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_exception: object) -> None:
        pass

    def read(self) -> bytes:
        return self._body


@pytest.mark.parametrize("encoding", ["gzip", None])
def test_the_feed_is_asked_compressed_and_read_either_way(
    encoding: Optional[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    body = json.dumps({"ttl": 60}).encode()
    requests = []

    def answer(request: Any, timeout: float) -> _Response:
        requests.append((request.full_url, request.get_header("Accept-encoding"), timeout))
        return _Response(gzip.compress(body) if encoding else body, encoding)

    monkeypatch.setattr(velib, "urlopen", answer)

    assert velib.read_json("https://example.org/feed.json") == {"ttl": 60}
    assert requests == [("https://example.org/feed.json", "gzip", 30)]


def _end(view: VelibView) -> None:
    """Stop the jobs of `view`, and wait for their threads, before the services stop."""
    view.jobs.cancel()
    view.jobs.wait()


@contextlib.contextmanager
def _dashboard() -> Generator[VelibView, None, None]:
    with Application(build_main_view=VelibView, services=[velib.velib]) as app:
        view = app.main_view
        view.loaded.emit()  # as the app's start does
        yield view
        _end(view)


@pytest.fixture
def dashboard(feed: Feed) -> Iterator[VelibView]:  # noqa: ARG001 (the app reads the recorded feed)
    with _dashboard() as view:
        yield view


def _critical_reading(feed: Feed) -> int:
    """Find the first reading at least 15 minutes after the first: its alarms can be critical."""
    first = feed.statuses[0]["lastUpdatedOther"]
    return next(
        position
        for position, status in enumerate(feed.statuses)
        if status["lastUpdatedOther"] - first >= velib.CRITICAL_AFTER.total_seconds()
    )


def _wait_for(view: VelibView, text: str) -> None:
    view.jobs.wait(until=lambda: view.status.text == text)


def test_the_dashboard_shows_the_alarms_and_their_trend_at_each_reading(
    dashboard: VelibView, feed: Feed
) -> None:
    _wait_for(dashboard, f"Stations at {feed.time(0)}")
    assert dashboard.metrics.bikes.delta is None
    shown = dashboard.tabs.alarms.table.records
    active = [alarm for alarm in shown if alarm.state is not NORMAL]
    assert len(dashboard.overview.places.points) == len(active) > 0
    assert dashboard.tabs.stations.row.table.source is not None
    assert dashboard.tabs.stations.row.table.source.count() == len(
        feed.statuses[0]["data"]["stations"]
    )
    assert dashboard.tabs.alarms.table.cell_styles[0, STATE_COLUMN].badge is Tone.WARNING
    empty = dashboard.metrics.empty.value

    feed.go_to(1)
    _wait_for(dashboard, f"Stations at {feed.time(1)}")

    assert dashboard.metrics.bikes.delta_text == f"since {feed.time(0)}"
    empty_now = int(dashboard.metrics.empty.value.replace(",", ""))
    assert dashboard.metrics.empty.delta == empty_now - int(empty.replace(",", ""))
    assert len(dashboard.overview.city.series[0].y) == 2


def _shows_acknowledged(view: VelibView) -> bool:
    return any(alarm.acknowledged for alarm in view.tabs.alarms.table.records)


def test_an_alarm_acknowledged_in_one_session_shows_so_in_the_others(feed: Feed) -> None:
    with running_services(velib.velib):
        first, second = VelibView(), VelibView()
        try:
            for view in (first, second):
                view.loaded.emit()
                _wait_for(view, f"Stations at {feed.time(0)}")
            later = _critical_reading(feed)
            feed.go_to(later)
            for view in (first, second):
                _wait_for(view, f"Stations at {feed.time(later)}")
            alarm = first.tabs.alarms.table.records[0]
            assert alarm.state is CRITICAL

            first.tabs.alarms.table.click_cell(0, ACKNOWLEDGE_COLUMN)

            for view in (first, second):
                view.jobs.wait(until=partial(_shows_acknowledged, view))
                (acknowledged,) = [a for a in view.tabs.alarms.table.records if a.acknowledged]
                assert (acknowledged.code, acknowledged.since) == (alarm.code, alarm.since)
                row = view.tabs.alarms.table.records.index(acknowledged)
                assert view.tabs.alarms.table.rows[row][ACKNOWLEDGE_COLUMN] == "Acknowledged"
                assert not view.tabs.alarms.table.cell_styles[row, ACKNOWLEDGE_COLUMN].is_enabled
        finally:
            _end(first)
            _end(second)


@pytest.mark.usefixtures("feed")  # the service that its chart asks reads the recording
def test_an_older_answer_of_the_service_leaves_an_acknowledgement_shown() -> None:
    supervision = Supervision()
    supervision.add(reading(0, station("A", 0, 20)))
    supervision.add(reading(15, station("A", 0, 20)))
    before = supervision.situation
    after = supervision.acknowledge("A", START)
    view = VelibView()

    with running_services(velib.velib):
        view.show(after)
        # a look at the service from before the click, answered after it
        view.show(before)
        _end(view)  # its chart's job, which asks the service

    assert [alarm.acknowledged for alarm in view.tabs.alarms.table.records] == [True]
    assert view.tabs.alarms.badge == ""  # no alarm waits


def test_the_stations_selected_show_their_bikes_over_time(dashboard: VelibView, feed: Feed) -> None:
    _wait_for(dashboard, f"Stations at {feed.time(0)}")
    first, second = feed.statuses[0]["data"]["stations"][:2]
    codes = [first["stationCode"], second["stationCode"]]
    dashboard.tabs.stations.row.table.selected_ids = codes
    dashboard.tabs.stations.row.table.selection_changed.emit(codes)  # as the user's selection does
    dashboard.jobs.wait(until=lambda: len(dashboard.tabs.stations.row.followed.series) == 2)

    feed.go_to(1)

    dashboard.jobs.wait(until=lambda: len(dashboard.tabs.stations.row.followed.series[0].y) == 2)
    names = {place["stationCode"]: place["name"] for place in feed.information["data"]["stations"]}
    assert [series.name for series in dashboard.tabs.stations.row.followed.series] == [
        names[code] for code in codes
    ]
    # the chart holds a time without a zone as written (in Paris), in seconds since 1970 in UTC
    paris = datetime.fromtimestamp(feed.statuses[1]["lastUpdatedOther"], velib.PARIS)
    shown = paris.replace(tzinfo=timezone.utc).timestamp()
    assert dashboard.tabs.stations.row.followed.series[0].x[-1] == shown


def test_the_map_and_the_table_share_the_stations_selected(
    dashboard: VelibView, feed: Feed
) -> None:
    _wait_for(dashboard, f"Stations at {feed.time(0)}")
    places, stations = dashboard.overview.places, dashboard.tabs.stations.row
    place = places.points[0]
    assert isinstance(place, cui.MapMarker)
    stations.table.search = "no station has this name"

    places.click_at(place.latitude, place.longitude, place)

    assert list(stations.table.selected_ids) == [place.key]
    assert dashboard.tabs.current_index == 1
    stations.table.sort_descending = True  # a new order, as at each reading, deselects hidden rows
    assert places.selected_keys == [place.key]
    dashboard.jobs.wait(until=lambda: [s.name for s in stations.followed.series] == [place.text])

    other = next(code for code in _codes(feed) if code != place.key)
    stations.table.selected_ids = [other]
    stations.table.selection_changed.emit([other])  # as the user's selection does
    assert places.selected_keys == [other]


def test_a_click_on_a_district_shows_its_stations_alone(dashboard: VelibView, feed: Feed) -> None:
    places, stations = dashboard.overview.places, dashboard.tabs.stations.row
    dashboard.jobs.wait(until=lambda: places.areas != [])
    assert len(places.areas) == 20
    inside, outside = (
        next(code for code in _codes(feed) if code.startswith(district))
        for district in ("160", "180")
    )
    stations.table.search = "no station has this name"
    stations.table.selected_ids = [inside, outside]
    stations.table.selection_changed.emit([inside, outside])  # as the user's selection does

    places.click_at(48.852, 2.262, None)  # in the 16th, beside its stations

    source = stations.table.source
    assert source is not None
    expected = sum(int(code) // 1000 == 16 for code in _codes(feed))
    assert stations.table.count_text == f"{expected} of {source.count():,}"
    assert dashboard.tabs.current_index == 1
    assert list(stations.table.selected_ids) == [inside]
    assert places.selected_keys == [inside, 16]
    # the user can remove the filter
    assert "district" in stations.table.filterable_columns

    # a station of the district keeps the filter; the table shows one of another district again
    markers = [point for point in places.points if isinstance(point, cui.MapMarker)]
    for in_district in (True, False):
        place = next(each for each in markers if str(each.key).startswith("16") is in_district)
        places.click_at(place.latitude, place.longitude, place)
        assert stations.table.filters == ({"district": "16"} if in_district else {})
        assert place.key in stations.table.selected_ids
        assert (16 in places.selected_keys) is in_district

    # another district replaces it, and a second click shows every station again
    stations.table.selected_ids = []
    stations.table.selection_changed.emit([])  # as the user's selection does
    for latitude, longitude, district in ((48.852, 2.262, [16]), (48.892, 2.345, [18])):
        places.click_at(latitude, longitude, None)
        assert places.selected_keys == district
    places.click_at(48.892, 2.345, None)
    assert places.selected_keys == []
    assert stations.table.filters == {}

    places.click_at(48.892, 2.345, None)
    stations.table.filters = {}  # as the user does in the table's bar
    assert places.selected_keys == []


def test_the_districts_not_read_leave_the_stations_and_are_read_at_a_later_reading(
    feed: Feed,
) -> None:
    outlines, feed.districts = feed.districts, {"error": "maintenance"}
    with _dashboard() as dashboard:
        _wait_for(dashboard, f"Stations at {feed.time(0)}")
        assert dashboard.overview.places.points != []
        assert dashboard.overview.places.areas == []

        feed.districts = outlines
        feed.go_to(1)

        dashboard.jobs.wait(until=lambda: dashboard.overview.places.areas != [])
        reads = feed.districts_reads
        feed.go_to(2)
        _wait_for(dashboard, f"Stations at {feed.time(2)}")
        assert feed.districts_reads == reads  # once they are read


def _codes(feed: Feed) -> list[str]:
    return [station["stationCode"] for station in feed.statuses[0]["data"]["stations"]]


def test_a_failed_read_keeps_the_stations_shown_and_says_why(feed: Feed) -> None:
    feed.fail(lambda: OSError("timed out"))
    with _dashboard() as dashboard:
        _wait_for(dashboard, "The feed can't be read: timed out")
        feed.fail(None)
        _wait_for(dashboard, f"Stations at {feed.time(0)}")
        shown = (
            dashboard.metrics.bikes.value,
            dashboard.tabs.alarms.table.records,
            dashboard.tabs.stations.row.followed.series,
            dashboard.overview.places.points,
        )

        feed.fail(TimeoutError)
        _wait_for(
            dashboard, f"Stations at {feed.time(0)}, the feed can't be read since: TimeoutError"
        )

        assert shown == (
            dashboard.metrics.bikes.value,
            dashboard.tabs.alarms.table.records,
            dashboard.tabs.stations.row.followed.series,
            dashboard.overview.places.points,
        )
        feed.go_to(1)
        feed.fail(None)
        _wait_for(dashboard, f"Stations at {feed.time(1)}")


def test_one_read_of_the_feed_serves_every_web_session(
    feed: Feed, monkeypatch: pytest.MonkeyPatch
) -> None:
    testclient = pytest.importorskip("starlette.testclient")
    monkeypatch.setattr(velib, "READ_EVERY", 3600.0)  # the first read only
    app = velib.create_app()
    shown = f"Stations at {feed.time(0)}"
    # the services start with the first client's block; the second is another browser
    with testclient.TestClient(app, base_url="http://localhost") as first:
        second = testclient.TestClient(app, base_url="http://localhost")
        for browser in (first, second):
            page = browser.get("/").text
            deadline = time.monotonic() + 60
            # the page asks for the session's changes until its job shows the reading
            while shown not in page and time.monotonic() < deadline:
                page = browser.get("/_composeui/jobs").text
            assert shown in page

    assert feed.reads == 1
