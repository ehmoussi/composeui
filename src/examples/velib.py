# /// script
# requires-python = ">=3.9"
# dependencies = ["composeui[web]>=0.5", "typing-extensions>=4.12", "tzdata>=2025.2"]
#
# [tool.uv.sources.composeui]
# git = "https://github.com/ehmoussi/composeui.git"
# rev = "5a94d315fab9fed6c8be63badd6294fb2900c56c"
# ///
"""Watch the Vélib' bike-sharing stations of Paris live: bikes, empty and full stations.

Run ``uv run velib.py`` for the web. For Qt and Textual, run
``uv run --with "composeui[pyside6]" velib.py --backend qt`` or
``uv run --with "composeui[tui]" velib.py --backend textual`` (no map on Textual).

One service reads the feed every minute for every session. The app keeps its last 1,440 readings
in memory, a day or two, its own history: the feed gives only the present. An empty or full
station raises an alarm, which becomes critical after 15 minutes and waits for the user's
acknowledgement.

Data from Vélib' Métropole, under the Open Database License (ODbL)
(https://www.velib-metropole.fr/donnees-open-data-gbfs-du-service-velib-metropole).
"""

from __future__ import annotations

import enum
import gzip
import json
import math
from array import array
from datetime import datetime, timedelta, timezone
from typing import TYPE_CHECKING, Any, Optional
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import attrs
from typing_extensions import assert_never, override

from composeui.core.application import run
from composeui.core.dashboard import DashboardView
from composeui.core.services import ServiceContext, service
from composeui.core.view import (
    AnySeries,
    Axis,
    Better,
    CellStyle,
    CellWidget,
    ChartView,
    Column,
    HorizontalView,
    LabelView,
    ListSource,
    MapPoint,
    MapView,
    MetricView,
    RecordTableView,
    Scale,
    SelectionMode,
    Series,
    SourceTableView,
    TabPage,
    TabView,
    Tone,
    child,
    define_view,
)

if TYPE_CHECKING:
    from collections.abc import Iterator, Sequence

    from starlette.applications import Starlette

    from composeui.core.jobs import Job

FEED = "https://velib-metropole-opendata.smovengo.cloud/opendata/Velib_Metropole/"
READ_EVERY = 60.0  # seconds between two reads of the feed, for every session
WATCH_EVERY = 15.0  # seconds between two looks of a session at the service
CRITICAL_AFTER = timedelta(minutes=15)  # an alarm older than this is critical
HISTORY = 24 * 60  # readings kept: a day, as the feed changes every minute or two
try:
    PARIS = ZoneInfo("Europe/Paris")
except ZoneInfoNotFoundError:  # Windows has no time zones of its own: tzdata brings them
    msg = "The app shows the time of Paris, and needs the time zones: run `pip install tzdata`."
    raise SystemExit(msg) from None
STATE_COLUMN, ACKNOWLEDGE_COLUMN = 3, 4  # in the alarms table


@attrs.frozen
class Station:
    code: str
    name: str
    latitude: float
    longitude: float
    mechanical: int
    ebike: int
    docks: int
    is_renting: bool

    @property
    def bikes(self) -> int:
        return self.mechanical + self.ebike


@attrs.frozen
class Reading:
    time: datetime  # in UTC: Paris's time goes back an hour in autumn
    stations: tuple[Station, ...]


def read_json(name: str) -> Any:
    request = Request(  # noqa: S310 (fixed HTTPS URL)
        FEED + name, headers={"User-Agent": "composeui-example", "Accept-Encoding": "gzip"}
    )
    with urlopen(request, timeout=30) as response:  # noqa: S310 (fixed HTTPS URL)
        body = response.read()
        if response.headers.get("Content-Encoding") == "gzip":
            body = gzip.decompress(body)
    return json.loads(body)


def read_feed(job: Job[Reading]) -> Reading:  # in its thread
    job.raise_if_canceled()  # the app stopped before the thread started: no request
    # The places change rarely, but reading them again keeps this short: 60 kB a minute.
    places = {
        place["stationCode"]: place
        for place in read_json("station_information.json")["data"]["stations"]
    }
    job.raise_if_canceled()  # the app stops: no second request
    status = read_json("station_status.json")
    try:
        return _reading(places, status)
    except (KeyError, TypeError, AttributeError) as error:
        # a failed read, shown to the user, that the next one can mend: not a bug of the app
        msg = f"The feed's data isn't as expected ({type(error).__name__}: {error})"
        raise ValueError(msg) from error


def _reading(places: dict[str, Any], status: Any) -> Reading:
    stations = []
    for state in status["data"]["stations"]:
        place = places.get(state["stationCode"])
        if place is None:  # not described yet
            continue
        # e.g. [{"mechanical": 9}, {"ebike": 15}]
        bikes = {
            kind: count
            for kinds in state["num_bikes_available_types"]
            for kind, count in kinds.items()
        }
        stations.append(
            Station(
                state["stationCode"],
                place["name"],
                place["lat"],
                place["lon"],
                bikes.get("mechanical", 0),
                bikes.get("ebike", 0),
                state["num_docks_available"],
                state["is_renting"] == 1,
            )
        )
    return Reading(
        datetime.fromtimestamp(status["lastUpdatedOther"], timezone.utc), tuple(stations)
    )


class AlarmKind(enum.Enum):
    EMPTY = "Empty"
    FULL = "Full"


class AlarmState(enum.Enum):
    WARNING = "Warning"
    CRITICAL = "Critical"
    NORMAL = "Normal"  # back to normal after it was critical, until the user acknowledges it


@attrs.frozen
class Alarm:
    code: str
    station: str
    kind: AlarmKind
    since: datetime
    state: AlarmState
    acknowledged: bool = False


def alarm_kind(station: Station) -> Optional[AlarmKind]:
    if not station.is_renting:  # closed for works: not an alarm
        return None
    if station.bikes == 0:
        return AlarmKind.EMPTY
    if station.docks == 0:
        return AlarmKind.FULL
    return None


@attrs.frozen
class Totals:
    time: datetime
    bikes: int
    empty: int
    full: int


@attrs.frozen
class Situation:
    """What the sessions show: one object for all, which nobody changes."""

    version: int = 0
    reading: Optional[Reading] = None
    alarms: tuple[Alarm, ...] = ()
    totals: tuple[Totals, ...] = ()
    error: str = ""  # the last read's failure, until a read succeeds


@attrs.frozen
class History:
    times: tuple[datetime, ...]
    bikes: list[tuple[str, array[int]]]  # the name of each station and its bikes, -1 if unknown


class Supervision:
    """The readings, their history and the alarms, on the thread of the service only."""

    def __init__(self) -> None:
        self.situation = Situation()
        self._alarms: dict[str, Alarm] = {}
        self._totals: list[Totals] = []
        self._times: list[datetime] = []
        self._bikes: dict[str, array[int]] = {}  # per station, -1 where a reading missed it
        self._names: dict[str, str] = {}

    def latest(self) -> Situation:
        return self.situation

    def add(self, reading: Reading) -> None:
        last = self.situation.reading
        if last is not None and reading.time <= last.time:  # the feed hasn't changed since
            if self.situation.error:  # but it can be read again
                self._publish(error="")
            return
        self._raise_alarms(reading)
        self._record(reading)
        self._publish(reading=reading, error="")

    def fail(self, error: Exception) -> None:
        text = str(error) or type(error).__name__
        if text != self.situation.error:  # else nothing to show again
            self._publish(error=text)

    def acknowledge(self, code: str, since: datetime) -> Situation:
        alarm = self._alarms.get(code)
        # A click on an alarm that has since ended or started again acknowledges nothing.
        if alarm is not None and alarm.since == since and waits_for_user(alarm):
            if alarm.state is AlarmState.NORMAL:
                del self._alarms[code]
            else:
                self._alarms[code] = attrs.evolve(alarm, acknowledged=True)
            self._publish()
        return self.situation

    def history_of(self, codes: Sequence[str]) -> History:
        """Copy the history of `codes`: the session's job makes its chart, not this thread."""
        return History(
            tuple(self._times),
            [
                (self._names[code], self._bikes[code][:])
                for code in codes
                if code in self._bikes  # not one of a session restored after the app restarted
            ],
        )

    def _raise_alarms(self, reading: Reading) -> None:
        alarms = {}
        for station in reading.stations:
            kind = alarm_kind(station)
            alarm = self._alarms.pop(station.code, None)
            if kind is None:
                if alarm is not None and waits_for_user(alarm):
                    alarms[station.code] = attrs.evolve(alarm, state=AlarmState.NORMAL)
            elif alarm is None or alarm.kind is not kind or alarm.state is AlarmState.NORMAL:
                # a new alarm, critical at once if the station's last one still waits
                waits = alarm is not None and waits_for_user(alarm)
                state = AlarmState.CRITICAL if waits else AlarmState.WARNING
                alarms[station.code] = Alarm(station.code, station.name, kind, reading.time, state)
            else:
                late = reading.time - alarm.since >= CRITICAL_AFTER
                state = AlarmState.CRITICAL if late else AlarmState.WARNING
                alarms[station.code] = attrs.evolve(alarm, state=state)
        # the stations that the reading missed: back to normal, as for a closed one
        for code, alarm in self._alarms.items():
            if waits_for_user(alarm):
                alarms[code] = attrs.evolve(alarm, state=AlarmState.NORMAL)
        self._alarms = alarms

    def _record(self, reading: Reading) -> None:
        renting = [station for station in reading.stations if station.is_renting]
        self._totals.append(
            Totals(
                reading.time,
                sum(station.bikes for station in renting),
                sum(alarm_kind(station) is AlarmKind.EMPTY for station in renting),
                sum(alarm_kind(station) is AlarmKind.FULL for station in renting),
            )
        )
        self._times.append(reading.time)
        for station in reading.stations:
            counts = self._bikes.get(station.code)
            if counts is None:  # a new station: unknown before
                counts = self._bikes[station.code] = array("h", [-1] * (len(self._times) - 1))
            counts.append(station.bikes)
            self._names[station.code] = station.name
        for counts in self._bikes.values():
            if len(counts) < len(self._times):
                counts.append(-1)
        if len(self._times) > HISTORY:
            del self._totals[0], self._times[0]
            for counts in self._bikes.values():
                del counts[0]

    def _publish(self, **changes: Any) -> None:
        self.situation = attrs.evolve(
            self.situation,
            version=self.situation.version + 1,
            alarms=tuple(sorted(self._alarms.values(), key=_alarm_order)),
            totals=tuple(self._totals),
            **changes,
        )


def waits_for_user(alarm: Alarm) -> bool:
    """Tell whether an alarm waits for the user's acknowledgement: one that is or was critical.

    A warning, which ends on its own, needs none.
    """
    return not alarm.acknowledged and alarm.state is not AlarmState.WARNING


def _alarm_order(alarm: Alarm) -> tuple[bool, int, datetime]:
    order = [AlarmState.CRITICAL, AlarmState.WARNING, AlarmState.NORMAL]
    return alarm.acknowledged, order.index(alarm.state), alarm.since


@service
def velib(context: ServiceContext) -> Iterator[Supervision]:
    supervision = Supervision()
    reader = context.jobs.task(read_feed, every=READ_EVERY)
    reader.finished.connect(supervision.add)
    reader.failed.connect(supervision.fail)
    reader.start()
    yield supervision


def watch(job: Job[Situation]) -> Situation:  # in its thread
    return velib.call(job, Supervision.latest)


def acknowledge(job: Job[Situation], code: str, since: datetime) -> Situation:
    return velib.call(job, lambda supervision: supervision.acknowledge(code, since))


def follow(job: Job[list[AnySeries]], codes: Sequence[str]) -> list[AnySeries]:
    history = velib.call(job, lambda supervision: supervision.history_of(codes))
    times = [_as_shown(time) for time in history.times]
    return [
        Series.line(name, times, [math.nan if count < 0 else count for count in counts])
        for name, counts in history.bikes
    ]


def _as_shown(time: datetime) -> datetime:
    """Give `time` in Paris, without its zone: a chart shows it as written."""
    return time.astimezone(PARIS).replace(tzinfo=None)


@define_view
class Metrics(HorizontalView):
    bikes: MetricView = child(MetricView, label="Bikes available")
    # fewer empty or full stations is better: a rise shows red
    empty: MetricView = child(MetricView, label="Empty stations", better=Better.LOWER)
    full: MetricView = child(MetricView, label="Full stations", better=Better.LOWER)


def _time_text(time: datetime) -> str:
    return f"{_as_shown(time):%H:%M}"


def _acknowledged_text(acknowledged: bool) -> str:
    return "Acknowledged" if acknowledged else ""


@define_view
class Overview(HorizontalView):
    places: MapView = child(MapView, title="Empty and full stations", height=240)
    city: ChartView = child(
        ChartView,
        title="Bikes available in Paris",
        x=Axis("Time (Paris)", scale=Scale.TIME),
        y=Axis("Bikes"),
        height=240,
    )


@define_view
class AlarmsTab(TabPage):
    # a long list of alarms scrolls in its table, not the page
    table: RecordTableView[Alarm] = child(
        RecordTableView[Alarm],
        max_height=400,
        columns=[
            Column("station", "Station"),
            Column("kind", "Alarm"),
            Column("since", "Since", text=_time_text),
            Column("state", "State"),
            Column(
                "acknowledged",
                "",
                text=_acknowledged_text,
                widget=CellWidget.button("Acknowledge"),
            ),
        ],
    )


@define_view
class Stations(HorizontalView):
    # about 1,500 stations: they scroll in the table, beside the chart of those selected
    table: SourceTableView = child(
        SourceTableView, selection_mode=SelectionMode.MULTIPLE, max_height=400
    )
    followed: ChartView = child(
        ChartView,
        title="Bikes at the stations selected",
        x=Axis("Time (Paris)", scale=Scale.TIME),
        y=Axis("Bikes"),
        height=240,
    )


@define_view
class StationsTab(TabPage):
    # side by side: the window's height left under the overview is too short for both
    row: Stations = child(Stations)


@define_view
class Tabs(TabView):
    alarms: AlarmsTab = child(AlarmsTab, title="Alarms")
    stations: StationsTab = child(StationsTab, title="Stations")


@define_view
class VelibView(DashboardView):
    app_title = "Vélib' live"

    status: LabelView = child(LabelView, text="Waiting for the first reading...")
    metrics: Metrics = child(Metrics)
    overview: Overview = child(Overview)
    tabs: Tabs = child(Tabs)
    credit: LabelView = child(
        LabelView, text="Data: Vélib' Métropole, under the Open Database License (ODbL)"
    )

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self._version = -1
        self._source = ListSource(
            Station,
            {
                "name": "Station",
                "mechanical": "Mechanical",
                "ebike": "E-bikes",
                "docks": "Free docks",
            },
            id_field="code",
        )
        self.tabs.stations.row.table.source = self._source
        self.watcher = self.jobs.task(watch, every=WATCH_EVERY)
        self.watcher.finished.connect(self.show)
        self.follower = self.jobs.task(follow)
        self.follower.finished.connect(self._show_followed)
        self.tabs.alarms.table.cell_clicked.connect(self._acknowledge)
        self.tabs.stations.row.table.selection_changed.connect(self._follow)
        # also when a web session comes back from the disk
        self.loaded.connect(self._start_watching)

    def _start_watching(self) -> None:
        self.watcher.start()

    def show(self, situation: Situation) -> None:
        # an older answer, e.g. a look at the service before an acknowledgement's own answer
        if situation.version <= self._version:
            return
        self._version = situation.version
        reading = situation.reading
        if reading is None:
            self.status.text = f"The feed can't be read: {situation.error}"
            return
        self.status.text = f"Stations at {_time_text(reading.time)}" + (
            f", the feed can't be read since: {situation.error}" if situation.error else ""
        )
        self._show_totals(situation.totals)
        places = {station.code: station for station in reading.stations}
        self.overview.places.points = [
            MapPoint(latitude=places[alarm.code].latitude, longitude=places[alarm.code].longitude)
            for alarm in situation.alarms
            if alarm.state is not AlarmState.NORMAL
        ]
        waiting = sum(waits_for_user(alarm) for alarm in situation.alarms)
        self.tabs.alarms.badge = str(waiting) if waiting > 0 else ""
        alarms = self.tabs.alarms.table
        alarms.records = list(situation.alarms)
        alarms.cell_styles = {
            cell: style
            for row, alarm in enumerate(situation.alarms)
            for cell, style in [
                ((row, STATE_COLUMN), CellStyle(badge=_tone(alarm.state))),
                ((row, ACKNOWLEDGE_COLUMN), CellStyle(is_enabled=waits_for_user(alarm))),
            ]
        }
        self._source.records = reading.stations
        self._follow()

    def _show_totals(self, totals: Sequence[Totals]) -> None:
        last = totals[-1]
        before = totals[-2] if len(totals) > 1 else None
        for metric, now, then in [
            (self.metrics.bikes, last.bikes, before.bikes if before else 0),
            (self.metrics.empty, last.empty, before.empty if before else 0),
            (self.metrics.full, last.full, before.full if before else 0),
        ]:
            metric.value = f"{now:,}"
            metric.delta = None if before is None else now - then
            metric.delta_text = "" if before is None else f"since {_time_text(before.time)}"
        times = [_as_shown(total.time) for total in totals]
        self.overview.city.series = [Series.line("Bikes", times, [total.bikes for total in totals])]

    def _acknowledge(self, row: int, column: int) -> None:
        # the only column with a button
        alarm = self.tabs.alarms.table.records[row]
        job = self.jobs.start(acknowledge, alarm.code, alarm.since)
        job.finished.connect(self.show)

    def _follow(self, _codes: object = None) -> None:
        self.follower.start_latest(list(self.tabs.stations.row.table.selected_ids))

    def _show_followed(self, series: list[AnySeries]) -> None:
        self.tabs.stations.row.followed.series = series


def _tone(state: AlarmState) -> Tone:
    if state is AlarmState.CRITICAL:
        return Tone.ERROR
    if state is AlarmState.WARNING:
        return Tone.WARNING
    if state is AlarmState.NORMAL:
        return Tone.SUCCESS
    assert_never(state)


def create_app() -> Starlette:
    """Build the app on the web alone, for a server.

    Run it with ``uvicorn examples.velib:create_app --factory``.
    """
    # here: Qt and Textual don't need the web's dependencies
    from composeui.webcore.webapplication import WebApplication  # noqa: PLC0415

    return WebApplication(build_main_view=VelibView, services=[velib]).create_starlette_app()


def main() -> None:
    run(VelibView, services=[velib])


if __name__ == "__main__":
    main()
