"""Apps whose addresses hold what their views show (`address_views`)."""

from __future__ import annotations

import datetime
from typing import TYPE_CHECKING, Any, Optional

import attrs
from typing_extensions import override

from composeui.core.reactivity import reactive
from composeui.core.view import (
    CheckBoxView,
    Column,
    ComboBoxView,
    DateInputView,
    DateRangeInputView,
    FloatInputView,
    FloatRangeSliderView,
    InputView,
    IntInputView,
    LabelView,
    LinkView,
    ListSource,
    MainView,
    MultiComboBoxView,
    PageView,
    RangeSliderView,
    RecordTableView,
    Router,
    SliderView,
    SourceTableView,
    TableView,
    TabPage,
    TabView,
    View,
    child,
    define_view,
)

if TYPE_CHECKING:
    from collections.abc import Mapping

KINDS = {"All": "all", "Volcano": "volcano", "Tectonic": "tectonic"}


@attrs.frozen
class Quake:
    """A row of the tables, with two fields that have a setting's name."""

    depth: float
    sort: str
    search: str = "x"


QUAKES = [Quake(5.0, "a"), Quake(70.0, "b"), Quake(200.0, "a")]


def quakes_source() -> ListSource[Quake]:
    return ListSource(Quake, {"depth": "Depth", "sort": "Sort", "search": "Search"}, QUAKES)


@define_view
class QuakeTable(RecordTableView[Quake]):
    columns: list[Column] = attrs.field(
        factory=lambda: [
            Column("depth", "Depth", sortable=True, filterable=True),
            Column("sort", "Sort", sortable=True, filterable=True),
            Column("search", "Search", sortable=True, filterable=True),
        ]
    )


@define_view
class FirstTab(TabPage):
    text: LabelView = child(LabelView, text="First")


@define_view
class SecondTab(TabPage):
    text: LabelView = child(LabelView, text="Second")


@define_view
class Tabs(TabView):
    first: FirstTab = child(FirstTab, title="First")
    second: SecondTab = child(SecondTab, title="Second")
    third: SecondTab = child(SecondTab, title="Third", is_enabled=False)
    fourth: SecondTab = child(SecondTab, title="Fourth", is_visible=False)


@define_view
class EveryAddressedMainView(MainView):
    """A view of each kind that an address takes, in an app without pages."""

    kind: ComboBoxView[str] = child(ComboBoxView[str], values=dict(KINDS), value="all")
    kinds: MultiComboBoxView[str] = child(
        MultiComboBoxView[str], values={"A, b": "a,b", "Star": "*", "None": "", "D": "d"}
    )
    place: InputView = child(InputView)
    number: IntInputView = child(IntInputView, value=3)
    ratio: FloatInputView = child(FloatInputView)
    day: DateInputView = child(DateInputView, value=datetime.date(2026, 1, 1))
    days: DateRangeInputView = child(DateRangeInputView)
    recent: CheckBoxView = child(CheckBoxView, is_checked=True)
    count: SliderView = child(SliderView, value=10)
    hours: RangeSliderView = child(RangeSliderView, minimum=0, maximum=23, value=(0, 23))
    depths: FloatRangeSliderView = child(FloatRangeSliderView)
    tabs: Tabs = child(Tabs)
    texts: TableView = child(
        TableView,
        headers=["Name", "Size"],
        rows=[["b", "1"], ["a", "2"]],
        sortable_columns=[0, 1],
        filterable_columns=[0, 1],
    )
    records: QuakeTable = child(QuakeTable, records=list(QUAKES))
    large: SourceTableView = child(SourceTableView, source=quakes_source())

    @override
    def address_views(self) -> Mapping[str, View]:
        return {
            "kind": self.kind,
            "kinds": self.kinds,
            "place": self.place,
            "number": self.number,
            "ratio": self.ratio,
            "day": self.day,
            "days": self.days,
            "recent": self.recent,
            "count": self.count,
            "hours": self.hours,
            "depths": self.depths,
            "tabs": self.tabs,
            "texts": self.texts,
            "records": self.records,
            "large": self.large,
        }


@define_view
class EventsPage(PageView):
    route = "events"
    page_title = "Events"

    kind: ComboBoxView[str] = child(ComboBoxView[str], values=dict(KINDS), value="all")
    place: InputView = child(InputView, placeholder="Place")

    @override
    def address_views(self) -> Mapping[str, View]:
        return {"kind": self.kind, "place": self.place}


@define_view
class HelpPage(PageView):
    route = "help"
    page_title = "Help"

    volcanoes: LinkView = child(
        LinkView, text="Volcanoes", route="events", query={"kind": "volcano", "run": "4"}
    )


@define_view
class EventPages(Router):
    events: EventsPage = child(EventsPage)
    help: HelpPage = child(HelpPage)


@define_view
class EventsMainView(MainView):
    """Two pages, the first with filters in its address, beside one of the main view's."""

    year: IntInputView = child(IntInputView, placeholder="Year")
    pages: EventPages = child(EventPages)

    @override
    def address_views(self) -> Mapping[str, View]:
        return {"year": self.year}


@define_view
class LateMainView(MainView):
    """Filters that the app fills once it started, as a job that loads their data does."""

    kind: ComboBoxView[str] = child(ComboBoxView[str])
    kinds: MultiComboBoxView[str] = child(MultiComboBoxView[str])
    depths: FloatRangeSliderView = child(FloatRangeSliderView)
    table: SourceTableView = child(SourceTableView)

    @override
    def address_views(self) -> Mapping[str, View]:
        return {
            "kind": self.kind,
            "kinds": self.kinds,
            "depths": self.depths,
            "table": self.table,
        }

    def fill(self, kinds: Optional[dict[str, Any]] = None) -> None:
        kinds = dict(KINDS) if kinds is None else kinds
        self.kind.values = kinds
        self.kinds.values = kinds
        self.depths.maximum = 700.0
        self.table.source = quakes_source()


@define_view
class CityMainView(MainView):
    """A country whose choice fills the cities, and chooses them all again."""

    country: ComboBoxView[str] = child(
        ComboBoxView[str], values={"France": "fr", "Italy": "it"}, value="it"
    )
    city: ComboBoxView[str] = child(
        ComboBoxView[str], values={"All": "all", "Paris": "paris"}, value="all"
    )

    @override
    def address_views(self) -> Mapping[str, View]:
        return {"country": self.country, "city": self.city}

    @reactive
    def fill_cities(self) -> None:
        names = ["paris", "lyon"] if self.country.value == "fr" else ["rome", "paris"]
        self.city.values = {"All": "all", **{name.title(): name for name in names}}
        self.city.value = "all"


@define_view
class CitiesPage(PageView):
    """The views of `CityMainView`, in a page."""

    route = "cities"

    country: ComboBoxView[str] = child(
        ComboBoxView[str], values={"France": "fr", "Italy": "it"}, value="it"
    )
    city: ComboBoxView[str] = child(
        ComboBoxView[str], values={"All": "all", "Paris": "paris"}, value="all"
    )

    @override
    def address_views(self) -> Mapping[str, View]:
        return {"country": self.country, "city": self.city}

    @reactive
    def fill_cities(self) -> None:
        names = ["paris", "lyon"] if self.country.value == "fr" else ["rome", "paris"]
        self.city.values = {"All": "all", **{name.title(): name for name in names}}
        self.city.value = "all"
