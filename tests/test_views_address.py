"""Tests of the state of the views that an address holds (`address_views`), in the core."""

from __future__ import annotations

import datetime
import subprocess
import sys
from typing import TYPE_CHECKING, Any

import pytest
from typing_extensions import override

from composeui.core._views.address import MAX_ADDRESS_QUERY
from composeui.core.application import _add_reference_to_signals
from composeui.core.dashboard import column_filter, fill_filters
from composeui.core.dataframesource import DataFrameSource
from composeui.core.reactivity import batch, follow, reactive, start_reactions, untracked
from composeui.core.signal import SignalNoArgs
from composeui.core.view import (
    ButtonVariant,
    ComboBoxView,
    FilePathInputView,
    FloatRangeSliderView,
    InputView,
    MainView,
    MultiComboBoxView,
    PageView,
    PasswordInputView,
    Router,
    TableView,
    TextAreaView,
    TreeView,
    View,
    child,
    define_view,
)
from tests.addressed import (
    KINDS,
    CitiesPage,
    CityMainView,
    EventPages,
    EventsMainView,
    EventsPage,
    EveryAddressedMainView,
    LateMainView,
    quakes_source,
)
from tests.growth import growth

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping


def _query(main_view: MainView) -> dict[str, str]:
    return main_view._views_address().query()  # noqa: SLF001 (what the web backend writes)


def _open(main_view: MainView, query: Mapping[str, str]) -> None:
    main_view._views_address().open(query)  # noqa: SLF001 (what the web backend opens)


def _started(main_view: MainView, set_up: Callable[[], None] = lambda: None) -> None:
    """Have `main_view` started as an application does, `set_up` being the app's setup."""
    _add_reference_to_signals(main_view, None)
    set_up()
    main_view._mark_saved()  # noqa: SLF001 (the app's start)


def _shown(main_view: MainView, path: str) -> object:
    view, field = path.split(".")
    return getattr(getattr(main_view, view), field)


def _set(path: str, value: Any) -> Callable[[MainView], None]:
    names = path.split(".")

    def change(main_view: MainView) -> None:
        setattr(getattr(main_view, names[0]), names[1], value)

    return change


@pytest.mark.parametrize(
    ("path", "value", "query"),
    [
        ("kind.value", "volcano", {"kind": "volcano"}),
        ("kind.value", None, {"kind": ""}),
        ("kinds.selected", ["a,b", "*", ""], {"kinds": "a\\,b,\\*,\\e"}),
        ("kinds.selected", ["a,b", "*", "", "d"], {"kinds": "*"}),
        ("place.text", "Haïti & x=1", {"place": "Haïti & x=1"}),
        ("number.value", None, {"number": ""}),
        ("number.value", -12, {"number": "-12"}),
        ("ratio.value", 1e-05, {"ratio": "1e-05"}),
        ("day.value", datetime.date(2026, 12, 31), {"day": "2026-12-31"}),
        ("day.value", None, {"day": ""}),
        ("days.value", (datetime.date(2026, 1, 2), None), {"days": "2026-01-02.."}),
        ("recent.is_checked", False, {"recent": "0"}),
        ("count.value", 42, {"count": "42"}),
        ("hours.value", (0, 5), {"hours": "..5"}),
        ("hours.value", (3, 23), {"hours": "3.."}),
        ("depths.value", (0.2, 0.7), {"depths": "0.2..0.7"}),
        ("tabs.current_index", 1, {"tabs": "1"}),
        ("texts.search", "b", {"texts.search": "b"}),
        ("texts.sort_column", 1, {"texts.sort": "1"}),
        ("records.sort_column", 0, {"records.sort": "depth"}),
        ("records.filters", {0: ">10", 1: "a"}, {"records.depth": ">10", "records..sort": "a"}),
        ("large.sort_column", "sort", {"large.sort": "sort"}),
        ("large.filters", {"sort": "a"}, {"large..sort": "a"}),
        ("large.filters", {"search": "x"}, {"large..search": "x"}),
    ],
)
def test_an_address_holds_what_a_view_shows_and_another_app_opens_it(
    path: str, value: Any, query: dict[str, str]
) -> None:
    shared, opened = EveryAddressedMainView(), EveryAddressedMainView()
    for main_view in (shared, opened):
        _started(main_view)
    assert _query(shared) == {}  # as it starts

    _set(path, value)(shared)
    assert _query(shared) == query
    _open(opened, query)

    assert _shown(opened, path) == value
    assert _query(opened) == query


def test_a_table_s_descending_sort_is_in_the_address() -> None:
    shared, opened = EveryAddressedMainView(), EveryAddressedMainView()
    _started(shared)
    _started(opened)
    shared.large.sort_by("depth")
    shared.large.sort_by("depth")

    assert _query(shared) == {"large.sort": "-depth"}
    _open(opened, _query(shared))

    assert (opened.large.sort_column, opened.large.sort_descending) == ("depth", True)


@pytest.mark.parametrize(
    "query",
    [
        {"number": "x"},
        {"ratio": "nan"},
        {"day": "2026-13-01"},
        {"days": "2026-01-01"},
        {"days": "2026-02-01..2026-01-01"},
        {"recent": "yes"},
        {"count": "1.5"},
        {"depths": "inf.."},
        {"depths": "0.8..0.2"},
        {"place": "a" * (MAX_ADDRESS_QUERY + 1)},
        {"tabs": "9"},
        {"tabs": "2"},  # disabled
        {"tabs": "3"},  # hidden
        {"place": "two\nlines"},
        {"texts.sort": "7", "texts.7": "x", "texts.gone": "x"},
        {"records.depth": "not a number"},
        {"large.gone": "x", "large.sort": "gone"},
    ],
)
def test_a_view_ignores_a_text_that_it_never_takes(query: dict[str, str]) -> None:
    main_view, untouched = EveryAddressedMainView(), EveryAddressedMainView()
    _started(main_view)

    _open(main_view, query)

    assert main_view.state_data() == untouched.state_data()
    assert main_view.tabs.current_index == 0


def test_a_slider_shows_its_limit_for_a_number_past_it() -> None:
    main_view = EveryAddressedMainView()
    _started(main_view)
    _open(main_view, {"count": "9" * 400, "hours": "5..900"})  # too large for a float
    assert (main_view.count.value, main_view.hours.value) == (100, (5, 23))


def test_an_opened_address_sets_the_views_that_it_leaves_out_back_to_their_start() -> None:
    main_view = EveryAddressedMainView()
    _started(main_view)
    main_view.kind.value = "volcano"
    main_view.large.sort_column = "depth"
    main_view.place.text = "Haiti"

    _open(main_view, {})  # holds nothing of the views: they stay
    assert _query(main_view) == {"kind": "volcano", "large.sort": "depth", "place": "Haiti"}

    _open(main_view, {"place": "Etna"})
    assert _query(main_view) == {"place": "Etna"}


def test_an_address_too_long_holds_none_of_the_views() -> None:
    main_view = EveryAddressedMainView()
    _started(main_view)
    main_view.kind.value = "volcano"
    main_view.place.text = "a" * (MAX_ADDRESS_QUERY + 1)
    assert _query(main_view) == {}
    main_view.place.text = "é" * (MAX_ADDRESS_QUERY // 3)  # six letters each, once written
    assert _query(main_view) == {}
    main_view.place.text = "é"
    assert _query(main_view) == {"kind": "volcano", "place": "é"}


def _late(query: dict[str, str]) -> LateMainView:
    main_view = LateMainView()
    _started(main_view)
    start_reactions(main_view)
    _open(main_view, query)
    return main_view


def test_a_value_waits_for_the_choices_the_limits_or_the_columns() -> None:
    query = {"kind": "volcano", "kinds": "volcano", "depths": "50.0..", "table.sort": "-depth"}
    main_view = _late(query)
    assert main_view.kind.value is None
    assert _query(main_view) == query  # a reload, or a copy meanwhile, still asks for them

    main_view.fill()

    assert main_view.kind.value == "volcano"
    assert main_view.kinds.selected == ["volcano"]
    assert main_view.depths.value == (50.0, 700.0)
    assert (main_view.table.sort_column, main_view.table.sort_descending) == ("depth", True)
    assert _query(main_view) == query


def test_the_choice_that_the_user_makes_first_replaces_the_one_that_waits() -> None:
    main_view = _late({"kind": "volcano"})
    main_view.kind.values = {"All": "all", "Tectonic": "tectonic"}  # not the one asked yet
    main_view.kind.value = "tectonic"

    main_view.fill()

    assert main_view.kind.value == "tectonic"


@pytest.mark.parametrize(
    ("query", "fill", "shown"),
    [
        ({"kind": "volcano"}, _set("kind.values", dict(KINDS)), ("kind.value", "volcano")),
        ({"kinds": "volcano"}, _set("kinds.values", dict(KINDS)), ("kinds.selected", ["volcano"])),
        ({"depths": "50.0.."}, _set("depths.maximum", 700.0), ("depths.value", (50.0, 700.0))),
        (
            {"table.sort": "sort"},
            _set("table.source", quakes_source()),
            ("table.sort_column", "sort"),
        ),
    ],
)
def test_a_value_that_waits_alone_shows_with_its_own_view_s_change(
    query: dict[str, str], fill: Callable[[MainView], None], shown: tuple[str, Any]
) -> None:
    main_view = _late(query)
    fill(main_view)
    assert _shown(main_view, shown[0]) == shown[1]


def test_a_late_value_leaves_the_study_saved() -> None:
    main_view = _late({"table.sort": "-depth"})
    assert not main_view.has_unsaved_changes()
    main_view.table.source = quakes_source()  # the data: no part of the study
    assert main_view.table.sort_column == "depth"
    assert not main_view.has_unsaved_changes()


def test_a_second_address_waits_for_another_view_than_the_first() -> None:
    main_view = _late({"kind": "volcano"})
    main_view.kind.values = dict(KINDS)
    _open(main_view, {"depths": "50.0.."})
    main_view.depths.maximum = 700.0
    assert main_view.depths.value == (50.0, 700.0)


def test_a_view_left_out_whose_start_is_gone_keeps_its_choice() -> None:
    main_view = EveryAddressedMainView()
    _started(main_view)
    main_view.kind.values = {"Volcano": "volcano", "Tectonic": "tectonic"}
    main_view.kind.value = "volcano"
    _open(main_view, {"place": "Etna"})
    assert _query(main_view) == {"kind": "volcano", "place": "Etna"}  # what it shows


def test_a_search_typed_before_the_data_comes_stays() -> None:
    main_view = _late({"table.sort": "-depth"})
    main_view.table.search = "7"
    main_view.fill()
    assert main_view.table.search == "7"


def test_an_address_sorts_and_filters_only_the_columns_that_the_user_can() -> None:
    main_view = EveryAddressedMainView()
    main_view.texts.sortable_columns = [0]
    main_view.texts.filterable_columns = [0]
    _started(main_view)
    _open(main_view, {"texts.sort": "1", "texts.0": "a", "texts.1": "2"})
    assert main_view.texts.sort_column is None
    assert main_view.texts.filters == {0: "a"}


def test_the_choices_still_there_show_while_another_one_waits() -> None:
    main_view = _late({"kinds": "volcano,gone"})
    main_view.fill()
    assert main_view.kinds.selected == ["volcano"]
    main_view.fill({"Gone": "gone", "Volcano": "volcano"})
    assert main_view.kinds.selected == ["gone", "volcano"]  # in the order of the choices


def test_a_new_study_drops_what_waits() -> None:
    main_view = _late({"kind": "volcano"})
    main_view.reset_state()
    main_view.fill()
    assert main_view.kind.value is None

    main_view = _late({"kind": "volcano"})
    main_view.load_state_data(LateMainView().state_data())
    main_view.fill()
    assert main_view.kind.value is None


def test_a_choice_filled_late_starts_on_what_the_app_chooses_with_the_first_choices() -> None:
    main_view = _late({})
    with batch():
        main_view.fill()
        main_view.kind.value = "all"
        main_view.depths.value = (0.0, 700.0)
        main_view.kinds.selected = ["tectonic"]
    assert _query(main_view) == {}

    main_view.kind.value = "volcano"
    assert _query(main_view) == {"kind": "volcano"}
    _open(main_view, {"depths": "5.."})
    assert (main_view.kind.value, main_view.kinds.selected) == ("all", ["tectonic"])


def test_the_app_s_own_choice_replaces_the_one_that_waits() -> None:
    main_view = _late({"kinds": "volcano,gone", "depths": "50.0..900.0"})
    main_view.fill()
    main_view.kinds.selected = list(KINDS.values())  # e.g. a button that clears the filters
    main_view.depths.value = (0.0, 700.0)
    assert _query(main_view) == {"kinds": "*"}  # it started with none

    main_view.fill()  # as a job that repeats does
    main_view.depths.maximum = 1000.0

    assert main_view.kinds.selected == list(KINDS.values())
    assert main_view.depths.value == (0.0, 700.0)


def test_a_filter_that_all_the_first_data_fits_waits_for_the_rest() -> None:
    main_view = _late({"kinds": "volcano", "depths": "50.0..700.0"})
    main_view.fill({"Volcano": "volcano"})
    assert _query(main_view)["kinds"] == "volcano"

    with batch():  # as `fill_filters` does: a filter of all the choices takes the new ones
        main_view.fill()
        main_view.kinds.selected = list(KINDS.values())
        main_view.depths.maximum = 900.0
        main_view.depths.value = (50.0, 900.0)

    assert main_view.kinds.selected == ["volcano"]
    assert main_view.depths.value == (50.0, 700.0)


def test_a_range_from_the_lowest_of_the_first_data_waits_for_the_rest_too() -> None:
    main_view = _late({"depths": "0.0..50.0"})
    main_view.depths.maximum = 100.0
    assert _query(main_view) == {"depths": "0.0..50.0"}

    with batch():
        main_view.depths.minimum = -10.0
        main_view.depths.value = (-10.0, 50.0)

    assert main_view.depths.value == (0.0, 50.0)


@pytest.mark.parametrize("city", ["paris", "lyon"])
def test_a_choice_that_a_reactive_method_replaces_shows_again(city: str) -> None:
    main_view = CityMainView()
    _started(main_view)
    start_reactions(main_view)
    _open(main_view, {"country": "fr", "city": city})
    assert (main_view.country.value, main_view.city.value) == ("fr", city)
    assert _query(main_view) == {"country": "fr", "city": city}


def test_a_link_s_choice_that_a_reactive_method_replaces_shows_again() -> None:
    main_view = _CityPagesMainView()
    _started(main_view)
    start_reactions(main_view)
    cities = main_view.pages.cities
    cities.city.values = {"All": "all", "Paris": "paris"}
    main_view.pages.navigate("cities", {"country": "fr", "city": "paris"})
    assert (cities.country.value, cities.city.value) == ("fr", "paris")


def test_a_link_clicked_shows_again_what_a_reactive_method_replaces_after_the_click() -> None:
    main_view = _CityPagesMainView()
    _started(main_view)
    start_reactions(main_view)
    cities = main_view.pages.cities
    routes: list[str] = []
    main_view.pages.route_changed.connect(routes.append)
    clicked = SignalNoArgs()
    clicked.connect(lambda: main_view.pages.navigate("cities", {"country": "fr", "city": "paris"}))
    clicked.emit()  # runs the reactive methods once its callbacks ran, as a click does
    assert (cities.country.value, cities.city.value) == ("fr", "paris")
    assert routes == ["cities"]  # once: its callbacks saw these values

    with batch():  # the app's own choice, once the link shows, with other cities
        cities.city.values = {"All": "all", "Paris": "paris"}
        cities.city.value = "all"
    assert cities.city.value == "all"


def test_a_callback_that_completes_the_query_of_a_link_keeps_the_views_that_it_asked() -> None:
    main_view = _CityPagesMainView()
    _started(main_view)
    start_reactions(main_view)
    pages = main_view.pages
    pages.route_changed.connect(lambda: pages.navigate("cities", {"run": "1"}, replace=True))
    with batch():  # as in a click
        pages.navigate("cities", {"country": "fr", "city": "paris"})
    assert (pages.cities.country.value, pages.cities.city.value) == ("fr", "paris")
    assert pages.current_query == {"run": "1"}


def test_a_callback_of_the_user_s_choice_can_navigate_to_other_values() -> None:
    main_view = _CityPagesMainView()
    _started(main_view)
    start_reactions(main_view)
    cities = main_view.pages.cities
    cities.country.value_changed.connect(
        lambda value: main_view.pages.navigate("cities", {"country": value or "", "city": "paris"})
    )
    for country in ("fr", "it"):
        with batch():  # as a renderer does for the user's choice
            cities.country.value = country
            cities.country.value_changed.emit(country)
        assert (cities.country.value, cities.city.value) == (country, "paris")


def test_two_choices_that_clear_each_other_settle_with_one_of_them_missing() -> None:
    main_view = _OneOrOtherMainView()
    _started(main_view)
    start_reactions(main_view)
    _open(main_view, {"kinds": "volcano,gone", "causes": "man"})  # by hand: the app has one
    assert len(main_view.kinds.selected) + len(main_view.causes.selected) == 1


def test_an_address_shows_a_chain_of_choices_that_each_fill_the_next_one() -> None:
    main_view = _ChainMainView()
    _started(main_view)
    start_reactions(main_view)
    query = {"region": "2", "department": "2", "town": "2"}
    _open(main_view, query)
    assert _query(main_view) == query
    main_view.region.value = "1"
    assert _query(main_view) == {}


def test_a_choice_shown_shows_again_once_the_one_that_fills_it_comes() -> None:
    main_view = CityMainView()
    main_view.country.values = {}
    _started(main_view)
    start_reactions(main_view)
    _open(main_view, {"country": "fr", "city": "paris"})
    assert main_view.city.value == "paris"
    main_view.country.values = {"France": "fr", "Italy": "it"}  # from a job
    assert (main_view.country.value, main_view.city.value) == ("fr", "paris")


def test_the_user_s_choice_takes_the_others_back_from_an_address_that_still_waits() -> None:
    main_view = _CityAndKindMainView()
    _started(main_view)
    start_reactions(main_view)
    _open(main_view, {"country": "fr", "city": "paris", "kind": "gone"})
    with batch():  # as a renderer does for the user's choice
        main_view.country.value = "it"
        main_view.country.value_changed.emit("it")
    # Italy has a Paris in its list too, but the user left the address
    assert main_view.city.value == "all"
    assert _query(main_view) == {"kind": "gone"}


def test_an_address_opened_doesn_t_track_the_fields_of_an_app_without_reactive_methods() -> None:
    code = """
from collections.abc import Mapping

from composeui.core.reactivity import is_enabled
from composeui.core.view import InputView, MainView, View, child, define_view


@define_view
class PlaceMainView(MainView):
    place: InputView = child(InputView)

    def address_views(self) -> Mapping[str, View]:
        return {"place": self.place}


main_view = PlaceMainView()
main_view._views_address().open({"place": "Etna"})
assert main_view.place.text == "Etna"
assert not is_enabled()
"""
    subprocess.run([sys.executable, "-c", code], check=True)  # noqa: S603 (our own code)


@pytest.mark.parametrize(
    ("query", "selected"),
    [({"kinds": "quake,gone"}, ["quake", "volcano"]), ({"kinds": "gone"}, [])],
)
def test_the_user_s_choice_replaces_what_waits_though_it_changes_the_labels(
    query: dict[str, str], selected: list[str]
) -> None:
    main_view = _CountedMainView()
    _started(main_view)
    start_reactions(main_view)
    _open(main_view, query)

    for chosen in (["quake", "volcano"], selected):
        with batch():  # as a renderer does for the user's choice
            main_view.kinds.selected = chosen
            main_view.kinds.selected_changed.emit(chosen)
        assert main_view.kinds.selected == chosen


def test_filters_filled_outside_an_event_show_what_the_address_asked() -> None:
    polars = pytest.importorskip("polars")
    main_view = _FilteredMainView()
    _started(main_view)
    start_reactions(main_view)
    _open(main_view, {"kinds": "volcano", "depths": "50.0..100.0"})

    fill_filters(main_view, polars.DataFrame({"kind": ["quake", "volcano"], "depth": [5.0, 700.0]}))

    assert main_view.kinds.selected == ["volcano"]
    assert main_view.depths.value == (50.0, 100.0)


def test_a_choice_that_a_reactive_method_removes_waits_for_the_next_choices() -> None:
    main_view = CityMainView()
    _started(main_view)
    main_view.city.values = {"All": "all", "Nice": "nice"}
    start_reactions(main_view)  # fills the cities of Italy, without Nice
    main_view.city.values = {"All": "all", "Nice": "nice"}

    _open(main_view, {"country": "fr", "city": "nice"})
    assert main_view.city.value == "all"
    main_view.city.values = {"All": "all", "Nice": "nice"}

    assert main_view.city.value == "nice"


def test_the_last_of_two_addresses_that_wait_wins() -> None:
    main_view = _late({"kind": "volcano", "kinds": "volcano"})
    _open(main_view, {"kind": "tectonic"})
    main_view.fill()
    assert main_view.kind.value == "tectonic"
    assert main_view.kinds.selected == []  # left out of the second: its start

    main_view = _late({"kind": "volcano"})
    _open(main_view, {"depths": "50.0.."})  # leaves out the one that waits
    main_view.fill()
    assert main_view.kind.value is None


def test_a_sort_waits_for_the_columns_of_a_table() -> None:
    main_view = EveryAddressedMainView()
    main_view.texts.headers = []
    _started(main_view)
    _open(main_view, {"texts.sort": "-1"})
    assert main_view.texts.sort_column is None

    with batch():
        main_view.texts.headers = ["Name", "Size"]
        main_view.texts.sortable_columns = [0, 1]

    assert (main_view.texts.sort_column, main_view.texts.sort_descending) == (1, True)


def test_an_address_can_ask_for_no_choice_of_several() -> None:
    main_view = EveryAddressedMainView()
    main_view.kinds.selected = ["d"]
    _started(main_view)
    main_view.kinds.selected = []
    assert _query(main_view) == {"kinds": ""}
    main_view.kinds.selected = ["*"]
    _open(main_view, {"kinds": ""})
    assert main_view.kinds.selected == []


def test_a_value_that_waits_as_the_app_starts_still_shows_once_it_can() -> None:
    main_view = EventsMainView()
    kind = main_view.pages.events.kind
    kind.values = {}
    _started(main_view, lambda: main_view.pages.navigate("events", {"kind": "volcano"}))
    kind.values = dict(KINDS)
    assert kind.value == "volcano"


def test_a_range_that_waits_as_the_app_starts_is_not_its_start() -> None:
    main_view = _DepthPagesMainView()
    depths = main_view.pages.depth.depths
    _started(main_view, lambda: main_view.pages.navigate("depth", {"depths": "50.0..900.0"}))
    depths.maximum = 1000.0
    assert depths.value == (50.0, 900.0)
    main_view.pages.navigate("depth", {"kind": "volcano"})  # leaves the range out
    assert depths.value[0] == 0.0


def test_a_choice_no_longer_there_shows_the_start_rather_than_the_last_choice() -> None:
    main_view = EveryAddressedMainView()
    _started(main_view)
    main_view.kind.value = "volcano"
    _open(main_view, {"kind": "gone"})
    assert main_view.kind.value == "all"
    assert _query(main_view) == {"kind": "gone"}


def test_a_reactive_method_sees_a_link_s_views_with_their_page_and_query() -> None:
    main_view = _ReactiveMainView()
    _started(main_view)
    start_reactions(main_view)
    main_view.pages.navigate("help")
    routes: list[tuple[str, dict[str, str]]] = []

    def note() -> None:
        assert main_view.pages.events.kind.value is not None  # reads it: its input
        with untracked():
            routes.append((main_view.pages.current_route, dict(main_view.pages.current_query)))

    follow(main_view, "noted", note)
    routes.clear()
    main_view.pages.navigate("events", {"kind": "volcano", "run": "4"})
    assert routes == [("events", {"run": "4"})]


def test_a_number_or_an_enum_is_in_the_address_by_itself_not_its_position() -> None:
    main_view = EveryAddressedMainView()
    choice: Any = main_view.kind
    values: list[Any] = [None, 2020, 1.5, datetime.date(2026, 1, 2), ButtonVariant.PRIMARY, (1,)]
    choice.values = {str(value): value for value in values}
    choice.value = None
    assert _query(main_view) == {}  # as it starts
    keys = []
    for value in values[1:]:
        choice.value = value
        keys.append(_query(main_view)["kind"])
    assert keys == ["2020", "1.5", "2026-01-02", "PRIMARY", "5"]

    choice.values = {"2021": 2021, "2020": 2020}  # another order
    _open(main_view, {"kind": "2020"})
    assert choice.value == 2020


def test_an_address_sets_no_regular_expression_that_the_table_does_not_have() -> None:
    main_view = EveryAddressedMainView()
    _started(main_view)
    _open(main_view, {"texts.0": "/^(a+)+$/", "texts.1": "2"})
    assert main_view.texts.filters == {1: "2"}

    main_view.texts.filters = {0: "/a/"}  # the user's: a reload of the page keeps it
    _open(main_view, _query(main_view))
    assert main_view.texts.filters == {0: "/a/"}


def test_an_address_sets_back_the_regular_expression_that_the_app_started_with() -> None:
    main_view = EveryAddressedMainView()
    main_view.texts.filters = {0: "/a|b/"}
    _started(main_view)
    main_view.texts.filters = {0: "a"}
    _open(main_view, {"place": "Etna"})
    assert main_view.texts.filters == {0: "/a|b/"}


def test_a_link_of_the_app_sets_a_regular_expression() -> None:
    main_view = _TablePagesMainView()
    _started(main_view)
    main_view.pages.navigate("table", {"table.0": "/a/"})
    assert main_view.pages.table.table.filters == {0: "/a/"}


def test_the_address_of_a_choice_of_many_is_written_in_a_time_that_grows_with_them() -> None:
    def written(size: int) -> Callable[[], None]:
        main_view = EveryAddressedMainView()
        choice: Any = main_view.kinds
        choice.values = {str(number): number for number in range(size)}
        choice.selected = list(range(size // 2))
        _started(main_view)
        choice.selected = list(range(size // 2, size))

        def query() -> None:
            assert _query(main_view) == {}  # too long to hold

        return query

    assert growth(written, 2000) < 8


def test_what_the_app_sets_after_it_navigates_in_its_setup_is_the_start() -> None:
    main_view = EventsMainView()

    def set_up() -> None:
        main_view.pages.navigate("events")
        main_view.pages.events.place.text = "Paris"

    _started(main_view, set_up)
    assert _query(main_view) == {}
    main_view.pages.navigate("events", {"kind": "volcano"})
    assert main_view.pages.events.place.text == "Paris"


def _events() -> tuple[EventsMainView, list[str]]:
    main_view = EventsMainView()
    _started(main_view)
    shown: list[str] = []
    main_view.pages.route_changed.connect(shown.append)
    return main_view, shown


def test_a_link_sets_the_views_of_its_page_and_leaves_the_rest_to_the_app() -> None:
    main_view, shown = _events()
    main_view.year.value = 2020
    main_view.pages.events.place.text = "Etna"
    main_view.pages.navigate("help")

    main_view.pages.help.volcanoes.click()

    events = main_view.pages.events
    assert (events.kind.value, events.place.text) == ("volcano", "")
    assert main_view.pages.current_query == {"run": "4"}
    assert main_view.year.value == 2020  # beside the page: the link names none of its views
    assert shown == ["help", "events"]


def test_a_link_on_its_own_page_emits_route_changed_only_if_a_view_changes() -> None:
    main_view, shown = _events()
    main_view.pages.navigate("events", {"kind": "volcano"})
    assert shown == ["events"]
    main_view.pages.navigate("events", {"kind": "volcano"})
    assert shown == ["events"]
    main_view.pages.navigate("events")  # as a click on its entry: the views stay
    assert main_view.pages.events.kind.value == "volcano"


def test_the_address_holds_the_views_of_the_page_shown_and_of_the_main_view() -> None:
    main_view, _ = _events()
    main_view.year.value = 2020
    main_view.pages.events.kind.value = "volcano"
    assert _query(main_view) == {"year": "2020", "kind": "volcano"}
    main_view.pages.navigate("help")
    assert _query(main_view) == {"year": "2020"}


def test_route_changed_tells_that_a_value_that_waited_shows() -> None:
    main_view, _ = _events()
    events = main_view.pages.events
    events.kind.values = {}
    chosen: list[Any] = []

    def refresh() -> None:
        # a callback may fill the choices that the value waited for
        events.kind.values = dict(events.kind.values)
        chosen.append(events.kind.value)

    main_view.pages.route_changed.connect(refresh)
    main_view.pages.navigate("events", {"kind": "volcano"})
    assert chosen == [None]

    events.kind.values = {"Volcano": "volcano"}

    assert chosen == [None, "volcano"]


def test_a_value_that_waited_on_a_page_left_shows_without_route_changed() -> None:
    main_view, shown = _events()
    events = main_view.pages.events
    events.kind.values = {}
    main_view.pages.navigate("events", {"kind": "volcano"})
    main_view.pages.navigate("help")

    events.kind.values = {"Volcano": "volcano"}

    assert events.kind.value == "volcano"
    assert shown == ["events", "help"]


def test_a_reactive_method_runs_with_the_views_that_a_link_sets() -> None:
    main_view = _ReactiveMainView()
    _started(main_view)
    start_reactions(main_view)
    main_view.pages.navigate("events", {"kind": "volcano", "place": "Etna"})
    assert main_view.seen == [("all", ""), ("volcano", "Etna")]  # once for the two


@define_view
class _ReactiveMainView(EventsMainView):
    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.seen: list[tuple[Any, str]] = []

    @reactive
    def see(self) -> None:
        self.seen.append((self.pages.events.kind.value, self.pages.events.place.text))


@define_view
class _OneViewMainView(MainView):
    text: InputView = child(InputView)
    area: TextAreaView = child(TextAreaView)
    tree: TreeView = child(TreeView)
    path: FilePathInputView = child(FilePathInputView)
    token: PasswordInputView = child(PasswordInputView)
    pages: EventPages = child(EventPages)

    @override
    def address_views(self) -> Mapping[str, View]:
        return dict([self.addressed])

    addressed: Any = ("text", None)


@pytest.mark.parametrize(
    ("key", "name", "error", "message"),
    [
        ("tab", "text", ValueError, "isn't 'tab'"),
        ("a.b", "text", ValueError, "letters, digits"),
        ("place", "text", ValueError, "EventsPage.address_views has the key 'place'"),
        ("area", "area", TypeError, "gives TextAreaView for 'area'"),
        ("tree", "tree", TypeError, "gives TreeView"),
        ("path", "path", TypeError, "gives FilePathInputView"),
        ("token", "token", TypeError, "gives PasswordInputView"),
    ],
)
def test_address_views_refuses_a_key_or_a_view_that_no_address_takes(
    key: str, name: str, error: type[Exception], message: str
) -> None:
    main_view = _OneViewMainView()
    main_view.addressed = (key, getattr(main_view, name))
    with pytest.raises(error, match=message):
        main_view._mark_saved()  # noqa: SLF001 (the app's start)


@define_view
class _InnerPage(EventsPage):
    route = "inner"


@define_view
class _InnerPages(Router):
    inner: _InnerPage = child(_InnerPage)


@define_view
class _OuterPage(PageView):
    route = "outer"

    year: InputView = child(InputView)
    pages: _InnerPages = child(_InnerPages)

    @override
    def address_views(self) -> Mapping[str, View]:
        return {"year": self.year}


@define_view
class _OuterPages(Router):
    outer: _OuterPage = child(_OuterPage)


@define_view
class _NestedMainView(MainView):
    pages: _OuterPages = child(_OuterPages)


def test_the_address_of_a_page_inside_another_holds_the_views_of_both() -> None:
    main_view = _NestedMainView()
    _started(main_view)
    main_view.pages.navigate("outer/inner", {"year": "2020", "kind": "volcano"})
    assert main_view.pages.outer.year.text == "2020"
    assert main_view.pages.outer.pages.inner.kind.value == "volcano"
    assert _query(main_view) == {"year": "2020", "kind": "volcano"}


def test_a_table_sorts_by_a_column_whose_name_starts_with_a_sign() -> None:
    polars = pytest.importorskip("polars")
    main_view, opened = EveryAddressedMainView(), EveryAddressedMainView()
    for view in (main_view, opened):
        view.large.source = DataFrameSource(polars.DataFrame({"-depth": [5.0]}))
        view._views_address()  # noqa: SLF001 (the app's start)
    main_view.large.sort_column = "-depth"
    assert _query(main_view) == {"large.sort": "+-depth"}
    _open(opened, _query(main_view))
    assert (opened.large.sort_column, opened.large.sort_descending) == ("-depth", False)


@define_view
class _TablePage(PageView):
    route = "table"

    table: TableView = child(TableView, headers=["Name"], rows=[["a"]], filterable_columns=[0])

    @override
    def address_views(self) -> Mapping[str, View]:
        return {"table": self.table}


@define_view
class _TablePages(Router):
    table: _TablePage = child(_TablePage)


@define_view
class _TablePagesMainView(MainView):
    pages: _TablePages = child(_TablePages)


@define_view
class _CityPages(Router):
    cities: CitiesPage = child(CitiesPage)


@define_view
class _CityPagesMainView(MainView):
    pages: _CityPages = child(_CityPages)


@define_view
class _ChainMainView(MainView):
    """Three choices, each of which fills the next one and chooses its first."""

    region: ComboBoxView[str] = child(ComboBoxView[str], values={"1": "1", "2": "2"}, value="1")
    department: ComboBoxView[str] = child(ComboBoxView[str])
    town: ComboBoxView[str] = child(ComboBoxView[str])

    @override
    def address_views(self) -> Mapping[str, View]:
        return {"region": self.region, "department": self.department, "town": self.town}

    @reactive
    def fill_departments(self) -> None:
        self.department.values = {f"{self.region.value} {key}": key for key in ("1", "2")}
        self.department.value = "1"

    @reactive
    def fill_towns(self) -> None:
        self.town.values = {f"{self.department.value} {key}": key for key in ("1", "2")}
        self.town.value = "1"


@define_view
class _CityAndKindMainView(CityMainView):
    kind: ComboBoxView[str] = child(ComboBoxView[str], values=dict(KINDS), value="all")

    @override
    def address_views(self) -> Mapping[str, View]:
        return {**super().address_views(), "kind": self.kind}


@define_view
class _DepthPage(EventsPage):
    route = "depth"

    depths: FloatRangeSliderView = child(FloatRangeSliderView, maximum=100.0, value=(0.0, 100.0))

    @override
    def address_views(self) -> Mapping[str, View]:
        return {"kind": self.kind, "depths": self.depths}


@define_view
class _DepthPages(Router):
    depth: _DepthPage = child(_DepthPage)


@define_view
class _DepthPagesMainView(MainView):
    pages: _DepthPages = child(_DepthPages)


@define_view
class _OneOrOtherMainView(MainView):
    """Two filters: a choice in one clears the other."""

    kinds: MultiComboBoxView[str] = child(MultiComboBoxView[str], values=dict(KINDS))
    causes: MultiComboBoxView[str] = child(MultiComboBoxView[str], values={"Man": "man", "?": "?"})

    @override
    def address_views(self) -> Mapping[str, View]:
        return {"kinds": self.kinds, "causes": self.causes}

    @reactive
    def clear_causes(self) -> None:
        if len(self.kinds.selected) > 0:
            self.causes.selected = []

    @reactive
    def clear_kinds(self) -> None:
        if len(self.causes.selected) > 0:
            self.kinds.selected = []


@define_view
class _CountedMainView(MainView):
    """A filter whose labels tell how many are chosen."""

    kinds: MultiComboBoxView[str] = child(MultiComboBoxView[str])

    @override
    def address_views(self) -> Mapping[str, View]:
        return {"kinds": self.kinds}

    @reactive
    def write_labels(self) -> None:
        self.kinds.values = {
            f"{kind} ({len(self.kinds.selected)})": kind for kind in ("quake", "volcano")
        }


@define_view
class _FilteredMainView(MainView):
    kinds: MultiComboBoxView[str] = column_filter(MultiComboBoxView[str], "kind")
    depths: FloatRangeSliderView = column_filter(FloatRangeSliderView, "depth")

    @override
    def address_views(self) -> Mapping[str, View]:
        return {"kinds": self.kinds, "depths": self.depths}


@define_view
class _SameKeyPage(_OuterPage):
    @override
    def address_views(self) -> Mapping[str, View]:
        return {"kind": self.year}  # the page inside it has a kind


@define_view
class _SameKeyPages(Router):
    outer: _SameKeyPage = child(_SameKeyPage)


@define_view
class _SameKeyMainView(MainView):
    pages: _SameKeyPages = child(_SameKeyPages)


def test_a_page_can_t_take_the_key_of_the_page_around_it() -> None:
    with pytest.raises(ValueError, match=r"_InnerPage\.address_views has the key 'kind'"):
        _started(_SameKeyMainView())
