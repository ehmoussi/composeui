"""Tests for the cattrs (un)structure hooks and MainView state persistence."""

from __future__ import annotations

import datetime
import enum
import errno
import functools
import io
import json
import logging
import math
import os
from pathlib import Path
from typing import TYPE_CHECKING, Any, ClassVar, Optional, Union, cast

import attrs
import pytest
from attrs import Factory, evolve
from hypothesis import example, given, reject
from hypothesis import strategies as st
from typing_extensions import override

from composeui.core._views.controls import MAX_SLIDER_STEPS
from composeui.core._views.main import (
    STATE_FORMAT,
    _apply_state,
    _is_omitted_type,
    load_session_data,
    session_data,
)
from composeui.core.application import ModelApplication, _add_reference_to_signals
from composeui.core.model import InvalidStateError, Model
from composeui.core.reactivity import reactive, start_reactions
from composeui.core.reload import load_reloaded_state, save_reloaded_state
from composeui.core.renderer import Renderer, RendererContainer
from composeui.core.signal import Signal
from composeui.core.study import new_study, open_study, save_study
from composeui.core.translation import T
from composeui.core.view import (
    CONVERTER,
    OMIT,
    SESSION,
    ActionView,
    AnySeries,
    Axis,
    BarMode,
    Better,
    ButtonVariant,
    ButtonView,
    ChartKind,
    ChartRegion,
    ChartView,
    CheckBoxView,
    CheckListView,
    ColorScheme,
    ComboBoxView,
    DateRangeInputView,
    DialogButtonView,
    DownloadView,
    DragMode,
    ExpanderView,
    FilePathInputView,
    FloatInputMixin,
    FloatInputView,
    FloatRangeSliderView,
    FloatSliderView,
    FormIntInputView,
    Frame,
    HeatmapGrid,
    HeatmapView,
    HistogramSeries,
    HorizontalView,
    ImageView,
    InputView,
    LabelView,
    LineStyle,
    LinkView,
    ListSource,
    LogType,
    MainView,
    MenuButtonView,
    MetricView,
    MultiComboBoxView,
    NodeMark,
    NotificationBar,
    PageView,
    PasswordInputView,
    ProgressBarView,
    RadioGroupView,
    RangeSliderView,
    ReferenceLine,
    Router,
    Scale,
    SelectionMode,
    Series,
    SliderView,
    SourceTableView,
    TableView,
    TabPage,
    TextRole,
    TreeNode,
    TreeView,
    UploadedFile,
    VerticalView,
    View,
    child,
    define_view,
    format_date,
    parse_date,
    replace_cell,
)
from tests.bookings import BookingMainView
from tests.buildings import SiteMainView, styled_site
from tests.charts import ChartPagesMainView
from tests.choices import OrientedMainView
from tests.colorscales import ColoredTablesMainView, ColorsMainView
from tests.console import RunMainView
from tests.datafiles import DataFileMainView
from tests.filters import FiltersMainView
from tests.frames import FramedMainView
from tests.growth import growth
from tests.horizontal import HorizontalMainView, TablesRow
from tests.memory import MemoryMainView
from tests.metrics import JobsMainView
from tests.pages import PagesMainView
from tests.pagestatus import ReportMainView
from tests.passwords import ServerMainView
from tests.pipechart import PipeChartMainView
from tests.ranges import FIRST_DAY, RangesMainView
from tests.statuszones import ZonesMainView
from tests.tables import EditableTableMainView
from tests.themes import ThemeMenuMainView
from tests.toolbar import ToolBarMainView

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

    from composeui.core.jobs import Job


# Generic mixins must be bound to a concrete type through a subclass (like
# `EdgeTypeView(FormRadioGroupView[EdgeType])` in tests/pipeform.py), not by
# annotating a field directly as `RadioGroupView[str]`: attrs/cattrs' type resolution
# machinery can't handle a subscripted generic alias used as a field's own type.
@define_view
class _StrRadioGroupView(RadioGroupView[str]):
    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.values = {"a": "a", "b": "b"}


@define_view
class _RadioMainView(MainView):
    app_title = "Radio"
    extension = ".radio"

    radio: _StrRadioGroupView = Factory(_StrRadioGroupView)


class _Seen:
    """The values that a reactive method read, run after run."""

    def __init__(self) -> None:
        self.runs: list[tuple[str, str]] = []


@define_view
class _NamedStudyMainView(MainView):
    app_title = "Named"
    extension = ".named"

    name: InputView = child(InputView, text="Untitled")
    #: what `copy_message` saw at each of its runs: the message and the name
    seen: _Seen = attrs.field(factory=_Seen, init=False, metadata={OMIT: True})

    @reactive
    def say_name(self) -> None:
        if self.name.text:
            self.status_bar.show_message(f"Study of {self.name.text}")

    @reactive
    def copy_message(self) -> None:
        self.seen.runs.append((self.status_bar.message, self.name.text))


class _HeldTimer:
    """A `threading.Timer` that fires when the test says."""

    def __init__(self, _interval: float, function: Callable[[], None]) -> None:
        self.fire = function
        self.daemon = False

    def start(self) -> None:
        pass

    def cancel(self) -> None:
        pass


@pytest.mark.parametrize(
    "text",
    ["2026-10-25T13:45:12.123456", "2026-10-25 13:45:12", "2026-10-25T13:45:12+05:30"],
)
def test_datetimes_structure_from_iso_text_or_native_values_and_round_trip(text: str) -> None:
    expected = datetime.datetime.fromisoformat(text)
    restored = CONVERTER.structure(text, datetime.datetime)
    assert type(restored) is datetime.datetime
    assert restored == expected
    assert CONVERTER.structure(expected, datetime.datetime) == expected
    saved = json.loads(json.dumps(CONVERTER.unstructure(restored)))
    assert saved == expected.isoformat()
    assert CONVERTER.structure(saved, datetime.datetime) == expected


#: fixed UTC offsets, which need no time zone database
_OFFSETS = st.builds(
    datetime.timezone,
    st.timedeltas(
        min_value=datetime.timedelta(hours=-23, minutes=-59),
        max_value=datetime.timedelta(hours=23, minutes=59),
    ),
)


_UNDER_A_SECOND_AHEAD = datetime.datetime(
    2000, 1, 1, tzinfo=datetime.timezone(datetime.timedelta(microseconds=1))
)
_UNDER_A_SECOND_BEHIND = datetime.datetime(
    2000, 1, 1, tzinfo=datetime.timezone(datetime.timedelta(microseconds=-1))
)


@given(st.datetimes(timezones=st.none() | _OFFSETS))
@example(_UNDER_A_SECOND_AHEAD)
@example(_UNDER_A_SECOND_BEHIND)
def test_any_datetime_saved_as_json_loads_back_the_same(value: datetime.datetime) -> None:
    saved = json.loads(json.dumps(CONVERTER.unstructure(value)))
    restored = CONVERTER.structure(saved, datetime.datetime)
    assert (restored, restored.utcoffset()) == (value, value.utcoffset())


def test_is_omitted_type_detects_signal_renderer_and_container() -> None:
    assert _is_omitted_type(Signal[str]) is True
    assert _is_omitted_type(Optional[Union[Renderer[Any, Any], RendererContainer[Any]]]) is True


def test_the_theme_menu_s_scheme_is_not_study_data() -> None:
    main_view = ThemeMenuMainView()
    _add_reference_to_signals(main_view, None)
    menu = main_view.theme_menu
    menu.dark.triggered.emit()
    data = main_view.state_data()

    assert "theme_menu" not in data  # how the app shows, not a study
    main_view.file_menu.new.triggered.emit()
    main_view.load_state_data(data)
    assert (menu.scheme, menu.dark.is_checked) == (ColorScheme.DARK, True)


def test_is_omitted_type_ignores_unrelated_types() -> None:
    assert _is_omitted_type(int) is False
    assert _is_omitted_type(Optional[int]) is False
    assert _is_omitted_type(type(None)) is False


def test_unstructure_omits_signal_and_renderer_fields() -> None:
    view = _RadioMainView()
    data = CONVERTER.unstructure(view)
    assert "renderer" not in data
    assert "renderer" not in data["radio"]
    assert "value_changed" not in data["radio"]


def test_unstructure_includes_radio_group_values() -> None:
    view = _RadioMainView()
    data = CONVERTER.unstructure(view)
    assert data["radio"]["values"] == {"a": "a", "b": "b"}


def test_a_study_saves_no_layout_of_the_choices() -> None:
    data = CONVERTER.unstructure(OrientedMainView())
    assert ("orientation" in data["edge"], "orientation" in data["hours"]) == (False, False)
    assert data["hours"]["selected"] == ["1"]  # the choice is saved


def test_a_failed_save_keeps_the_previous_file_and_a_retry_works(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    filepath = tmp_path / "study.json"
    view = MainView()
    view.save_state(filepath)
    view.save_state(filepath)  # the file now names itself, as each next save does
    previous = filepath.read_bytes()

    def failing(*_args: object) -> None:
        raise OSError(errno.ENOSPC, "No space left on device")

    with monkeypatch.context() as failed:
        failed.setattr("composeui.core._views.main._publish", failing)
        with pytest.raises(OSError, match="No space left"):
            view.save_state(filepath)
    assert filepath.read_bytes() == previous
    assert [file.name for file in tmp_path.iterdir()] == ["study.json"]

    view.save_state(filepath)
    assert filepath.read_bytes() == previous


def test_load_state_ignores_values_even_though_saved(tmp_path: Path) -> None:
    view = _RadioMainView()
    view.radio.value = "a"
    filepath = tmp_path / "state.json"
    view.save_state(filepath)
    assert filepath.read_text().find('"values"') != -1  # sanity check it's actually there

    fresh = _RadioMainView()
    fresh.load_state(filepath)  # must not crash on the unresolved-TValue `values` dict
    assert fresh.radio.values == {"a": "a", "b": "b"}  # untouched, from __attrs_post_init__
    assert fresh.radio.value == "a"


@pytest.mark.parametrize(
    ("build", "path"),
    [(ToolBarMainView, ("toolbar", "run")), (PagesMainView, ("router", "inputs", "submit"))],
    ids=["action", "button"],
)
def test_a_study_neither_saves_nor_sets_an_icon(
    tmp_path: Path, build: Callable[[], MainView], path: tuple[str, ...]
) -> None:
    # the web backend serves an icon's file: a study naming one could read any file
    view = build()
    owner: Any = functools.reduce(getattr, path, view)
    owner.icon = "icons/run.svg"
    filepath = tmp_path / "state.json"
    view.save_state(filepath)
    assert '"icon"' not in filepath.read_text()

    data = view.state_data()
    saved: Any = data
    for name in path:
        saved = saved[name]
    saved["icon"] = "/etc/passwd"  # a study saved before, or forged
    view.load_state_data(data)
    assert owner.icon == "icons/run.svg"


def test_a_study_neither_saves_loads_nor_resets_a_console_s_text(tmp_path: Path) -> None:
    view = RunMainView()
    view.run.clicked.emit()
    text = view.output.text
    filepath = tmp_path / "state.json"
    view.save_state(filepath)
    assert "Step" not in filepath.read_text()

    view.reset_state()  # a new study: the app's output stays
    view.load_state(filepath)
    assert view.output.text == text


def test_a_study_neither_saves_nor_loads_a_legend_s_scale_or_range(tmp_path: Path) -> None:
    view = ColorsMainView()
    view.legends.stress.low, view.legends.stress.high = -2, 2
    scale = view.legends.stress.scale
    filepath = tmp_path / "state.json"
    view.save_state(filepath)
    saved = json.loads(filepath.read_text())
    assert "scale" not in json.dumps(saved)
    assert '"low"' not in json.dumps(saved)

    view.legends.stress.low, view.legends.stress.high = 0, 7  # the app's, since
    view.load_state(filepath)
    assert (view.legends.stress.low, view.legends.stress.high) == (0, 7)
    assert view.legends.stress.scale is scale


def test_a_study_neither_saves_nor_loads_a_large_table_s_colors(tmp_path: Path) -> None:
    view = ColoredTablesMainView()
    colors = view.tables.source.column_colors
    filepath = tmp_path / "state.json"
    view.save_state(filepath)
    assert "column_colors" not in filepath.read_text()

    view.tables.source.column_colors = {}  # the app's, since
    view.load_state(filepath)
    assert view.tables.source.column_colors == {}
    assert colors != {}


@define_view
class _StylesMainView(MainView):
    """Buttons of each kind and sliders, whose styles the app's code sets."""

    run: ButtonView = child(ButtonView, text="Run", variant=ButtonVariant.DANGER)
    export: DownloadView = child(DownloadView, text="Export")
    more: MenuButtonView = child(MenuButtonView, text="More")
    dismiss: DialogButtonView = child(DialogButtonView, text="Dismiss")
    count: SliderView = child(SliderView, is_filled=False)
    ratio: FloatSliderView = child(FloatSliderView)
    failed: MetricView = child(MetricView, label="Failed", better=Better.LOWER)


_BUTTONS = ("run", "export", "more", "dismiss")
_SLIDERS = ("count", "ratio")


def test_a_study_neither_saves_nor_loads_a_button_s_style_a_slider_s_fill_or_a_metric_s_way() -> (
    None
):
    view = _StylesMainView()
    data = view.state_data()
    assert [name for name in _BUTTONS if "variant" in data[name]] == []
    assert [name for name in _SLIDERS if "is_filled" in data[name]] == []
    assert "better" not in data["failed"]

    # a study of a version that saved them: the app's styles stay
    for name in _BUTTONS:
        data[name]["variant"] = CONVERTER.unstructure(ButtonVariant.PRIMARY)
    for name in _SLIDERS:
        data[name]["is_filled"] = not getattr(view, name).is_filled
    data["failed"]["better"] = CONVERTER.unstructure(Better.HIGHER)
    view.load_state_data(data)
    assert [getattr(view, name).variant for name in _BUTTONS] == [
        ButtonVariant.DANGER,
        ButtonVariant.SECONDARY,
        ButtonVariant.SECONDARY,
        ButtonVariant.SECONDARY,
    ]
    assert (view.count.is_filled, view.ratio.is_filled) == (False, True)
    assert view.failed.better is Better.LOWER


@define_view
class _AppSetupMainView(MainView):
    """Views whose setup the app's code gives, beside what the user enters."""

    run: ActionView = child(ActionView, text="Run", shortcut="Ctrl+R", is_checkable=True)
    dismiss: DialogButtonView = child(DialogButtonView, text="Dismiss", closes=True)
    path: FilePathInputView = child(FilePathInputView, has_reload=True)
    number: FloatInputView = child(FloatInputView, decimals=2)
    link: LinkView = child(LinkView, text="Runs", route="runs", query={"id": "1"})
    gain: MetricView = child(MetricView, delta_format=".1f")

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.minimum_width = 800
        self.status_bar.timeout = 9.0


#: the app's setup that a study of an older version saved, by view, with another value; a field
#: that becomes the app's setup later goes here too
_OLD_SETUP: dict[str, dict[str, Any]] = {
    "run": {"data": "old", "shortcut": "F5", "is_checkable": False},
    "dismiss": {"closes": False, "checks": False},
    "path": {"has_reload": False},
    "number": {"decimals": 5},
    "link": {"route": "old", "query": {"id": "2"}},
    "gain": {"delta_format": ".3f"},
    "status_bar": {"timeout": 1.0},
}


def _setup(view: _AppSetupMainView) -> dict[str, Any]:
    """Get the app's setup of `view`'s views, by view, as `_OLD_SETUP` names it."""
    setup: dict[str, Any] = {
        name: {field: CONVERTER.unstructure(getattr(getattr(view, name), field)) for field in old}
        for name, old in _OLD_SETUP.items()
    }
    setup["minimum"] = (view.minimum_width, view.minimum_height)
    return setup


def _set_setup(view: _AppSetupMainView, setup: dict[str, dict[str, Any]]) -> None:
    """Set the app's setup of `view`'s views to `setup`, as `_OLD_SETUP` names it."""
    for name, values in setup.items():
        current_view = getattr(view, name)
        for field, value in values.items():
            setattr(current_view, field, value)


def test_a_study_neither_saves_nor_loads_the_app_s_setup() -> None:
    view = _AppSetupMainView()
    data = view.state_data()
    assert {name: sorted(set(old) & set(data[name])) for name, old in _OLD_SETUP.items()} == {
        name: [] for name in _OLD_SETUP
    }
    assert {"minimum_width", "minimum_height"}.isdisjoint(data)
    assert data["run"]["is_checked"] is False  # the user's: the study's

    # a study of a version that saved them: the app's setup stays
    setup = _setup(view)
    for name, old in _OLD_SETUP.items():
        data[name].update(old)
    data.update(minimum_width=1, minimum_height=1)
    data["run"]["is_checked"] = True
    view.load_state_data(data)
    assert _setup(view) == setup
    assert view.run.is_checked

    _set_setup(view, _OLD_SETUP)  # by the app's code: New keeps it
    view.minimum_width, view.minimum_height = 900, 600
    changed = _setup(view)
    view.reset_state()
    assert _setup(view) == changed


def test_a_reload_gives_the_app_s_setup_as_its_code_sets_it(tmp_path: Path) -> None:
    previous = _AppSetupMainView()
    built = _setup(previous)
    _set_setup(previous, _OLD_SETUP)  # by the previous run's code: the next run's code wins
    previous.minimum_width, previous.minimum_height = 900, 600
    save_reloaded_state(previous, None, tmp_path)

    reloaded = _AppSetupMainView()  # also as a web session idle on disk wakes
    load_reloaded_state(reloaded, None, tmp_path)

    assert _setup(reloaded) == built


@define_view
class _ErrorsPage(PageView):
    route = "errors"
    page_title = "Errors"


@define_view
class _PassingStateRouter(Router):
    errors: _ErrorsPage = child(_ErrorsPage)


@define_view
class _PassingStateMainView(MainView):
    """Views showing what the app does now, rather than the study."""

    progress: ProgressBarView = child(ProgressBarView, maximum=4)
    note: NotificationBar = child(NotificationBar)
    runs: TabPage = child(TabPage, title="Runs")
    pages: _PassingStateRouter = child(_PassingStateRouter)
    more: ExpanderView = child(ExpanderView, title="More")


def test_a_study_leaves_out_what_the_app_shows_now_and_new_sets_it_back() -> None:
    view = _PassingStateMainView()
    initial = view.state_data()
    view.progress.value, view.progress.maximum = 3, 8
    view.note.message, view.note.kind, view.note.timeout = "Disk full", LogType.ERROR, 0.0
    view.runs.badge = view.pages.errors.badge = "2"
    view.more.is_expanded = True
    assert view.state_data() == initial

    def shown() -> tuple[Any, ...]:
        note = view.note
        badges = (view.runs.badge, view.pages.errors.badge)
        return (view.progress.value, view.progress.maximum, note.message, note.kind, *badges)

    # Open keeps it, also from a study of a version that saved it
    older = view.state_data()
    older["progress"].update(value=1, maximum=2)
    older["note"].update(message="Old", kind=CONVERTER.unstructure(LogType.INFO), timeout=1.0)
    older["runs"]["badge"] = "9"
    older["more"]["is_expanded"] = False
    view.load_state_data(older)
    assert shown() == (3, 8, "Disk full", LogType.ERROR, "2", "2")
    assert (view.note.timeout, view.more.is_expanded) == (0.0, True)

    view.reset_state()  # New: the view as the app builds it, but a page's entry as it is
    assert shown() == (0, 4, "", LogType.INFO, "", "2")
    assert view.note.timeout == 5.0


def test_a_reload_lets_loaded_show_again_what_the_app_shows_but_not_where_the_user_is(
    tmp_path: Path,
) -> None:
    previous = _PassingStateMainView()
    previous.progress.value = 4
    previous.runs.badge = "3"  # e.g. a count of the errors in data shared with others
    previous.more.is_expanded = True
    save_reloaded_state(previous, None, tmp_path)

    def show_data(view: _PassingStateMainView) -> None:
        view.runs.badge = "5"  # the count of the data now: others added 2 meanwhile
        view.more.is_expanded = False

    reloaded = _PassingStateMainView()  # also as a web session idle on disk wakes
    reloaded.loaded.connect(show_data)
    load_reloaded_state(reloaded, None, tmp_path)

    # what `loaded` shows wins, the user's place too, and the session keeps the rest
    assert (reloaded.runs.badge, reloaded.more.is_expanded, reloaded.progress.value) == (
        "5",
        True,
        4,
    )


def test_a_reload_that_drops_its_study_drops_what_the_app_showed_of_it(tmp_path: Path) -> None:
    previous = _PassingStateMainView()
    previous.progress.value, previous.pages.errors.badge = 3, "3"
    save_reloaded_state(previous, None, tmp_path)
    (tmp_path / "study").write_text("not a study")  # e.g. a field whose type changed

    reloaded = _PassingStateMainView()
    reloaded.runs.badge = "12"  # as a callback of `loaded` shows it as the app starts
    load_reloaded_state(reloaded, None, tmp_path)

    shown = (reloaded.progress.value, reloaded.pages.errors.badge, reloaded.runs.badge)
    assert shown == (0, "", "12")


@pytest.mark.parametrize("study", ["fits", "dropped"])
def test_a_reload_keeps_a_text_of_what_the_app_shows_in_step_with_the_language(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, study: str
) -> None:
    catalogs, saved = tmp_path / "catalogs", tmp_path / "saved"
    catalogs.mkdir()
    saved.mkdir()
    (catalogs / "fr.json").write_text(json.dumps({"New": "Nouveau"}), encoding="utf-8")
    monkeypatch.setattr(_PassingStateMainView, "translations_dir", catalogs)
    previous = _PassingStateMainView()
    previous.runs.badge = T("New")
    previous.set_language("fr")
    save_reloaded_state(previous, None, saved)
    if study == "dropped":
        (saved / "study").write_text("not a study")

    reloaded = _PassingStateMainView()
    reloaded.runs.badge = T("New")  # as the app shows it as it starts
    load_reloaded_state(reloaded, None, saved)
    language = reloaded.language
    reloaded.set_language("en" if language == "fr" else "fr")

    # the app's text, which follows the language, not the session's copy of it; a study
    # dropped drops its language too
    expected = {"fits": ("fr", "New"), "dropped": ("en", "Nouveau")}[study]
    assert (language, reloaded.runs.badge) == expected


@define_view
class _EditedPassingStateMainView(_PassingStateMainView):
    """`_PassingStateMainView` once its code changed the bar's maximum."""

    progress: ProgressBarView = child(ProgressBarView, maximum=30)


def test_a_reload_shows_a_change_of_the_code_in_what_the_app_shows(tmp_path: Path) -> None:
    previous = _PassingStateMainView()
    previous.progress.value = 2
    save_reloaded_state(previous, None, tmp_path)

    reloaded = _EditedPassingStateMainView()
    load_reloaded_state(reloaded, None, tmp_path)

    # the code's new maximum, and the value that the code didn't change
    assert (reloaded.progress.value, reloaded.progress.maximum) == (2, 30)


def test_a_session_keeps_what_the_app_shows_now_and_an_expander_open(tmp_path: Path) -> None:
    view = _PassingStateMainView()
    view.progress.value, view.progress.maximum = 3, 8
    view.note.message, view.note.kind, view.note.timeout = "Disk full", LogType.ERROR, 0.0
    view.runs.badge = view.pages.errors.badge = "2"
    view.more.is_expanded = True
    save_reloaded_state(view, None, tmp_path)

    reopened = _PassingStateMainView()  # also as a web session idle on disk wakes
    load_reloaded_state(reopened, None, tmp_path)
    assert (reopened.progress.value, reopened.progress.maximum) == (3, 8)
    # a message would come back without the timer that removes it, after the app's own
    note = reopened.note
    assert (note.message, note.kind, note.timeout) == ("", LogType.INFO, 5.0)
    assert (reopened.runs.badge, reopened.pages.errors.badge, reopened.more.is_expanded) == (
        "2",
        "2",
        True,
    )

    reopened.reset_state()  # New keeps the layout, as the tab shown
    assert reopened.more.is_expanded


def test_radio_group_rejects_a_value_not_in_values() -> None:
    view = _RadioMainView()
    with pytest.raises(ValueError, match="not one of the available values"):
        view.radio.value = "not-an-option"
    assert view.radio.value is None  # rejected assignment leaves the field unchanged


def test_radio_group_accepts_none_and_members_of_values() -> None:
    view = _RadioMainView()
    view.radio.value = "a"
    assert view.radio.value == "a"
    view.radio.value = None
    assert view.radio.value is None


def test_radio_group_rejects_a_value_when_values_is_still_empty() -> None:
    view = RadioGroupView[str]()
    with pytest.raises(ValueError, match="Set `values` before setting `value`"):
        view.value = "a"


def test_radio_group_clears_value_when_values_no_longer_contains_it(
    caplog: pytest.LogCaptureFixture,
) -> None:
    view = _RadioMainView()
    view.radio.value = "b"
    with caplog.at_level(logging.WARNING, logger="COMPOSEUI_VIEW"):
        view.radio.values = {"a": "a"}  # "b" no longer an option

    assert view.radio.value is None
    assert any("no longer contains" in record.message for record in caplog.records)


def test_radio_group_keeps_value_when_still_a_member_of_new_values() -> None:
    view = _RadioMainView()
    view.radio.value = "a"
    view.radio.values = {"a": "a", "c": "c"}
    assert view.radio.value == "a"


def test_a_progress_bar_shows_a_count_within_its_range_of_steps() -> None:
    assert ProgressBarView.clamp(120, 100) == 100  # a count overshooting its total
    assert ProgressBarView.clamp(-1, 100) == 0
    assert ProgressBarView.clamp(120, None) == 120  # a task of unknown length
    bar = ProgressBarView()
    with pytest.raises(ValueError, match="maximum"):
        bar.maximum = 0
    assert bar.maximum == 100


def test_a_series_has_one_y_per_x() -> None:
    series = Series.line("Pressure", (0, 1), [2, math.nan])  # any numbers, as floats
    assert (series.x, series.y[0]) == ([0.0, 1.0], 2.0)
    with pytest.raises(ValueError, match="2 x for 1 y"):
        Series.line("Pressure", [0, 1], [2])


def test_a_bar_series_puts_each_value_in_its_chart_s_category_in_order() -> None:
    series = Series.bars("Pickups", (count for count in [3, 0, 5]))  # any iterable
    assert (series.name, series.x, series.y) == ("Pickups", [0.0, 1.0, 2.0], [3.0, 0.0, 5.0])


def test_a_bar_series_draws_a_bar_per_category() -> None:
    bars = Series.bars("Measured", [1, 2, 3, 4, 5], x=[0, 2, 0.5, 7, 2])
    # by the category its x names; none past the categories, the last of one wins
    assert str(ChartView.bar_heights(bars, 3)) == str([1.0, math.nan, 5.0])
    assert ChartView.bars_of(bars, ["Kitchen", "Bedroom", "Office"]) == ([0, 2], [1, 5])


def test_a_bar_series_without_categories_draws_a_bar_at_each_x() -> None:
    bars = Series.bars("Count", [4, math.nan, 0, 6], x=[10, 20, 30, math.nan])
    assert ChartView.bars_of(bars, []) == ([10, 30], [4, 0])
    assert ChartView.bars_of(bars, [], y_log=True) == ([10], [4])  # no bar of 0 on a log axis


def test_the_bars_at_an_x_are_side_by_side_around_it() -> None:
    line = Series.line("Trend", [0, 1], [1, 2])
    heating, cooling = Series.bars("Heating", [1, 2]), Series.bars("Cooling", [3, 4])
    rooms = ["Kitchen", "Office"]
    assert ChartView.bar_slots([line], rooms) == {}
    assert ChartView.bar_slots([heating, line], rooms) == {0: (0, 0.8)}
    # only the bar series share the room: the line is over them
    assert ChartView.bar_slots([heating, line, cooling], rooms) == {0: (-0.2, 0.4), 2: (0.2, 0.4)}


@pytest.mark.parametrize(
    ("heights", "power"),
    [([300, 1000], 2), ([200, 100], 1), ([1], -1), ([0.1, 10], -2), ([1e-7], -8), ([], 0)],
)
def test_the_bars_of_a_log_axis_rise_from_the_power_of_10_under_the_lowest(
    heights: list[float], power: int
) -> None:
    assert ChartView.log_base(heights) == power


def test_bars_without_categories_share_the_smallest_step_between_their_x() -> None:
    wide = Series.bars("Wide", [1, 1], x=[0, 10])
    narrow = Series.bars("Narrow", [1, 1, 1], x=[10, 12.5, math.nan])
    line = Series.line("Trend", [0, 0.1], [1, 1])  # not a bar: its x don't count
    assert ChartView.bar_step([wide, narrow, line], []) == 2.5
    assert ChartView.bar_step([Series.bars("One", [1], x=[7])], []) == 1  # no step to take
    assert ChartView.bar_step([wide, narrow], ["a", "b"]) == 1  # a category apart
    assert ChartView.bar_slots([wide, line, narrow], []) == {0: (-0.5, 1.0), 2: (0.5, 1.0)}


def test_stacked_bars_stand_on_the_values_before_them_on_their_side_of_0() -> None:
    series = [
        Series.bars("Heating", [120, 80, 95]),
        Series.bars("Cooling", [30, 45], x=[0, 2]),
        Series.bars("Solar", [-40, -20, -60]),
        Series.line("Target", [0, 1, 2], [140, 100, 130]),
        Series.bars("Visits", [3, 5, math.nan], on_y2=True),
        Series.bars("Rest", [10, 10, 10]),
    ]

    bases = ChartView.stack_bases(series, ["Kitchen", "Bedroom", "Office"])

    assert bases == {
        0: [0, 0, 0],
        1: [120, 95],  # its bars alone: none in the bedroom
        2: [0, 0, 0],  # under 0: down from it
        4: [0, 0],  # its own axis' stack; a gap is no bar
        5: [150, 80, 140],  # on the cooling where it has some
    }


def test_stacked_bars_share_a_slot_by_y_axis() -> None:
    series = [
        Series.bars("Heating", [1]),
        Series.bars("Visits", [1], on_y2=True),
        Series.bars("Cooling", [1]),
    ]

    slots = ChartView.bar_slots(series, ["Kitchen"], BarMode.STACKED)

    assert slots == {
        0: (pytest.approx(-0.2), 0.4),
        1: (pytest.approx(0.2), 0.4),
        2: (pytest.approx(-0.2), 0.4),
    }


def test_stacked_bars_refuse_a_log_axis_and_aren_t_a_study_s() -> None:
    chart = ChartView(bar_mode=BarMode.STACKED)
    with pytest.raises(ValueError, match="stack on 0"):
        chart.y2 = Axis(scale=Scale.LOG)
    log = ChartView(y=Axis(scale=Scale.LOG))
    with pytest.raises(ValueError, match="stack on 0"):
        log.bar_mode = BarMode.STACKED
    assert "bar_mode" not in CONVERTER.unstructure(chart)  # the app's layout


def test_a_histogram_puts_each_height_across_its_bin_and_is_a_study_s() -> None:
    durations = Series.histogram("Durations", (edge for edge in [0, 10, 20, 40]), [1, 2, 3])
    # each bin from its x to its end, which the next one starts at
    assert (durations.x, durations.ends, durations.y) == ([0, 10, 20], [10, 20, 40], [1, 2, 3])
    assert CONVERTER.structure(CONVERTER.unstructure(durations), HistogramSeries) == durations
    days = [datetime.date(2026, 11, day) for day in (1, 8, 15)]
    weekly = Series.histogram("Visits", days, [5, 8])  # on a time axis
    assert weekly.ends[-1] - weekly.x[0] == 14 * 86400  # seconds

    with pytest.raises(ValueError, match="'Durations': 3 edges for 3 heights"):
        Series.histogram("Durations", [0, 10, 20], [1, 2, 3])
    for edges in ([0], [0, 10, 10], [0, 20, 10], [0, math.inf], [math.nan, 10]):
        with pytest.raises(ValueError, match="at least two finite, increasing edges"):
            Series.histogram("Durations", edges, [1] * (len(edges) - 1))


def test_a_histogram_s_bin_holds_its_start_and_the_last_one_its_end_too() -> None:
    durations = Series.histogram("Durations", [0, 10, 20, 40], [1, math.nan, 3])

    assert ChartView.bin_at(durations, 0) == (0, 10, 1)
    assert ChartView.bin_at(durations, 20) == (20, 40, 3)  # not the bin before
    assert ChartView.bin_at(durations, 40) == (20, 40, 3)
    # outside its bins, or in one without a height
    assert [ChartView.bin_at(durations, x) for x in (-1, 40.5, 15)] == [None, None, None]


def test_a_chart_shows_histograms_on_numbers_and_stacks_those_of_the_same_bins() -> None:
    durations = Series.histogram("Durations", [0, 10, 20], [1, 2])
    with pytest.raises(ValueError, match="'Durations' in a ChartView of categories"):
        ChartView(categories=["Short", "Long"], series=[durations])
    chart = ChartView(series=[durations])
    with pytest.raises(ValueError, match="'Durations' in a ChartView of categories"):
        chart.categories = ["Short", "Long"]

    wider = Series.histogram("Wider", [0, 10, 30], [1, 2])
    chart.series = [durations, wider]  # over each other: any bins
    assert ChartView.overlaid(chart.series, chart.bar_mode) == [0, 1]
    with pytest.raises(ValueError, match="stack the histogram 'Wider' on 'Durations'"):
        chart.bar_mode = BarMode.STACKED
    chart.series = [durations, attrs.evolve(wider, on_y2=True)]  # each axis its own stack
    chart.bar_mode = BarMode.STACKED
    assert ChartView.overlaid(chart.series, chart.bar_mode) == []


def test_stacked_histograms_stand_on_the_bins_before_them_apart_from_bars() -> None:
    series = [
        Series.bars("Count", [5, 5], x=[0, 10]),
        Series.histogram("Before", [0, 10, 20], [1, 2]),
        Series.histogram("After", [0, 10, 20], [math.nan, 4]),
        Series.histogram("Again", [0, 10, 20], [8, 16]),
    ]

    bases = ChartView.stack_bases(series, [])

    # the bars at the bins' starts are no part of their stack; a gap adds nothing
    assert bases == {0: [0, 0], 1: [0, 0], 2: [2], 3: [1, 6]}


def test_bars_keep_their_room_and_the_x_axis_stays_linear_beside_a_histogram() -> None:
    bars = Series.bars("Count", [1, 1], x=[0, 10])
    durations = Series.histogram("Durations", [0, 1, 2, 3], [1, 2, 3])
    chart = [bars, durations]

    # the bins' starts, a step of 1 apart, don't narrow the bars
    assert ChartView.bar_slots(chart, []) == {0: (0, 8)}
    assert not ChartView.is_x_log(Axis(scale=Scale.LOG), [], [durations])


def test_a_horizontal_chart_holds_bars_alone_on_y_and_isn_t_a_study_s() -> None:
    chart = ChartView(horizontal=True, series=[Series.bars("Count", [1, 2])])
    with pytest.raises(ValueError, match="'Trend' in a horizontal ChartView: only bars"):
        chart.series = [Series.line("Trend", [0, 1], [1, 2])]
    with pytest.raises(ValueError, match="'Visits' on y2 in a horizontal ChartView"):
        chart.series = [Series.bars("Visits", [1], on_y2=True)]
    with pytest.raises(ValueError, match="'Target' on y2 in a horizontal ChartView"):
        chart.reference_lines = [ReferenceLine(5, "Target", on_y2=True)]
    with pytest.raises(ValueError, match="as times in a horizontal chart"):
        chart.x = Axis(scale=Scale.TIME)
    # a line at an x stands on no y axis, whatever its `on_y2`
    chart.reference_lines = [ReferenceLine(1, "Now", vertical=True, on_y2=True)]
    dots = ChartView(series=[Series.scatter("Dots", [0], [1])])
    with pytest.raises(ValueError, match="'Dots' in a horizontal ChartView: only bars"):
        dots.horizontal = True
    with pytest.raises(ValueError, match="'Dots' in a horizontal ChartView: only bars"):
        ChartView(horizontal=True, series=dots.series)

    chart.horizontal = False
    chart.series = [Series.line("Trend", [0, 1], [1, 2])]  # upright again: any series
    assert "horizontal" not in CONVERTER.unstructure(chart)  # the app's layout


@pytest.mark.parametrize("bounds", [(2, 1), (1, 1), (0, math.inf), (math.nan, 1)])
def test_a_chart_s_region_refuses_a_range_that_no_axis_shows(bounds: tuple[float, float]) -> None:
    with pytest.raises(ValueError, match="Cannot show the x axis"):
        ChartRegion(x=bounds)
    with pytest.raises(ValueError, match="Cannot show the y axis"):
        ChartRegion(y=bounds)


def test_a_chart_s_region_takes_dates_and_isn_t_a_study_s() -> None:
    first, last = datetime.date(1970, 1, 2), datetime.date(1970, 1, 3)
    chart = ChartView(region=ChartRegion(x=(first, last)))
    assert chart.region == ChartRegion(x=(86400, 2 * 86400))
    assert "region" not in CONVERTER.unstructure(chart)  # where the user is

    chart.region = ChartRegion()  # no range: all the data
    assert chart.region is None


def test_a_chart_s_toolbar_and_its_drag_mode_aren_t_a_study_s() -> None:
    chart = ChartView(show_toolbar=False, drag_mode=DragMode.PAN)
    assert {"show_toolbar", "drag_mode"}.isdisjoint(CONVERTER.unstructure(chart))


def test_a_large_table_s_row_numbers_aren_t_a_study_s() -> None:
    assert "shows_row_numbers" not in CONVERTER.unstructure(SourceTableView())


def test_what_a_region_can_t_outlive_clears_it() -> None:
    region = ChartRegion(x=(1, 2), y=(3, 4))
    chart = ChartView(region=region, series=[Series.bars("Count", [1, 2])])

    chart.series = [Series.bars("Count", [1, 2, 3])]
    chart.y = attrs.evolve(chart.y, title="Pickups")
    chart.horizontal = False  # as it lies already
    assert chart.region == region  # nor new points nor a title

    chart.y = attrs.evolve(chart.y, maximum=10)
    assert chart.region == ChartRegion(x=(1, 2))  # the app's bounds, over the zoom of y
    chart.horizontal = True
    assert chart.region is None  # each side shows the other axis

    days, hours = ["Mon", "Tue"], ["0h", "12h"]
    heatmap = HeatmapView(grid=HeatmapGrid([[1, 2], [3, 4]], columns=hours, rows=days))
    heatmap.region = region
    heatmap.grid = HeatmapGrid([[5, 6], [7, 8]], columns=hours, rows=days)
    assert heatmap.region == region
    heatmap.grid = HeatmapGrid([[5, 6]], columns=hours, rows=days[:1])
    assert heatmap.region is None  # other cells


def test_an_x_axis_of_categories_or_bars_is_never_a_log_axis() -> None:
    log = Axis(scale=Scale.LOG)
    line, bars = Series.line("Decay", [1, 10], [1, 2]), Series.bars("Count", [1, 2])
    assert ChartView.is_x_log(log, [], [line])
    assert not ChartView.is_x_log(Axis(), [], [line])
    assert not ChartView.is_x_log(log, ["a", "b"], [line])
    assert not ChartView.is_x_log(log, [], [line, bars])


def test_a_study_saved_before_a_series_had_its_kind_loads_its_charts_as_they_were() -> None:
    view = ChartPagesMainView()
    state = view.state_data()
    page = state["router"]["chart"]
    # as saved then: the chart's kind, which a series without one took
    page["energy"]["kind"] = ChartKind.BAR.value
    page["energy"]["series"] = [
        {"name": "Heating", "x": [0, 1], "y": [120, 80], "kind": None},
        # a bar chart drew every series as bars, whatever its kind
        {"name": "Cooling", "x": [0], "y": [30], "kind": ChartKind.SCATTER.value},
    ]
    page["chart"]["kind"] = ChartKind.LINE.value
    page["chart"]["series"] = [
        {"name": "Inlet", "x": [0, 1], "y": [1, 3], "kind": None},
        {"name": "Measured", "x": [0], "y": [2], "kind": ChartKind.SCATTER.value},
    ]

    view.load_state_data(state)

    page_view = view.router.chart
    assert [curve.kind for curve in page_view.energy.series] == [ChartKind.BAR, ChartKind.BAR]
    assert [curve.kind for curve in page_view.chart.series] == [ChartKind.LINE, ChartKind.SCATTER]
    assert [curve.key for curve in page_view.chart.series] == ["Inlet", "Measured"]
    # as saved now, a series holds its kind
    assert [curve.kind for curve in page_view.orders.series] == [
        ChartKind.BAR,
        ChartKind.LINE,
        ChartKind.BAR,
    ]


def test_a_study_keeps_each_series_of_its_kind_with_its_own_options() -> None:
    view = ChartPagesMainView()
    series: list[AnySeries] = [
        Series.line(
            "Inlet",
            [0, 1],
            [1, 3],
            fill=True,
            step=True,
            fill_color="#ffeeaa",
            style=LineStyle.DASH_DOT,
        ),
        Series.scatter("Measured", [0], [2], color="#112233", on_y2=True),
        Series.bars("Count", [4, 5]),
        Series.histogram("Durations", [0, 10, 20], [1, 2]),
    ]
    view.router.chart.chart.series = series

    loaded = ChartPagesMainView()
    loaded.load_state_data(view.state_data())

    # each of its own class: equal series are of the same class
    assert loaded.router.chart.chart.series == series
    # in an app's field typed by their base class, or by a union with None, alike
    saved = CONVERTER.unstructure(series)
    assert CONVERTER.structure(saved, list[Series]) == series
    assert CONVERTER.structure([*saved, None], list[Optional[AnySeries]]) == [*series, None]


def test_a_study_saved_before_each_kind_of_series_had_its_class_loads_them() -> None:
    view = ChartPagesMainView()
    state = view.state_data()
    # as saved then: each series with the options of every kind
    options: dict[str, Any] = {
        "color": None,
        "on_y2": False,
        "fill": False,
        "fill_color": None,
        "ends": [],
    }
    state["router"]["chart"]["chart"]["series"] = [
        {
            "name": "Inlet",
            "x": [0, 1],
            "y": [1, 3],
            "kind": ChartKind.LINE.value,
            "step": True,
            **options,
        },
        {
            "name": "Measured",
            "x": [0],
            "y": [2],
            "kind": ChartKind.SCATTER.value,
            "step": False,
            **options,
        },
    ]

    view.load_state_data(state)

    assert view.router.chart.chart.series == [
        Series.line("Inlet", [0, 1], [1, 3], step=True),
        Series.scatter("Measured", [0], [2]),
    ]


def test_a_log_axis_leaves_out_what_it_cannot_show() -> None:
    series = Series.line("Decay", [-1, 0, 1, 10], [5, 5, 0, 10])
    assert ChartView.drawn_points(series, x_log=False, y_log=False) == (series.x, series.y)
    # an x of 0 or less: no point; a y of 0 or less: a gap
    x, y = ChartView.drawn_points(series, x_log=True, y_log=True)
    assert x == [1, 10]
    assert str(y) == str([math.nan, 10.0])
    assert ChartView.drawn_points(series, x_log=True, y_log=False) == ([1, 10], [0, 10])
    # the bars of 5 and 0 high: on a log axis, no bar of 0
    assert str(ChartView.bar_heights(series, 2, y_log=True)) == str([5.0, math.nan])
    # nor a reference line at 0, on its own axis only
    lines = [ReferenceLine(0, "Zero"), ReferenceLine(0, "Start", vertical=True)]
    assert ChartView.drawn_lines(lines, x_log=True, y_log=False) == lines[:1]
    assert ChartView.drawn_lines(lines, x_log=False, y_log=True) == lines[1:]


def test_a_step_line_holds_each_value_until_the_next_point() -> None:
    xs, ys = [0.0, 2.0, 5.0], [1.0, math.nan, 4.0]
    step_xs, step_ys = ChartView.step_points(xs, ys)
    assert step_xs == [0, 2, 2, 5, 5]
    assert str(step_ys) == str([1.0, 1.0, math.nan, math.nan, 4.0])  # its gap kept
    assert [ChartView.held_value(xs, ys, x) for x in (-1, 0, 1.9, 6)] == [None, 1, 1, 4]
    gap = ChartView.held_value(xs, ys, 3)
    assert gap is not None
    assert math.isnan(gap)


@pytest.mark.parametrize("missing", [math.nan, math.inf, -math.inf])
def test_a_step_line_holds_no_value_from_a_point_without_an_x(missing: float) -> None:
    xs, ys = [0.0, missing, 2.0, 5.0], [1.0, 9.0, 2.0, 3.0]
    step_xs, step_ys = ChartView.step_points(xs, ys)
    drawn = [(x, y) for x, y in zip(step_xs, step_ys) if math.isfinite(y)]
    assert drawn == [(0, 1), (2, 2), (5, 2), (5, 3)]  # no 9, nor 1 held to no x
    gap = ChartView.held_value(xs, ys, 1)
    assert gap is not None
    assert math.isnan(gap)
    assert ChartView.held_value(xs, ys, 3) == 2


def test_a_series_of_whole_numbers_tells_its_values_are_counts() -> None:
    assert ChartView.is_whole([3.0, 0.0, -45280.0, math.nan])  # a gap aside
    assert not ChartView.is_whole([3.0, 0.5])
    assert not ChartView.is_whole([math.inf])
    assert ChartView.is_whole([3.0, -45280.0])
    assert not ChartView.is_whole([-1e16])
    assert not ChartView.is_whole([1e16])  # its digits no longer tell which number


def test_a_series_color_is_given_as_rrggbb() -> None:
    assert Series.line("Oval", [0], [0], color="#FFD700", fill=True).color == "#FFD700"
    for color in ("yellow", "#ffd70", "ffd700"):
        with pytest.raises(ValueError, match="#rrggbb"):
            Series.line("Oval", [0], [0], color=color)
        with pytest.raises(ValueError, match="#rrggbb"):
            Series.line("Oval", [0], [0], fill_color=color)


def test_a_reference_line_s_color_is_given_as_rrggbb() -> None:
    assert ReferenceLine(40, "Max: 40", color="#d03030").value == 40.0
    with pytest.raises(ValueError, match="#rrggbb"):
        ReferenceLine(40, "Max: 40", color="red")


def test_a_chart_s_height_is_positive_and_not_a_study_s() -> None:
    chart = ChartView(height=300)
    with pytest.raises(ValueError, match="positive"):
        chart.height = 0
    assert "height" not in CONVERTER.unstructure(chart)  # the app's layout


def test_a_chart_s_axes_are_the_app_s_and_not_a_study_s() -> None:
    saved = CONVERTER.unstructure(ChartView(x=Axis("Time", unit="s"), y=Axis(scale=Scale.LOG)))
    assert "x" not in saved
    assert "y" not in saved


def test_an_axis_label_shows_its_unit() -> None:
    assert Axis("Time", unit="s").label == "Time (s)"
    assert Axis("Time").label == "Time"
    assert Axis(unit="s").label == "(s)"


def test_an_axis_bound_is_a_finite_value_it_can_show_and_below_the_other() -> None:
    assert Axis(minimum=0, maximum=1).minimum == 0.0
    assert Axis(scale=Scale.LOG, minimum=1).minimum == 1.0
    with pytest.raises(ValueError, match="finite"):
        Axis(maximum=math.inf)
    with pytest.raises(ValueError, match="log axis"):
        Axis(scale=Scale.LOG, minimum=0)
    with pytest.raises(ValueError, match=r"from 1\.0 to 1\.0"):
        Axis(minimum=1, maximum=1)


@pytest.mark.parametrize(
    ("axis", "fitted", "shown"),
    [
        (Axis(), (-5, 10), (-5, 10)),
        (Axis(minimum=0), (-5, 10), (0, 10)),
        (Axis(maximum=100), (-5, 10), (-5, 100)),
        (Axis(minimum=0, maximum=100), (-5, 10), (0, 100)),
        # a bound past the data's other end: a unit on its side, rather than no range
        (Axis(minimum=0), (-5, -1), (0, 1)),
        (Axis(maximum=0), (2, 5), (-1, 0)),
        (Axis(scale=Scale.LOG, minimum=10), (1, 5), (10, 100)),
        (Axis(scale=Scale.LOG, maximum=1), (5, 50), (0.1, 1)),
    ],
)
def test_an_axis_shows_the_range_that_fits_the_data_at_its_bounds(
    axis: Axis, fitted: tuple[float, float], shown: tuple[float, float]
) -> None:
    assert axis.bounded(*fitted) == pytest.approx(shown)


def test_a_chart_holds_dates_and_times_as_their_seconds_since_1970_in_utc() -> None:
    noon = 1_794_916_800.0  # 2026-11-17 12:00 UTC
    # as written, without a time zone: the chart shows it so
    naive = datetime.datetime(2026, 11, 17, 12)  # noqa: DTZ001 (the case under test)
    in_paris = datetime.datetime(
        2026, 11, 17, 13, tzinfo=datetime.timezone(datetime.timedelta(hours=1))
    )
    series = Series.line("Load", [datetime.date(2026, 11, 17), naive, in_paris], [1, 2, 3])

    assert series.x == [noon - 12 * 3600, noon, noon]
    assert ReferenceLine(naive, vertical=True).value == noon
    assert Axis(scale=Scale.TIME, minimum=datetime.date(2026, 11, 17)).minimum == noon - 12 * 3600
    assert ChartView.time_text(noon, "%Y-%m-%d %H:%M") == "2026-11-17 12:00"


def test_only_a_chart_s_x_axis_shows_times() -> None:
    chart = ChartView(x=Axis(scale=Scale.TIME))
    for name in ("y", "y2"):
        with pytest.raises(ValueError, match="only x"):
            setattr(chart, name, Axis(scale=Scale.TIME))
    # one of categories shows them
    assert ChartView.is_x_time(chart.x, [])
    assert not ChartView.is_x_time(chart.x, ["Jan"])


@pytest.mark.parametrize(
    ("times", "time_format"),
    [
        ([0, 86400, math.nan], "%Y-%m-%d"),
        ([0, 86400 + 60], "%Y-%m-%d %H:%M"),
        ([0, 86400 + 1], "%Y-%m-%d %H:%M:%S"),
    ],
)
def test_times_show_as_precisely_as_they_are_given(times: list[float], time_format: str) -> None:
    assert ChartView.time_format(times) == time_format


#: spans from a second to decades, each step of `time_ticks` reached
_SPANS = st.sampled_from(
    [0, 1, 7, 59, 600, 3600, 5 * 3600, 86400, 13 * 86400, 200 * 86400, 30 * 365 * 86400]
)


@given(
    low=st.integers(0, 2_000_000_000), span=_SPANS, count=st.integers(0, 12), shift=st.floats(0, 1)
)
@example(low=0, span=30 * 365 * 86400, count=5, shift=0)  # years, on New Year
@example(low=0, span=7, count=0, shift=5e-324)  # the first tick's division rounding to 0
def test_a_time_axis_has_at_most_its_count_of_ticks_within_its_range(
    low: int, span: int, count: int, shift: float
) -> None:
    start = low + shift
    ticks, labels = ChartView.time_ticks(start, start + span, count)

    assert len(ticks) <= max(count, 2)
    assert all(start <= tick <= start + span for tick in ticks)
    assert ticks == sorted(set(ticks))
    assert len(labels) == len(ticks)


@pytest.mark.parametrize(
    ("low", "high", "count", "is_log", "texts"),
    [
        pytest.param(1e-8, 1, 8, True, ["1e-8", "1e-6", "1e-4", "0.01", "1"], id="log: powers"),
        pytest.param(2, 5, 8, True, ["2", "3", "4", "5"], id="log: digits"),
        pytest.param(0.3, 3, 8, True, ["0.5", "1", "2"], id="log: 1, 2 and 5"),
        pytest.param(1e-7, 1, 4, True, ["1e-6", "1e-4", "0.01", "1"], id="log: every 2 powers"),
        pytest.param(4.5, 6.5, 8, True, ["4.5", "5", "5.5", "6", "6.5"], id="log: 2 digits"),
        pytest.param(0, 1, 5, True, [], id="log: from 0"),
        pytest.param(1, 10, 3, True, ["1", "10"], id="log: powers, as even steps are no more"),
        pytest.param(
            1.201e-5,
            1.209e-5,
            6,
            True,
            ["1.202e-5", "1.204e-5", "1.206e-5", "1.208e-5"],
            id="log: narrow",
        ),
        pytest.param(0, 1, 6, False, ["0", "0.2", "0.4", "0.6", "0.8", "1"], id="linear"),
        pytest.param(
            0,
            4e11,
            5,
            False,
            ["0", "100,000,000,000", "200,000,000,000", "300,000,000,000", "400,000,000,000"],
            id="linear: large, in full",
        ),
        pytest.param(
            0, 4e12, 5, False, ["0", "1e12", "2e12", "3e12", "4e12"], id="linear: all powers"
        ),
        pytest.param(0, 1e-8, 3, False, ["0", "5e-9", "1e-8"], id="linear: small"),
        pytest.param(0.101, 0.149, 3, False, ["0.12", "0.14"], id="narrower than a step"),
        pytest.param(5e-324, 2e-323, 3, False, [], id="narrower than a float's steps"),
        pytest.param(1.0000000000001, 1.0000000000002, 3, False, [], id="narrower than 12 digits"),
    ],
)
def test_a_number_axis_has_round_ticks_written_as_the_web_writes_them(
    low: float, high: float, count: int, *, is_log: bool, texts: list[str]
) -> None:
    ticks = ChartView.number_ticks(low, high, count, is_log=is_log)

    assert ChartView.number_texts(ticks, is_log=is_log) == texts


def test_a_linear_axis_writes_its_small_numbers_in_full_beside_larger_ones() -> None:
    texts = ChartView.number_texts([0, 0.00005, 0.001], is_log=False)

    assert texts == ["0", "0.00005", "0.001"]  # not 5e-05, as Python's "g" writes it


@given(
    mantissa=st.sampled_from([1, 1.2, 1.201, 2, 3.5, 5, 9.99, -1, -2.5, -9.99]),
    exponent=st.integers(-299, 300),
    width=st.sampled_from([1e-9, 1e-3, 0.04, 0.5, 1, 3, 10, 1e3, 1e9]),
    count=st.integers(0, 12),
    is_log=st.booleans(),
)
@example(mantissa=1.01, exponent=-1, width=0.47, count=3, is_log=False)
# no tick at 2 steps, 3 at the finer one: 0.024, 0.024002 and 0.024004
@example(mantissa=2.4, exponent=-2, width=2e-4, count=2, is_log=False)
# narrower than its numbers' rounding: 1 once, not 4 times
@example(mantissa=1, exponent=0, width=1e-14, count=4, is_log=False)
# past the largest float: no ticks, not an overflow
@example(mantissa=9.99, exponent=300, width=1e9, count=3, is_log=False)
def test_a_number_axis_has_at_most_its_count_of_ticks_that_its_texts_tell(
    mantissa: float, exponent: int, width: float, count: int, *, is_log: bool
) -> None:
    # a log axis' numbers are above 0
    low = (abs(mantissa) if is_log else mantissa) * 10.0**exponent
    high = low + abs(low) * width

    ticks = ChartView.number_ticks(low, high, count, is_log=is_log)

    assert len(ticks) <= max(count, 2)
    assert all(low <= tick <= high for tick in ticks)
    assert ticks == sorted(set(ticks))
    # a range that a float holds, wider than the ticks' rounding, has a tick
    assert len(ticks) > 0 or not math.isfinite(high)
    texts = ChartView.number_texts(ticks, is_log=is_log)
    assert [float(text.replace(",", "")) for text in texts] == ticks


def test_a_study_saves_its_charts_series(tmp_path: Path) -> None:
    view = PipeChartMainView()
    view.add_curve()
    path = tmp_path / "study.pipechart"
    view.save_state(path)

    loaded = PipeChartMainView()
    loaded.load_state(path)

    loaded.add_measurements()  # one series of its own kind
    names = [series.name for series in loaded.chart.series]
    assert names == ["D = 50 mm", "Measured, D = 50 mm"]
    saved, back = view.chart.series[0], loaded.chart.series[0]
    assert back.x == saved.x
    # the transitional flow's gap too: NaN is no number equal to itself
    assert any(math.isnan(drop) for drop in back.y)
    assert str(back.y) == str(saved.y)
    # the app's text, not the study's
    assert "title" not in json.loads(path.read_text())["views"]["results"]["chart_tab"]["chart"]


def test_a_tree_knows_its_nodes_by_path_and_keeps_those_new_nodes_still_hold() -> None:
    view = SiteMainView()
    tree = view.site
    # two "Floor 1": their own parents tell them apart
    tree.selected = ("Building B", "Floor 1", "Lobby")
    tree.expanded = [("Building A",), ("Building B", "Floor 1")]
    assert tree.node(("Building B", "Floor 1")).children == (TreeNode("Lobby"),)
    with pytest.raises(ValueError, match="none is there"):
        tree.selected = ("Building C",)
    with pytest.raises(ValueError, match="none is there"):
        tree.expanded = [("Parking", "Level 1")]
    with pytest.raises(ValueError, match="share the key"):
        TreeView(nodes=[TreeNode("Room"), TreeNode("Room")])
    TreeView(nodes=[TreeNode("Room", key="1"), TreeNode("Room", key="2")])

    tree.nodes = [TreeNode("Building A", [TreeNode("Floor 1")]), TreeNode("Building B")]
    assert (tree.expanded, tree.selected) == ([("Building A",)], None)
    assert tree.expanded_with(("Building B",), is_expanded=True) == [
        ("Building A",),
        ("Building B",),
    ]


def _chain(levels: int) -> TreeNode:
    """Give a node with one child, which has one child, and so on: `levels` nodes."""
    node = TreeNode("Room")
    for _ in range(levels - 1):
        node = TreeNode("Room", [node])
    return node


@define_view
class DeepTreeMainView(MainView):
    extension = ".deep"
    site: TreeView = child(TreeView, nodes=[_chain(400)])


def test_a_study_opens_with_the_deepest_tree_that_a_view_takes(tmp_path: Path) -> None:
    view = SiteMainView()
    with pytest.raises(ValueError, match="more than 400 levels"):
        view.site.nodes = [_chain(401)]  # Save would write a file that Open refuses

    deep = DeepTreeMainView()
    deep.site.expanded = [("Room",)]
    path = tmp_path / "study.deep"
    deep.save_state(path)
    deep.site.expanded = []
    # each compares the tree with an equal one, down to its last node
    deep.site.nodes = [_chain(400)]
    deep.load_state(path)

    assert deep.site.expanded == [("Room",)]
    assert deep.site.node(("Room",) * 400).children == ()


def test_two_nodes_are_equal_when_all_that_they_and_their_children_hold_is() -> None:
    node = TreeNode("Floor", [TreeNode("Lobby"), TreeNode("Hall", mark=NodeMark.DONE)])

    same = TreeNode("Floor", [TreeNode("Lobby"), TreeNode("Hall", mark=NodeMark.DONE)])
    assert node == same
    assert hash(node) == hash(same)
    assert node != "Floor"

    class OtherNode(TreeNode):
        """A node of an app's own class."""

    for other in (
        OtherNode("Floor", node.children),
        TreeNode("Floor", [TreeNode("Bar"), node.children[1]]),  # the last child is the same object
        TreeNode("Floor", [TreeNode("Lobby"), TreeNode("Hall")]),
        TreeNode("Floor", [TreeNode("Lobby")]),
        TreeNode("Floor", node.children, key="1"),
        TreeNode("Floor", node.children, icon="floor.svg"),
        TreeNode("Floor", node.children, is_bold=True),
        TreeNode("Floor", node.children, is_underlined=True),
        TreeNode("Level", node.children, key="Floor"),
    ):
        assert node != other
        assert hash(node) != hash(other)  # a set of many such nodes stays fast


def test_a_study_saves_its_trees_nodes_expanded_and_selected(tmp_path: Path) -> None:
    view = SiteMainView()
    view.site.nodes = [*view.site.nodes, TreeNode("Garden", [TreeNode("Shed", key="shed")])]
    view.site.expanded = [("Garden",)]
    view.site.selected = ("Garden", "shed")
    path = tmp_path / "study.site"
    view.save_state(path)

    loaded = SiteMainView()
    loaded.load_state(path)
    assert loaded.site.nodes == view.site.nodes
    assert (loaded.site.expanded, loaded.site.selected) == ([("Garden",)], ("Garden", "shed"))


def test_a_study_saves_its_tree_nodes_marks_and_styles_but_not_their_icons(
    tmp_path: Path,
) -> None:
    view = SiteMainView()
    # the web serves a node's icon file: a study must not name one
    view.site.nodes = styled_site(str(tmp_path / "secret.png"))
    path = tmp_path / "study.site"
    view.save_state(path)
    assert "secret.png" not in path.read_text()

    loaded = SiteMainView()
    loaded.load_state(path)
    (building, parking) = view.site.nodes
    assert loaded.site.nodes == [evolve(building, icon=None), parking]


@pytest.mark.parametrize(
    ("value", "decimals", "shown"),
    [
        (36.0, 0, "36"),
        (3.14159, 2, "3.14"),
        (2.5, 2, "2.5"),  # no trailing zeros
        (-0.001, 2, "0"),  # not "-0"
        (36.0, None, "36.0"),  # as `str` writes it
        (math.inf, 2, "inf"),
        (None, 2, ""),
    ],
)
def test_a_decimal_number_shows_at_most_its_decimals(
    value: Optional[float], decimals: Optional[int], shown: str
) -> None:
    assert FloatInputMixin.shown_text(value, decimals) == shown


@given(
    st.floats(allow_nan=False, allow_infinity=False, min_value=-1e12, max_value=1e12),
    st.integers(min_value=0, max_value=6),
)
def test_any_decimal_number_shows_its_rounded_value_without_trailing_zeros(
    value: float, decimals: int
) -> None:
    shown = FloatInputMixin.shown_text(value, decimals)
    rounded = float(f"{value:.{decimals}f}")
    assert float(shown) == rounded
    whole, _, fraction = shown.partition(".")
    assert len(fraction) <= decimals
    assert not fraction.endswith("0")
    assert whole != "-0" or fraction != ""


def test_a_date_is_typed_and_shown_as_its_format_says_or_as_iso_8601() -> None:
    day = datetime.date(2026, 1, 2)
    assert format_date(day, "dd/MM/yyyy") == "02/01/2026"
    assert format_date(day, "yyyy. MM. dd.") == "2026. 01. 02."
    assert format_date(day, "dd/MM") == "2026-01-02"  # no year: a catalog's mistake
    assert parse_date("2/1/2026", "dd/MM/yyyy") == day  # single digits
    assert parse_date(" 02.01.2026 ", "dd.MM.yyyy.") == day  # the ending dot left out
    assert parse_date("2026-01-02", "MM/dd/yyyy") == day  # ISO 8601, whatever the format
    for text in ("31/02/2026", "2/1/26", "2026/01/02", "02/01/2026 x", ""):
        with pytest.raises(ValueError, match="isn't a date as dd/MM/yyyy"):
            parse_date(text, "dd/MM/yyyy")


@st.composite
def _date_formats(draw: st.DrawFn) -> str:
    """Draw a day, a month and a year in any order, between separators, maybe one ending."""
    parts = draw(st.permutations(["dd", "MM", "yyyy"]))
    separator = draw(st.sampled_from(["/", ".", "-", ". ", " "]))
    ending = draw(st.sampled_from(["", separator.strip()]))
    return separator.join(parts) + ending


@given(st.dates(), _date_formats())
def test_any_date_shown_as_a_format_is_read_back_as_that_format(
    day: datetime.date, date_format: str
) -> None:
    assert parse_date(format_date(day, date_format), date_format) == day


def test_a_date_input_follows_the_language_and_its_study_keeps_its_dates(tmp_path: Path) -> None:
    view = BookingMainView()
    arrival = view.form.arrival
    assert arrival.shown_text(arrival.value) == "10/18/2026"
    view.set_language("fr")
    assert (arrival.shown_text(arrival.value), arrival.month_names[0]) == ("18/10/2026", "janvier")
    arrival.value = datetime.date(2027, 3, 4)
    path = tmp_path / "study.booking"
    view.save_state(path)
    saved = json.loads(path.read_text())["views"]["form"]["arrival"]
    assert (saved["value"], saved["minimum"]) == ("2027-03-04", "2026-10-01")
    assert "date_format" not in saved  # the language's, not the study's

    view.reset_state()  # a new study: its dates back, in the language still shown
    assert arrival.shown_text(arrival.value) == "18/10/2026"
    view.load_state(path)
    assert arrival.value == datetime.date(2027, 3, 4)


def test_a_study_keeps_a_parsed_field_s_text_and_reads_its_value_back(tmp_path: Path) -> None:
    view = MemoryMainView()
    memory = view.form.memory
    memory.text = "8 GB"
    path = tmp_path / "study.memory"
    view.save_state(path)
    saved = json.loads(path.read_text())["views"]["form"]["memory"]
    assert saved["text"] == "8 GB"
    assert {"parse", "format", "value", "_initial_value"}.isdisjoint(saved)

    view.reset_state()  # a new study: the value the field was built with
    assert (memory.text, memory.value) == ("4096 MB", 4096)
    view.load_state(path)
    assert memory.value == 8000


def test_a_study_keeps_a_file_path_but_not_the_file_types_the_app_offers(tmp_path: Path) -> None:
    view = DataFileMainView()
    measurements = view.form.measurements
    assert measurements.path is None
    measurements.text = " /data/flows.csv "
    measurements.extensions = {"Any": ("",)}
    path = tmp_path / "study.measurements"
    view.save_state(path)
    saved = json.loads(path.read_text())["views"]["form"]["measurements"]
    assert saved["text"] == " /data/flows.csv "
    assert {"extensions", "has_reload"}.isdisjoint(saved)  # the app's, not the study's

    view.reset_state()
    assert measurements.text == ""
    view.load_state(path)
    assert measurements.path == Path("/data/flows.csv")
    assert measurements.extensions == {"Any": ("",)}


def test_a_slider_shows_its_value_at_the_nearest_step_within_its_range() -> None:
    # steps 2, 5, 8, 11 and 14 (positions 0 to 4): 16 is no step
    assert SliderView.last_position(2, 16, 3) == 4
    assert SliderView.position(5, 2, 16, 3) == 1
    assert SliderView.position(7, 2, 16, 3) == 2
    assert SliderView.position(16, 2, 16, 3) == 4
    assert SliderView.position(-5, 2, 16, 3) == 0
    # halfway between two steps goes up, whatever the step
    assert SliderView.position(1, 0, 10, 2) == 1
    assert SliderView.position(3, 0, 10, 2) == 2
    # a maximum below the minimum leaves one step, the minimum
    assert SliderView.last_position(5, 0, 1) == 0
    assert SliderView.position(3, 5, 0, 1) == 0
    with pytest.raises(ValueError, match="step"):
        SliderView(step=0)


@define_view
class _LimitedMainView(MainView):
    count: SliderView = child(SliderView, value=20)
    number: SliderView = child(SliderView, maximum=20, value=15)
    summary: LabelView = child(LabelView)
    #: each text that `summary` was given
    shown: ClassVar[list[str]] = []

    @reactive
    def _limit(self) -> None:
        self.number.maximum = self.count.value

    @reactive
    def _show(self) -> None:
        self.summary.text = f"{self.number.value} of {self.number.maximum}"
        self.shown.append(self.summary.text)


@define_view
class _LimitedStudy(MainView):
    number: SliderView = child(SliderView, minimum=5, maximum=20, value=15)
    span: RangeSliderView = child(RangeSliderView, minimum=5, maximum=20)
    share: FloatRangeSliderView = child(FloatRangeSliderView)


# small numbers, so that values halfway between two steps come often
@given(st.integers(-30, 30), st.integers(-30, 30), st.integers(-30, 30), st.integers(1, 8))
def test_a_slider_s_handle_is_at_the_step_in_range_nearest_any_value(
    value: int, minimum: int, maximum: int, step: int
) -> None:
    last = SliderView.last_position(minimum, maximum, step)
    position = SliderView.position(value, minimum, maximum, step)
    assert 0 <= position <= last
    assert minimum + last * step <= max(minimum, maximum)

    def distance(at: int) -> int:
        return abs(value - (minimum + at * step))

    # no step in range is nearer, and of two as near, the higher one
    for other in (position - 1, position + 1):
        if 0 <= other <= last:
            assert distance(position) < distance(other) or (
                distance(position) == distance(other) and position > other
            )


# tenths of a unit: small numbers, so that values halfway between two steps come often
@given(st.integers(-30, 30), st.integers(-30, 30), st.integers(-30, 30), st.integers(1, 8))
@example(1, 0, 3, 1)  # 0.3 // 0.1 is 2.0 in floats: the last step lost
@example(3, 0, 3, 1)  # 3 * 0.1 is 0.30000000000000004 in floats
@example(1, 0, 10, 2)  # halfway between two steps: goes up
def test_a_decimal_slider_steps_as_a_whole_number_slider_does_in_tenths(
    value: int, minimum: int, maximum: int, step: int
) -> None:
    decimal_range = (minimum / 10, maximum / 10, step / 10)
    last = SliderView.last_position(minimum, maximum, step)
    position = SliderView.position(value, minimum, maximum, step)

    assert FloatSliderView.last_position(*decimal_range) == last
    assert FloatSliderView.position(value / 10, *decimal_range) == position
    expected = (minimum + position * step) / 10
    assert FloatSliderView.value_at(position, minimum / 10, step / 10) == expected


@pytest.mark.parametrize(
    ("value", "minimum", "step", "text"),
    [
        (0.5, 0.0, 0.25, "0.50"),  # the step's decimals, at every step
        (1.0, 0.0, 0.1, "1.0"),
        (0.15, 0.05, 0.1, "0.15"),  # the minimum's, when it has more
        (0.00002, 0.0, 1e-05, "0.00002"),  # a float that `str` writes with an exponent
        (2e16, 0, 1e16, "20000000000000000"),  # no decimals
    ],
)
def test_a_decimal_slider_shows_the_same_decimals_at_every_step(
    value: float, minimum: float, step: float, text: str
) -> None:
    assert FloatSliderView.shown_text(value, minimum, step) == text


def test_a_decimal_slider_counts_steps_across_the_widest_range_of_floats() -> None:
    # more digits than `decimal`'s default context holds: it would refuse to divide
    assert FloatSliderView.last_position(0.0, 1e30, 1.0) == 10**30


@pytest.mark.parametrize("field", ["value", "minimum", "maximum", "step"])
@pytest.mark.parametrize("number", [math.nan, math.inf, -math.inf])
def test_a_decimal_slider_refuses_a_number_that_is_not_finite(field: str, number: float) -> None:
    view = FloatSliderView()
    with pytest.raises(ValueError, match=field):
        setattr(view, field, number)


@pytest.mark.parametrize("step", [0.0, -0.1])
def test_a_decimal_slider_refuses_a_step_that_is_not_positive(step: float) -> None:
    with pytest.raises(ValueError, match="positive"):
        FloatSliderView(step=step)


# small positions, so that the handles often meet or cross
@given(
    st.integers(0, 4), st.integers(0, 3), st.integers(0, 2), st.integers(-1, 9), st.integers(-1, 9)
)
@example(2, 2, 2, 5, 4)  # the low handle moved past the high one: stops on it
@example(2, 2, 2, 2, 1)  # the high handle moved below the low one: stops on it
@example(2, 2, 2, 5, 1)  # both moved, crossed, as a stale page posts them: in order
def test_a_range_slider_s_handles_stop_on_each_other_and_on_steps_in_range(
    was_low: int, gap: int, beyond: int, low: int, high: int
) -> None:
    was_high, last = was_low + gap, was_low + gap + beyond
    # positions as the widgets give them: in range
    low, high = (min(max(0, position), last) for position in (low, high))
    current = 10 + 5 * was_low, 10 + 5 * was_high

    moved = RangeSliderView.moved(current, (low, high), 10, 10 + 5 * last, 5)

    positions = RangeSliderView.positions(moved, 10, 10 + 5 * last, 5)
    assert [10 + 5 * position for position in positions] == list(moved)  # on steps
    if low <= high:
        assert positions == (low, high)
    elif high == was_high:
        assert positions == (high, high)
    elif low == was_low:
        assert positions == (low, low)
    else:
        assert positions == (high, low)


@pytest.mark.parametrize(
    ("view_type", "field", "value", "message"),
    [
        (RangeSliderView, "value", (5, 1), "low end is above its high end"),
        (RangeSliderView, "value", (1, 2, 3), "not two ends"),
        (RangeSliderView, "step", 0, "positive"),
        (FloatRangeSliderView, "value", (0.0, math.nan), "not finite"),
        (FloatRangeSliderView, "value", (math.inf, math.inf), "not finite"),
        (FloatRangeSliderView, "step", -0.5, "positive"),
    ],
)
def test_a_range_slider_refuses_a_range_crossed_misshapen_or_not_finite_or_a_bad_step(
    view_type: type[RangeSliderView], field: str, value: object, message: str
) -> None:
    view = view_type()
    before = getattr(view, field)
    with pytest.raises(ValueError, match=message):
        setattr(view, field, value)
    assert getattr(view, field) == before


@pytest.mark.parametrize(
    ("slider", "value"),
    [
        (SliderView(minimum=5, maximum=20, value=8), 3),
        (SliderView(minimum=5, maximum=20, value=8), 21),
        (FloatSliderView(minimum=0.5, maximum=2.0, value=1.0), 2.0001),
        (RangeSliderView(minimum=5, maximum=20, value=(6, 9)), (3, 9)),
        (RangeSliderView(minimum=5, maximum=20, value=(6, 9)), (6, 21)),
        (FloatRangeSliderView(minimum=0.5, maximum=2.0, value=(1.0, 1.5)), (0.4, 1.5)),
    ],
)
def test_a_slider_refuses_a_value_out_of_its_limits_from_code(
    slider: SliderView, value: Any
) -> None:
    before = slider.value

    with pytest.raises(ValueError, match="the slider goes from"):
        slider.value = value

    assert slider.value == before
    with pytest.raises(ValueError, match="the slider goes from"):
        type(slider)(minimum=slider.minimum, maximum=slider.maximum, value=value)


def test_a_slider_takes_its_limits_a_value_between_two_steps_and_a_rounding_error() -> None:
    view = FloatSliderView(maximum=0.3)
    # the last two are 0.30000000000000004 and -5.551115123125783e-17
    for value in (0.0, 0.3, 0.14, 3 * 0.1, 0.3 - 3 * 0.1):
        view.value = value
        assert view.value == value


def test_a_limit_with_a_rounding_error_moves_both_ends_of_a_range() -> None:
    third = 3 * 0.1  # 0.30000000000000004, just above the high end
    view = _LimitedStudy()
    view.share.value = (0.1, 0.3)
    data = view.state_data()

    view.share.minimum = third
    assert view.share.value == (third, third)

    data["share"]["minimum"] = third
    view.load_state_data(data)
    assert view.share.value == (third, third)


def test_a_study_opens_without_a_warning_on_a_value_with_a_rounding_error(
    caplog: pytest.LogCaptureFixture,
) -> None:
    view = _LimitedStudy()
    view.share.maximum = 0.3
    view.share.value = (0.1, 3 * 0.1)

    view.load_state_data(view.state_data())

    assert view.share.value == (0.1, 0.3)
    assert caplog.messages == []


def test_a_slider_of_large_decimals_refuses_a_value_a_step_out_of_its_limits() -> None:
    start = 1.7e9  # a time in seconds
    with pytest.raises(ValueError, match="the slider goes from"):
        FloatSliderView(minimum=start, maximum=start + 100, step=1.0, value=start + 101)


def test_a_slider_built_without_a_value_starts_within_its_limits() -> None:
    assert SliderView(minimum=5).value == 5
    assert SliderView(minimum=-9, maximum=-2).value == -2
    assert SliderView(minimum=-9).value == 0
    assert FloatSliderView(minimum=0.5).value == 0.5
    assert RangeSliderView(minimum=5, maximum=20).value == (5, 20)
    assert FloatRangeSliderView(minimum=0.2, maximum=3.0).value == (0.2, 1.0)


def test_a_slider_s_value_moves_with_a_limit_that_leaves_it_out() -> None:
    count, hours = SliderView(maximum=20, value=15), RangeSliderView(maximum=23, value=(8, 18))

    count.maximum, hours.maximum = 10, 12
    assert (count.value, hours.value) == (10, (8, 12))
    hours.minimum = 9
    assert hours.value == (9, 12)

    opacity, share = FloatSliderView(value=0.8), FloatRangeSliderView(value=(0.2, 0.8))
    opacity.maximum, share.minimum = 0.5, 0.4
    assert (opacity.value, share.value) == (0.5, (0.4, 0.8))

    # both limits moved past the value, one after the other
    count.minimum = 30
    assert count.value == 30
    count.maximum = 40
    assert count.value == 30


def test_a_slider_s_new_limit_reaches_the_reactive_methods_with_the_value_that_fits_it() -> None:
    main_view = _LimitedMainView()
    start_reactions(main_view)
    assert main_view.summary.text == "15 of 20"
    main_view.shown.clear()

    main_view.count.value = 10  # `_limit` sets the slider's maximum

    assert main_view.shown == ["10 of 10"]


def test_a_study_opens_and_new_starts_with_limits_that_leave_the_other_s_value_out() -> None:
    view = _LimitedStudy()
    wide = view.state_data()
    view.number.maximum = 10
    narrow = view.state_data()
    assert view.number.value == 10

    view.load_state_data(wide)
    assert (view.number.value, view.number.maximum) == (15, 20)
    view.load_state_data(narrow)
    assert (view.number.value, view.number.maximum) == (10, 10)
    view.reset_state()
    assert (view.number.value, view.number.maximum) == (15, 20)

    # a file saved before the app had the value takes a new study's, within the file's limits
    del narrow["number"]["value"]
    view.load_state_data(narrow)
    assert (view.number.value, view.number.maximum) == (10, 10)


def test_open_moves_a_saved_value_within_the_slider_s_limits_and_logs_it(
    caplog: pytest.LogCaptureFixture,
) -> None:
    view = _LimitedStudy()
    data = view.state_data()
    data["number"]["value"], data["span"]["value"] = 3, [3, 9]

    view.load_state_data(data)

    assert (view.number.value, view.span.value) == (5, (5, 9))
    assert caplog.messages == [
        "Cannot restore SliderView.value: 3 is out of its limits",
        "Cannot restore RangeSliderView.value: (3, 9) is out of its limits",
    ]


def test_a_range_slider_takes_its_ends_as_a_pair_and_a_decimal_one_as_floats() -> None:
    view = RangeSliderView(value=[2, 4])  # type: ignore[arg-type]  # ty: ignore[invalid-argument-type]
    decimal = FloatRangeSliderView(minimum=0, maximum=3, step=0.5, value=[1, 2])  # type: ignore[arg-type]  # ty: ignore[invalid-argument-type]

    assert view.value == (2, 4)
    assert decimal.value == (1.0, 2.0)
    assert all(isinstance(end, float) for end in decimal.value)
    assert FloatRangeSliderView.positions((0.75, 2.6), 0.0, 3.0, 0.5) == (2, 5)


@pytest.mark.parametrize(
    ("index", "day", "expected"),
    [
        (1, 10, (5, 10)),  # after the start: kept
        (1, 3, (3, 3)),  # an end before the start: the start follows it
        (0, 20, (20, 20)),  # a start after the end: the end follows it
        (0, None, (None, 15)),  # emptied: open on that side
    ],
)
def test_a_date_range_end_set_past_the_other_moves_the_other_to_it(
    index: int, day: int | None, expected: tuple[int | None, int | None]
) -> None:
    def date(of_month: int | None) -> datetime.date | None:
        return None if of_month is None else datetime.date(2014, 9, of_month)

    value = DateRangeInputView.with_end((date(5), date(15)), index, date(day))

    assert value == (date(expected[0]), date(expected[1]))


def test_a_date_range_is_open_on_either_side_but_can_t_end_before_it_starts() -> None:
    view = DateRangeInputView(value=[None, FIRST_DAY])  # type: ignore[arg-type]
    assert view.value == (None, FIRST_DAY)
    with pytest.raises(ValueError, match="starts after it ends"):
        view.value = (FIRST_DAY + datetime.timedelta(days=1), FIRST_DAY)
    with pytest.raises(ValueError, match="not two ends"):
        view.value = (FIRST_DAY,)  # type: ignore[assignment]


def test_ranges_are_saved_and_a_study_with_a_damaged_one_is_refused(tmp_path: Path) -> None:
    saved = RangesMainView()
    saved.hours.value = (3, 9)
    saved.distance.value = (1.0, 2.5)
    saved.days.value = (FIRST_DAY, FIRST_DAY + datetime.timedelta(days=6))
    path = tmp_path / "ranges.ranges"
    saved.save_state(path)
    loaded = RangesMainView()
    loaded.load_state(path)
    assert (loaded.hours.value, loaded.distance.value, loaded.days.value) == (
        saved.hours.value,
        saved.distance.value,
        saved.days.value,
    )

    for field, damaged in (
        ("hours", [9, 3]),
        ("hours", [3]),
        ("distance", [1.0, "x"]),
        ("days", ["2014-09-07", "2014-09-01"]),
        ("days", ["2014-09-01"]),
    ):
        data = saved.file_data()
        data["views"][field]["value"] = damaged
        path.write_text(json.dumps(data))
        view = RangesMainView()
        before = (view.hours.value, view.distance.value, view.days.value)
        with pytest.raises(InvalidStateError, match="doesn't match this application"):
            view.load_state(path)
        assert (view.hours.value, view.distance.value, view.days.value) == before, damaged


@pytest.mark.parametrize(
    "view_type", [SliderView, FloatSliderView, RangeSliderView, FloatRangeSliderView]
)
def test_a_slider_refuses_more_steps_than_a_backend_counts_unless_its_step_comes_first(
    view_type: type[SliderView],
) -> None:
    with pytest.raises(ValueError, match="more than 2147483647"):
        view_type(maximum=2**40)
    view = view_type(maximum=2**40, step=2**10)
    with pytest.raises(ValueError, match="Set a larger step first"):
        view.step = 1
    view.maximum = 10  # a smaller range first: then the step
    view.step = 1
    assert view.step == 1
    assert view_type(maximum=MAX_SLIDER_STEPS, step=1).maximum == MAX_SLIDER_STEPS


def test_a_metric_badge_points_the_way_its_figure_changed() -> None:
    assert MetricView.badge(2, "since yesterday") == "↑ 2 since yesterday"
    assert MetricView.badge(-1.5, "") == "↓ 1.5"
    assert MetricView.badge(0, "today") == "→ 0 today"
    # a float's own noise and a large count read as written
    assert MetricView.badge(0.1 + 0.2, "") == "↑ 0.3"
    assert MetricView.badge(1_000_000.0, "") == "↑ 1000000"


@pytest.mark.parametrize(
    ("better", "signs"),
    [(Better.HIGHER, (1, -1, 0)), (Better.LOWER, (-1, 1, 0)), (Better.NEITHER, (0, 0, 0))],
)
def test_a_metric_colors_a_change_by_the_way_its_figure_is_better(
    better: Better, signs: tuple[int, int, int]
) -> None:
    # a rise, a fall, no change: 1 is green, -1 red, 0 gray
    assert tuple(MetricView.badge_sign(delta, better) for delta in (2, -0.5, 0)) == signs


@pytest.mark.parametrize(
    ("delta", "spec", "expected"),
    [
        (1 / 3, ".1f", "↑ 0.3"),
        (-1 / 3, ".2f", "↓ 0.33"),
        (0, ".1f", "→ 0.0"),
        (-0.001, ".1f", "↓ 0.0"),
        (1234.5, ",.2f", "↑ 1,234.50"),
        (0.125, ".1%", "↑ 12.5%"),
    ],
)
def test_a_metric_formats_its_change_without_changing_its_direction(
    delta: float, spec: str, expected: str
) -> None:
    assert MetricView.badge(delta, "since yesterday", spec) == f"{expected} since yesterday"


@pytest.mark.parametrize(
    "spec",
    [
        "not a format",
        ".2q",
        "d",
        "1001.1f",
        ".1001f",
        "\u0661\u0660\u0660\u0661.1f",  # Python accepts decimal digits outside ASCII too
        "0" * 65 + ".1f",
    ],
)
def test_a_metric_refuses_an_invalid_or_excessive_format(spec: str) -> None:
    with pytest.raises(ValueError, match="format"):
        MetricView(delta_format=spec)
    view = MetricView(delta_format=".1f")
    with pytest.raises(ValueError, match="format"):
        view.delta_format = spec
    assert MetricView.badge(1 / 3, "", view.delta_format) == "↑ 0.3"


def test_a_study_s_metric_format_even_excessive_is_left_to_the_app(tmp_path: Path) -> None:
    view = JobsMainView()
    data = JobsMainView().file_data()
    data["views"]["summary"]["running"].update(value="999", delta_format="1001.1f")
    path = tmp_path / "excessive.jobs"
    path.write_text(json.dumps(data))

    view.load_state(path)  # an older study, which saved the format

    running = view.summary.running
    assert (running.value, running.delta_format) == ("999", ".15g")


@pytest.mark.parametrize("spec", ["1000.1f", ".1000f", "0" * 61 + ".1f"])
def test_a_metric_accepts_formats_at_the_size_limits(spec: str) -> None:
    view = MetricView(delta=1.25, delta_format=spec)
    assert MetricView.badge(1.25, "", view.delta_format) == "↑ " + format(1.25, spec)


def test_unstructure_serializes_a_string_choice_as_itself() -> None:
    view = _RadioMainView()
    view.radio.value = "b"
    data = CONVERTER.unstructure(view)
    assert data["radio"]["value"] == "b"

    view.radio.value = None
    assert CONVERTER.unstructure(view)["radio"]["value"] is None


class _Edge(enum.Enum):
    ROUND = 1
    SHARP = 2


@define_view
class _EdgeComboBoxView(ComboBoxView[_Edge]):
    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.values = {"Round": _Edge.ROUND, "Sharp": _Edge.SHARP}


@define_view
class _SizeComboBoxView(ComboBoxView[float]):
    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.values = {"Small": 0.5, "Large": 2.0}


def test_a_choice_is_saved_by_a_key_its_label_in_another_language_still_loads() -> None:
    edge, size = _EdgeComboBoxView(), _SizeComboBoxView()
    edge.value, size.value = _Edge.SHARP, 2.0
    # an enum by its member's name, anything else by its position
    assert (edge.serialize_value(), size.serialize_value()) == ("SHARP", "1")
    assert edge.options == [("ROUND", "Round"), ("SHARP", "Sharp")]

    edge.values = {"Arrondi": _Edge.ROUND, "Vif": _Edge.SHARP}
    size.values = {"Petit": 0.5, "Grand": 2.0}

    assert edge.deserialize_value("SHARP") is _Edge.SHARP
    assert size.deserialize_value("1") == 2.0


def test_a_choice_saved_by_its_label_still_loads() -> None:
    """Older state files saved a choice by its label."""
    edge = _EdgeComboBoxView()

    assert edge.deserialize_value("Sharp") is _Edge.SHARP


def test_save_and_load_state_round_trip_preserves_renderer_bindings(tmp_path: Path) -> None:
    view = _RadioMainView()
    view.is_enabled = False
    view.status_bar.message = "hi"
    view.radio.value = "b"

    filepath = tmp_path / "state.json"
    view.save_state(filepath)
    assert view.state_filepath == filepath

    fresh = _RadioMainView()
    status_bar_before = fresh.status_bar
    assert fresh.radio.value is None  # fresh view, nothing selected yet

    fresh.load_state(filepath)

    assert not fresh.is_enabled
    assert fresh.status_bar.message == ""  # a passing message, which no timer would clear
    assert fresh.status_bar is status_bar_before
    assert fresh.radio.value == "b"
    assert fresh.state_filepath == filepath
    assert fresh.title == "Radio"  # frozen field untouched


def test_a_status_bar_s_message_saved_by_an_older_version_is_not_shown_again(
    tmp_path: Path,
) -> None:
    filepath = tmp_path / "state.json"
    _RadioMainView().save_state(filepath)
    saved = json.loads(filepath.read_text())
    assert "message" not in json.dumps(saved["views"]["status_bar"])
    saved["views"]["status_bar"]["message"] = "Saved to state.json"
    filepath.write_text(json.dumps(saved))
    opened = _RadioMainView()

    opened.load_state(filepath)

    assert opened.status_bar.message == ""


@pytest.mark.parametrize("action", ["new", "open"])
def test_a_status_bar_s_zone_is_not_part_of_the_study(action: str, tmp_path: Path) -> None:
    view = ZonesMainView()
    view._mark_saved()  # noqa: SLF001 (as the app's start does)
    progress = view.zones.progress
    progress.value = 55

    assert not view.has_unsaved_changes()

    view.save_state(tmp_path / "state.json")
    progress.value = 70
    if action == "new":
        view.reset_state()
    else:
        view.load_state(tmp_path / "state.json")

    assert progress.value == 70  # what the app does now, not when the study was saved


@pytest.mark.parametrize("action", ["new", "open"])
def test_new_and_open_clear_the_messages_shown(action: str, tmp_path: Path) -> None:
    view = ReportMainView()
    filepath = tmp_path / "state.json"
    view.save_state(filepath)
    statuses = [view.status_bar, view.router.report.status]
    for status in statuses:
        status.timeout = 0  # shown until the next message, or the study replaced
        status.show_message("Run 3 ended")

    if action == "new":
        view.reset_state()
    else:
        view.load_state(filepath)

    assert [status.message for status in statuses] == ["", ""]


def _named_study(tmp_path: Path) -> tuple[_NamedStudyMainView, Path]:
    """Build a started view showing Bob's study, and save Alice's study in a file."""
    view = _NamedStudyMainView()
    view.status_bar.timeout = 0
    start_reactions(view)
    alice = tmp_path / "alice.named"
    view.name.text = "Alice"
    view.save_state(alice)
    view.name.text = "Bob"
    assert view.status_bar.message == "Study of Bob"
    return view, alice


@pytest.mark.parametrize("action", ["new", "open"])
def test_new_and_open_show_the_message_of_a_reactive_method_reading_a_changed_value(
    tmp_path: Path, action: str
) -> None:
    view, alice = _named_study(tmp_path)

    if action == "new":
        view.reset_state()
    else:
        view.load_state(alice)

    assert view.status_bar.message == ("Study of Untitled" if action == "new" else "Study of Alice")


def test_a_reactive_method_doesn_t_show_its_message_again_for_an_unchanged_value(
    tmp_path: Path,
) -> None:
    view, alice = _named_study(tmp_path)
    view.load_state(alice)
    view.status_bar.show_message("Saved")

    view.load_state(alice)  # the same name: show a message for each Open from `loaded`

    assert view.status_bar.message == ""


@pytest.mark.parametrize("action", ["new", "open"])
def test_a_reactive_method_reading_the_message_runs_once_on_the_study_opened(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, action: str
) -> None:
    # New sets the timeout back to 3 s: no timer left running after the test
    monkeypatch.setattr("composeui.core._views.content.threading.Timer", _HeldTimer)
    view, alice = _named_study(tmp_path)
    view.status_bar.show_message("Saved")
    view.seen.runs = []

    if action == "new":
        view.reset_state()
    else:
        view.load_state(alice)

    name = "Untitled" if action == "new" else "Alice"
    assert view.seen.runs == [(f"Study of {name}", name)]


@pytest.mark.parametrize("action", ["new", "open"])
def test_the_timer_of_a_message_cleared_by_new_or_open_leaves_the_next_one(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, action: str
) -> None:
    timers: list[_HeldTimer] = []

    def held_timer(interval: float, function: Callable[[], None]) -> _HeldTimer:
        timers.append(_HeldTimer(interval, function))
        return timers[-1]

    monkeypatch.setattr("composeui.core._views.content.threading.Timer", held_timer)
    view = _RadioMainView()
    filepath = tmp_path / "state.radio"
    view.save_state(filepath)
    view.status_bar.show_message("Run 3 ended")
    if action == "new":
        view.reset_state()
    else:
        view.load_state(filepath)
    view.status_bar.message = "Run 4 started"  # e.g. by a callback of `loaded`

    timers[0].fire()  # the cleared message's timeout passes

    assert view.status_bar.message == "Run 4 started"


def test_save_state_does_not_crash_with_a_live_status_bar_timer(tmp_path: Path) -> None:
    view = _RadioMainView()
    view.status_bar.show_message("hi")  # starts a live threading.Timer
    try:
        filepath = tmp_path / "state.json"
        view.save_state(filepath)  # must not raise TypeError: Timer not JSON serializable
        assert '"_timer"' not in filepath.read_text()
    finally:
        if view.status_bar._timer is not None:  # noqa: SLF001 (the timer the test stops, which no API reaches)
            view.status_bar._timer.cancel()  # noqa: SLF001 (the timer the test stops, which no API reaches)


def test_load_state_warns_and_clears_value_when_label_no_longer_exists(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    saved = _RadioMainView()
    saved.radio.value = "b"
    filepath = tmp_path / "state.json"
    saved.save_state(filepath)

    fresh = _RadioMainView()
    fresh.radio.values = {"a": "a"}  # "b" option no longer exists
    with caplog.at_level(logging.WARNING, logger="COMPOSEUI_VIEW"):
        fresh.load_state(filepath)

    assert fresh.radio.value is None
    assert any("_StrRadioGroupView.value" in record.message for record in caplog.records)


class _Base(enum.Enum):
    B02512 = 1
    B02598 = 2
    B02617 = 3
    B02682 = 4


_BASES = {
    "Unter": _Base.B02512,
    "Hinter": _Base.B02598,
    "Weiter": _Base.B02617,
    "Schmecken": _Base.B02682,
}


@define_view
class _BasesView(MultiComboBoxView[_Base]):
    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.values = dict(_BASES)


@define_view
class _BasesMainView(MainView):
    app_title = "Bases"
    extension = ".bases"

    bases: _BasesView = Factory(_BasesView)

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.bases.selected = [_Base.B02598]


def test_a_choice_of_several_keeps_the_order_of_its_values_each_once() -> None:
    view = CheckListView[str](values={"a": "a", "b": "b", "c": "c"}, selected=["c", "a", "c"])
    assert view.selected == ["a", "c"]

    view.selected = ["b", "a"]
    assert view.selected == ["a", "b"]
    with pytest.raises(ValueError, match="not one of the available values"):
        view.selected = ["a", "z"]
    assert view.selected == ["a", "b"]
    with pytest.raises(ValueError, match="not one of the available values"):
        CheckListView[str](values={"a": "a"}, selected=["z"])


def test_new_values_drop_the_selected_values_they_no_longer_hold() -> None:
    view = CheckListView[str](values={"a": "a", "b": "b", "c": "c"}, selected=["a", "c"])

    view.values = {"c": "c", "d": "d"}

    assert view.selected == ["c"]


def test_the_search_shows_the_choices_whose_label_holds_it_and_check_all_checks_only_those() -> (
    None
):
    view = _BasesView(search=" ER ")  # in any case, without the spaces around
    view.selected = [_Base.B02598]
    assert view.shown_options == [("B02512", "Unter"), ("B02598", "Hinter"), ("B02617", "Weiter")]
    assert view.shown.all_checked is None  # "Hinter" alone checked: partly

    assert view.check_all(is_checked=True)
    assert view.selected == [_Base.B02512, _Base.B02598, _Base.B02617]
    assert view.shown.all_checked is True

    view.search = "schm"
    assert view.shown.all_checked is False
    assert view.check_all(is_checked=True)
    view.search = ""
    assert view.check_all(is_checked=False)  # a search hiding none: all of them
    assert view.selected == []
    assert not view.check_all(is_checked=False)

    view.search = "nothing"
    assert (view.shown.options, view.shown.all_checked) == ([], False)


@pytest.mark.parametrize(
    ("selected", "summary"),
    [
        ([], "None"),
        ([_Base.B02617], "Weiter"),
        ([_Base.B02512, _Base.B02617], "2 selected"),
        (list(_BASES.values()), "All"),
    ],
)
def test_a_closed_multi_combobox_shows_the_choice_s_label_all_or_how_many(
    selected: list[_Base], summary: str
) -> None:
    view = _BasesView()
    view.selected = selected

    assert view.summary == summary


def test_a_choice_of_several_is_saved_by_its_keys_and_reset_to_the_app_s(tmp_path: Path) -> None:
    saved = _BasesMainView()
    saved.bases.selected = [_Base.B02512, _Base.B02682]
    filepath = tmp_path / "bases.json"
    saved.save_state(filepath)
    assert json.loads(filepath.read_text())["views"]["bases"]["selected"] == ["B02512", "B02682"]

    fresh = _BasesMainView()
    fresh.bases.values = {"Unter (in another language)": _Base.B02512, "Hinter": _Base.B02598}
    fresh.load_state(filepath)  # B02682 no longer a choice
    assert fresh.bases.selected == [_Base.B02512]

    fresh.reset_state()
    assert fresh.bases.values == _BASES
    assert fresh.bases.selected == [_Base.B02598]


@pytest.mark.parametrize("damaged", [5, None, {"B02512": 1}, ["B02512", 5], [["B02512"]]])
def test_a_study_whose_choice_of_several_isn_t_a_list_of_keys_is_refused(
    tmp_path: Path, damaged: object
) -> None:
    saved = _BasesMainView()
    data = saved.file_data()
    data["views"]["bases"]["selected"] = damaged
    filepath = tmp_path / "damaged.bases"
    filepath.write_text(json.dumps(data))
    view = _BasesMainView()

    with pytest.raises(InvalidStateError, match="doesn't match this application"):
        view.load_state(filepath)

    assert view.bases.selected == [_Base.B02598]


@define_view
class _StudyMainView(MainView):
    app_title = "Study"
    extension = ".study"

    radio: _StrRadioGroupView = Factory(_StrRadioGroupView)
    note: InputView = Factory(InputView)
    heading: LabelView = Factory(LabelView)

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        # set up after construction, not attrs defaults: a reset must restore these too
        self.radio.value = "a"
        self.note.text = "initial note"


@define_view
class _NextStudyMainView(_StudyMainView):
    """`_StudyMainView` at a new `state_version`, with no change of its state to upgrade."""

    state_version = 2


@define_view
class _RemarkStudyMainView(MainView):
    """The next version of `_StudyMainView`'s state: its `note` renamed `remark`."""

    extension = ".study"
    state_version = 2

    remark: InputView = Factory(InputView)

    @override
    def migrate_state(self, data: Any, version: int) -> Any:
        if version < 2:
            data["remark"] = data.pop("note")
        return data


def _leaves(value: Any) -> Iterator[tuple[Any, Any]]:
    """Get where each text, number and boolean of a state is: its container and key.

    Not a values group's: its options are the app's, and a value not among them is
    dropped (see `test_load_state_warns_and_clears_value_when_label_no_longer_exists`).
    """
    if isinstance(value, dict) and "values" in value:
        return
    items = value.items() if isinstance(value, dict) else enumerate(value)
    for key, item in items:
        if isinstance(item, (dict, list)):
            yield from _leaves(item)
        elif isinstance(item, (bool, int, float, str)):
            yield value, key


def _changed(data: st.DataObject, value: Any) -> Any:
    """Draw a value of the type of `value`."""
    if isinstance(value, bool):
        return data.draw(st.booleans())
    if isinstance(value, int):
        return data.draw(st.integers(-1000, 1000))
    if isinstance(value, float):
        return data.draw(st.floats(-1e6, 1e6))
    return data.draw(st.text(max_size=8))


@pytest.mark.parametrize(
    "main_view_type",
    [
        BookingMainView,
        DataFileMainView,
        EditableTableMainView,
        FiltersMainView,
        HorizontalMainView,
        RunMainView,
        SiteMainView,
        ToolBarMainView,
        _RadioMainView,
    ],
)
@given(data=st.data())
def test_any_state_a_view_takes_is_saved_and_opened_unchanged(
    main_view_type: type[MainView], data: st.DataObject
) -> None:
    view = main_view_type()
    state = view.state_data()
    # a few values: one of a closed set (an enum's, a date) more often makes it refused
    leaves = list(_leaves(state))
    for index in data.draw(st.sets(st.integers(0, len(leaves) - 1), max_size=4)):
        container, key = leaves[index]
        container[key] = _changed(data, container[key])
    try:
        view.load_state_data(state)
    except InvalidStateError:
        reject()  # e.g. a date that isn't one: refused, as `load_state` refuses its file
    saved = json.loads(json.dumps(view.file_data()))
    assert saved["views"] == json.loads(json.dumps(state))  # loaded as it was

    opened = main_view_type()
    opened.load_state_data(opened.state_data_from_file(saved))
    assert opened.state_data() == saved["views"]


@define_view
class _NoteMainView(MainView):
    note: LabelView = child(LabelView)


def test_a_label_s_role_stays_out_of_the_state_as_its_text_does() -> None:
    view = _NoteMainView()
    view.note.role = TextRole.ERROR

    opened = _NoteMainView()
    opened.load_state_data(view.state_data())

    assert opened.note.role is TextRole.BODY


def test_a_study_file_holds_its_versions_and_an_older_one_is_upgraded(tmp_path: Path) -> None:
    view = _StudyMainView()
    view.note.text = "kept"
    filepath = tmp_path / "old.study"
    view.save_state(filepath)

    data = json.loads(filepath.read_text())
    assert (data["composeui"], data["app"]) == ({"format": STATE_FORMAT}, {"version": 1})
    remark = _RemarkStudyMainView()
    remark.load_state(filepath)
    assert remark.remark.text == "kept"
    # without `migrate_state`, the state loads as it is
    unchanged = _NextStudyMainView()
    unchanged.load_state(filepath)
    assert unchanged.note.text == "kept"


def test_a_study_file_from_before_the_versions_opens_as_their_first(tmp_path: Path) -> None:
    filepath = tmp_path / "unversioned.study"
    filepath.write_text('{"note": {"text": "from before"}}')

    view = _RemarkStudyMainView()
    view.load_state(filepath)

    assert view.remark.text == "from before"


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"app": {"version": 2}}, "saved by a newer version of this application"),
        ({"composeui": {"format": STATE_FORMAT + 1}}, "saved by a newer version of ComposeUI"),
        ({"app": {"version": 0}}, r"isn't a valid \.study file"),
        ({"app": {"version": "1"}}, r"isn't a valid \.study file"),
        ({"composeui": {"format": True}}, r"isn't a valid \.study file"),
        ({"composeui": 1}, r"isn't a valid \.study file"),
        ({"app": None}, r"isn't a valid \.study file"),
    ],
)
def test_a_study_file_of_a_newer_or_unknown_version_is_refused(
    tmp_path: Path, change: dict[str, Any], message: str
) -> None:
    view = _StudyMainView()
    filepath = tmp_path / "other.study"
    view.save_state(filepath)
    data = json.loads(filepath.read_text())
    data["views"]["note"]["text"] = "not loaded"
    filepath.write_text(json.dumps({**data, **change}))

    with pytest.raises(InvalidStateError, match=message):
        view.load_state(filepath)

    assert view.note.text == "initial note"


@pytest.mark.parametrize(
    "content",
    [
        "[]",
        '{"composeui": {"format": 1}, "app": {"version": 1}}',
        '{"composeui": {"format": 1}, "app": {"version": 1}, "views": []}',
    ],
)
def test_a_study_file_without_the_views_state_is_refused(tmp_path: Path, content: str) -> None:
    filepath = tmp_path / "other.study"
    filepath.write_text(content)

    with pytest.raises(InvalidStateError, match=r"isn't a valid \.study file"):
        _StudyMainView().load_state(filepath)


def test_a_study_file_its_upgrade_cannot_read_is_refused(tmp_path: Path) -> None:
    filepath = tmp_path / "old.study"
    filepath.write_text('{"composeui": {"format": 1}, "app": {"version": 1}, "views": {}}')
    view = _RemarkStudyMainView()

    with pytest.raises(InvalidStateError, match="doesn't match this application"):
        view.load_state(filepath)  # `migrate_state` finds no `note` to rename

    assert view.state_filepath is None


def test_reset_state_brings_back_a_newly_built_main_view_in_place() -> None:
    view = _StudyMainView()
    radio, note = view.radio, view.note
    seen: list[Optional[str]] = []

    def on_changed(value: Optional[str]) -> None:
        seen.append(value)

    radio.value_changed.connect(on_changed)
    radio.values = {"b": "b", "c": "c"}  # drops "a", which clears the value
    radio.value = "c"
    note.text = "edited"
    view.is_enabled = False
    view.state_filepath = Path("old.study")

    view.reset_state()

    # the same view objects, so renderers bound to them keep working
    assert view.radio is radio
    assert view.note is note
    assert radio.values == {"a": "a", "b": "b"}
    assert radio.value == "a"
    assert note.text == "initial note"
    assert view.is_enabled
    assert view.state_filepath is None
    assert view.title == "Study"  # frozen field untouched
    radio.value_changed.emit("b")  # connections survive the reset
    assert seen == ["b"]


def test_the_new_action_resets_the_main_view() -> None:
    view = _StudyMainView()
    _add_reference_to_signals(view, None)  # what an application does: injects `main_view`
    view.note.text = "edited"

    view.file_menu.new.triggered.emit()

    assert view.note.text == "initial note"


def test_unsaved_changes_are_what_save_would_write_differently() -> None:
    view = _StudyMainView()
    view.status_bar.timeout = 0  # no timer left to clear its message
    view.note.text = "edited"
    assert not view.has_unsaved_changes()  # never started, opened or saved: nothing to lose
    view._mark_saved()  # noqa: SLF001 (as the app's start does)

    # not the user's data: the File menu's text, a dialog, a message, the name of their file
    view.file_menu.new.text = "Fresh"
    view.replace_file.open()
    view.status_bar.show_message("Can't open 'other.study'")
    view.notify("Can't save to 'other.study'", LogType.ERROR)
    view.state_filepath = Path("other.study")
    assert not view.has_unsaved_changes()
    view.note.text = "changed"
    assert view.has_unsaved_changes()
    view.note.text = "edited"  # undone
    assert not view.has_unsaved_changes()


def test_a_message_on_a_page_s_status_bar_is_no_unsaved_change() -> None:
    view = ReportMainView()
    view._mark_saved()  # noqa: SLF001 (as the app's start does)

    view.router.report.status.message = "Saved"

    assert not view.has_unsaved_changes()


@pytest.mark.parametrize("action", ["new", "open"])
def test_new_and_open_ask_before_they_discard_unsaved_changes(action: str, tmp_path: Path) -> None:
    view = _StudyMainView()
    _add_reference_to_signals(view, None)
    study = tmp_path / "saved.study"
    saved = _StudyMainView()
    saved.note.text = "from the file"
    saved.save_state(study)
    view.file_view.filepath = study  # the answer a file dialog would give
    loads: list[str] = []

    def load() -> None:
        view.radio.value = "b"  # part of the study New and Open start: not the user's change
        loads.append(view.note.text)

    view.loaded.connect(load)
    trigger = getattr(view.file_menu, {"new": "new", "open": "open_file"}[action]).triggered
    expected = {"new": "initial note", "open": "from the file"}[action]
    view._mark_saved()  # noqa: SLF001 (as the app's start does)

    view.note.text = "edited"
    trigger.emit()
    assert view.discard_changes.is_visible
    view.discard_changes.reject()
    assert view.note.text == "edited"  # Cancel keeps the study
    assert view.has_unsaved_changes()

    trigger.emit()
    view.discard_changes.accept()
    assert loads == [expected]
    assert not view.has_unsaved_changes()

    view.note.text = expected + " again"
    view.note.text = expected  # nothing left to lose: done at once
    trigger.emit()
    assert not view.discard_changes.is_visible
    assert loads == [expected, expected]


@define_view
class _ViewerMainView(MainView):
    app_title = "Viewer"
    has_file_menu = False

    note: InputView = Factory(InputView)


def test_an_app_without_a_file_menu_never_asks_to_discard_changes() -> None:
    view = _ViewerMainView()
    view._mark_saved()  # noqa: SLF001 (as the app's start does)
    view.note.text = "edited"
    proceeded: list[bool] = []

    view.ask_discard_changes(lambda: proceeded.append(True))

    # the user couldn't save the changes anyway
    assert view.has_unsaved_changes()
    assert proceeded == [True]
    assert not view.discard_changes.is_visible


def test_triggering_a_checkable_action_toggles_it_before_its_callbacks_run() -> None:
    wrap = ActionView(text="Wrap", is_checkable=True)
    plain = ActionView(text="Refresh")
    seen: list[bool] = []
    wrap.triggered.connect(lambda: seen.append(wrap.is_checked))

    wrap.triggered.emit()
    wrap.triggered.emit()
    plain.triggered.emit()

    assert seen == [True, False]
    assert plain.is_checked is False


def test_load_state_restores_values_equal_to_attrs_defaults(tmp_path: Path) -> None:
    """A saved field equal to its attrs default must still be restored on load.

    `_StudyMainView` starts `note.text` at "initial note" (in `__attrs_post_init__`),
    not at `InputView`'s attrs default `""`: a study where the note was emptied must
    load back empty, not with the fresh view's starting text.
    """
    view = _StudyMainView()
    view.note.text = ""  # back to the attrs default, away from the starting state
    filepath = tmp_path / "study.study"
    view.save_state(filepath)  # `radio.is_visible` is saved at its attrs default, True

    loaded = _StudyMainView()
    # like pipeform's Fillet group, hidden at first until its option is picked
    loaded.radio.is_visible = False
    loaded.load_state(filepath)

    assert loaded.note.text == ""
    assert loaded.radio.is_visible is True


def test_ui_text_is_neither_saved_nor_loaded(tmp_path: Path) -> None:
    """Labels and titles come from the app's code and language, not from a study."""
    view = _StudyMainView()
    view.heading.text = "Notes"
    filepath = tmp_path / "study.study"
    view.save_state(filepath)

    data = json.loads(filepath.read_text())
    views = data["views"]
    assert "text" not in views["heading"]
    assert "title" not in views["file_menu"]
    assert "text" not in views["file_menu"]["new"]
    # a file saved before UI text was left out, e.g. in another language
    views["heading"]["text"] = "Remarques"
    views["note"]["text"] = "a note"
    filepath.write_text(json.dumps(data))
    view.load_state(filepath)

    assert view.heading.text == "Notes"
    assert view.note.text == "a note"


def test_a_study_loads_and_resets_the_contents_but_not_the_layout_frame(tmp_path: Path) -> None:
    original = FramedMainView()
    original.row.narrow.selected_rows = [1]
    filepath = tmp_path / "results.frames"
    original.save_state(filepath)
    data = json.loads(filepath.read_text())
    assert "frame" not in data["views"]["row"]
    data["views"]["row"]["frame"] = None
    filepath.write_text(json.dumps(data))

    frame = Frame(title="A different frame")
    reopened = FramedMainView(row=TablesRow(frame=frame))
    reopened.load_state(filepath)
    assert reopened.row.narrow.selected_rows == [1]
    assert reopened.row.frame == frame

    reopened.reset_state()
    assert reopened.row.narrow.selected_rows == []
    assert reopened.row.frame == frame
    frame_attribute = "frame"
    with pytest.raises(attrs.exceptions.FrozenAttributeError):
        setattr(reopened.row, frame_attribute, None)


def test_load_state_failing_halfway_leaves_the_view_unchanged(tmp_path: Path) -> None:
    view = _StudyMainView()
    filepath = tmp_path / "bad.study"
    # `is_enabled` is valid and applied before the file's path fails to convert
    filepath.write_text('{"is_enabled": false, "state_filepath": 5}')

    with pytest.raises(InvalidStateError, match="doesn't match this application"):
        view.load_state(filepath)

    assert view.is_enabled
    assert view.state_filepath is None


@define_view
class _ConfiguredStudyMainView(MainView):
    start: int = attrs.field(metadata={OMIT: True})
    number: FormIntInputView = Factory(FormIntInputView)

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.number.value = self.start

    @override
    def build_initial_view(self) -> _ConfiguredStudyMainView:
        return _ConfiguredStudyMainView(start=self.start)


def test_a_study_opens_with_required_main_view_arguments(tmp_path: Path) -> None:
    original = _ConfiguredStudyMainView(start=3)
    original.number.value = 5
    path = tmp_path / "saved.json"
    original.save_state(path)
    view = _ConfiguredStudyMainView(start=3)

    view.load_state(path)
    assert view.number.value == 5

    bad_path = tmp_path / "bad.json"
    bad_path.write_text('{"is_enabled": false, "number": {"value": "not a number"}}')
    with pytest.raises(InvalidStateError, match="doesn't match this application"):
        view.load_state(bad_path)

    assert view.is_enabled
    assert view.number.value == 5
    assert view.state_filepath == path


@define_view
class _BrokenInitialView(MainView):
    @override
    def build_initial_view(self) -> MainView:
        msg = "the app can't build its initial view"
        raise TypeError(msg)


def test_an_initial_view_build_error_is_not_reported_as_invalid_state(tmp_path: Path) -> None:
    path = tmp_path / "saved.json"
    _BrokenInitialView(is_enabled=False).save_state(path)
    view = _BrokenInitialView()

    with pytest.raises(TypeError, match="the app can't build its initial view"):
        view.load_state(path)

    assert view.is_enabled
    assert view.state_filepath is None


def test_new_uses_the_initial_state_of_a_main_view_with_required_arguments() -> None:
    view = _ConfiguredStudyMainView(start=3)
    view.number.value = 5

    view.reset_state()

    assert view.number.value == 3


def test_new_keeps_task_results_if_the_initial_view_cannot_be_built() -> None:
    view = _BrokenInitialView()

    def calculate(_job: Job[int]) -> int:
        return 42

    task = view.jobs.task(calculate)
    task.start()
    view.jobs.wait()
    assert task.result == 42

    with pytest.raises(TypeError, match="the app can't build its initial view"):
        view.reset_state()

    assert task.result == 42


def test_the_open_action_shows_why_a_state_file_is_rejected(tmp_path: Path) -> None:
    view = _StudyMainView()
    view.status_bar.timeout = 0  # no auto-clear timer left running after the test
    _add_reference_to_signals(view, None)
    filepath = tmp_path / "bad.study"
    filepath.write_text("{not json")
    view.file_view.filepath = filepath  # the answer a file dialog would give

    view.file_menu.open_file.triggered.emit()

    assert view.notification.message == "Can't open 'bad.study': it isn't a valid .study file."


def test_a_table_selects_only_one_of_its_rows_and_keeps_it_through_new_rows() -> None:
    table = HorizontalMainView().tables.narrow
    table.selected_rows = [2]

    for rows in ([3], [0, 0], [0, 1]):  # past the end, twice, or several rows
        with pytest.raises(ValueError, match="selected_rows"):
            table.selected_rows = rows
    assert table.selected_rows == [2]

    # East moved to the end, past the replaced rows' last index
    table.rows = [["West"], ["South"], ["Centre"], ["East"]]
    assert table.selected_rows == [3]
    # twice: either could be the one selected
    table.rows = [["East"], ["East"]]
    assert table.selected_rows == []
    table.selected_rows = [0]
    table.rows = [["North"]]
    assert table.selected_rows == []


def test_a_table_selecting_several_rows_keeps_each_through_new_rows() -> None:
    table = HorizontalMainView().tables.narrow
    table.selection_mode = SelectionMode.MULTIPLE
    table.selected_rows = [0, 2]

    # North dropped, East moved to the start
    table.rows = [["East"], ["South"], ["West"]]
    assert table.selected_rows == [0]
    table.selected_rows = [0, 1, 2]
    table.rows = [["West"], ["South"], ["East"]]
    assert table.selected_rows == [0, 1, 2]

    # back to a single row: the first selected one stays
    table.selection_mode = SelectionMode.SINGLE
    assert table.selected_rows == [0]


def test_a_table_finds_its_selected_rows_in_new_rows_in_a_time_that_grows_with_them() -> None:
    def reverse_rows(size: int) -> Callable[[], object]:
        rows = [[f"Room {index}"] for index in range(size)]
        table = TableView(headers=["Room"], rows=rows, selection_mode=SelectionMode.MULTIPLE)
        table.selected_rows = list(range(0, size, 10))
        moved = sorted(size - 1 - row for row in table.selected_rows)

        def reverse() -> None:
            table.rows = [list(cells) for cells in reversed(rows)]
            assert table.selected_rows == moved

        return reverse

    # a search of each selected row through the rows grows with the square of their count
    assert growth(reverse_rows, 2000) < 8


def test_rows_answering_an_edit_keep_its_row_selected_as_edited_or_as_it_was() -> None:
    table = EditableTableMainView().places
    table.rows = [["Harbour", "Busy"], ["Lake", "Calm"], ["Marsh", "Still"]]
    table.selection_mode = SelectionMode.MULTIPLE
    table.selected_rows = [0, 1]

    def answer(row: int, column: int, text: str) -> None:
        if text == "Windy":  # applied, the rows sorted by note: the lake moves last
            table.rows = sorted(replace_cell(table.rows, row, column, text), key=lambda r: r[1])
        elif text == "Foggy":  # refused, the same rows put back
            table.rows = [list(cells) for cells in table.rows]
        else:  # reformatted: the app's own row, neither the edited nor the old one
            table.rows = replace_cell(table.rows, row, column, text.upper())

    table.cell_edited.connect(answer)
    table.emit_cell_edited(1, 1, "Windy")
    assert table.rows == [["Harbour", "Busy"], ["Marsh", "Still"], ["Lake", "Windy"]]
    assert table.selected_rows == [0, 2]  # the harbour's untouched, the lake's moved
    table.emit_cell_edited(2, 1, "Foggy")
    assert table.selected_rows == [0, 2]
    table.emit_cell_edited(2, 1, "rainy")
    assert table.selected_rows == [0]
    # rows assigned after the edit hold the lake as they always did
    table.selected_rows = [2]
    table.rows = [["Lake", "RAINY"]]
    assert table.selected_rows == [0]


def test_load_state_restores_a_table_selection_with_its_rows(tmp_path: Path) -> None:
    view = HorizontalMainView()
    view.tables.wide.selection_mode = SelectionMode.MULTIPLE
    view.tables.wide.rows = [["A"], ["B"], ["C"]]
    view.tables.wide.selected_rows = [0, 2]
    path = tmp_path / "state.side"
    view.save_state(path)

    loaded = HorizontalMainView()
    loaded.load_state(path)

    assert loaded.tables.wide.selection_mode is SelectionMode.MULTIPLE
    assert loaded.tables.wide.rows == [["A"], ["B"], ["C"]]
    assert loaded.tables.wide.selected_rows == [0, 2]


@define_view
class _OneRowTableView(TableView):
    """A table that declares its selection mode again."""

    selection_mode: SelectionMode = SelectionMode.SINGLE


@define_view
class _OneRowTableMainView(MainView):
    table: _OneRowTableView = Factory(_OneRowTableView)


def test_a_study_opens_the_selection_of_a_table_whose_subclass_sets_its_mode(
    tmp_path: Path,
) -> None:
    view = _OneRowTableMainView()
    view.table.rows = [["A"], ["B"], ["C"]]
    view.table.selection_mode = SelectionMode.MULTIPLE
    view.table.selected_rows = [0, 2]
    path = tmp_path / "state.study"
    view.save_state(path)

    loaded = _OneRowTableMainView()
    loaded.load_state(path)  # the mode first, then the rows that it limits

    assert loaded.table.selection_mode is SelectionMode.MULTIPLE
    assert loaded.table.selected_rows == [0, 2]


def _change_study(path: Path, change: Callable[[dict[str, Any]], object]) -> None:
    """Change the views' state in the study file `path`, to values that the app no longer takes."""
    data = json.loads(path.read_text())
    change(data["views"])
    path.write_text(json.dumps(data))


@pytest.mark.parametrize(
    ("mode", "saved", "kept"),
    [(SelectionMode.SINGLE, [2, 0], [2]), (SelectionMode.MULTIPLE, [0, 7, -1, 0], [0])],
)
def test_open_keeps_the_selected_rows_that_the_table_still_takes_and_warns_of_the_rest(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
    mode: SelectionMode,
    saved: list[int],
    kept: list[int],
) -> None:
    view = _OneRowTableMainView()
    view.table.rows = [["A"], ["B"], ["C"]]
    view.table.selection_mode = mode
    path = tmp_path / "rooms.study"
    view.save_state(path)

    def change(views: dict[str, Any]) -> None:
        views["table"]["selected_rows"] = saved
        if mode is SelectionMode.SINGLE:
            # a file without the mode, such as one saved before the table saved it: the table
            # takes the app's, which selects one row
            del views["table"]["selection_mode"]

    _change_study(path, change)

    opened = _OneRowTableMainView()
    with caplog.at_level(logging.WARNING, logger="COMPOSEUI_VIEW"):
        open_study(opened, None, path)

    assert opened.table.selected_rows == kept
    assert (opened.notification.kind, opened.notification.message) == (
        LogType.WARNING,
        "Opened rooms.study, but 1 value no longer fits this version of the app and was left"
        " out. Save under another name to keep the original file.",
    )
    assert [r.message for r in caplog.records] == [
        "Cannot restore all of _OneRowTableView.selected_rows:"
        f" {len(kept)} of the {len(saved)} saved are kept"
    ]


@define_view
class _LeftOutMainView(MainView):
    table: TableView = child(TableView, headers=["Room", "Floor"], rows=[["A", "1"]])
    radio: _StrRadioGroupView = Factory(_StrRadioGroupView)
    checks: CheckListView[str] = child(CheckListView[str], values={"a": "a", "b": "b"})


def test_open_counts_each_value_that_it_leaves_out(tmp_path: Path) -> None:
    path = tmp_path / "rooms.study"
    _LeftOutMainView().save_state(path)
    _change_study(
        path,
        lambda views: (
            views["table"].update(sort_column=0, filters={"0": "A", "1": "1"}),
            views.update(radio={**views["radio"], "value": "c"}),
            views.update(checks={**views["checks"], "selected": ["a", "c", "d"]}),
        ),
    )

    opened = _LeftOutMainView()
    open_study(opened, None, path)

    # a sort and two filters on columns that the table doesn't sort or filter, and choices
    # that the views no longer offer
    assert opened.notification.message.startswith("Opened rooms.study, but 6 values no longer")
    assert opened.checks.selected == ["a"]


def test_open_warns_also_when_a_callback_of_loaded_raises(tmp_path: Path) -> None:
    path = tmp_path / "rooms.study"
    _LeftOutMainView().save_state(path)
    _change_study(path, lambda views: views["table"].update(sort_column=0))
    view = _LeftOutMainView()

    def fail() -> None:
        raise RuntimeError

    view.loaded.connect(fail)

    with pytest.raises(RuntimeError):
        open_study(view, None, path)
    # open all the same: the warning tells of what it lacks
    assert view.notification.message.startswith("Opened rooms.study, but 1 value")


@pytest.mark.parametrize("then", ["open", "new"])
def test_open_warns_of_the_study_that_a_callback_of_loaded_puts_in_its_place(
    tmp_path: Path, then: str
) -> None:
    fits, left_out = tmp_path / "fits.study", tmp_path / "left-out.study"
    _LeftOutMainView().save_state(fits)
    _LeftOutMainView().save_state(left_out)
    _change_study(left_out, lambda views: views["table"].update(sort_column=0))
    view = _LeftOutMainView()
    first, second = (fits, left_out) if then == "open" else (left_out, None)

    def replace() -> None:
        if view.state_filepath == first:  # once
            if second is None:
                new_study(view, None)
            else:
                open_study(view, None, second)

    view.loaded.connect(replace)
    open_study(view, None, first)

    # the study open now, not the one that the callback replaced
    assert view.notification.message == (
        ""
        if second is None
        else "Opened left-out.study, but 1 value no longer fits this version of the app and"
        " was left out. Save under another name to keep the original file."
    )


def test_open_s_refusal_is_not_that_of_a_callback_of_loaded(tmp_path: Path) -> None:
    path = tmp_path / "mine.study"
    saved = _StudyMainView()
    saved.note.text = "saved"  # not what the app starts with
    saved.save_state(path)
    view = _StudyMainView()
    _add_reference_to_signals(view, None)  # what an application does: injects `main_view`
    view._mark_saved()  # noqa: SLF001 (as the app's start does)

    def refuse() -> None:
        msg = "the results folder is missing"
        raise InvalidStateError(msg)

    view.loaded.connect(refuse)
    view.file_view.filepath = path  # the answer a file dialog would give
    with pytest.raises(RuntimeError) as raised:
        view.file_menu.open_file.triggered.emit()

    # open, not refused: the app's own error goes as any other callback's
    assert isinstance(raised.value.__cause__, InvalidStateError)
    assert view.state_filepath == path
    assert view.notification.message == ""
    assert not view.has_unsaved_changes()  # as opened


def test_open_gives_a_callback_s_own_error_to_the_app(tmp_path: Path) -> None:
    path = tmp_path / "mine.study"
    _StudyMainView().save_state(path)
    view = _StudyMainView()

    def fail() -> None:
        msg = "results"
        raise KeyError(msg)

    view.loaded.connect(fail)
    with pytest.raises(KeyError):  # what an app or its test may catch around Open
        open_study(view, None, path)
    assert view.state_filepath == path


class _NoRoomModel(Model):
    """A model whose new data can't be written: its data stays the previous study's."""

    @property
    @override
    def data_version(self) -> int:
        return 3  # changed since the study was saved

    @override
    def new(self) -> None:
        raise OSError(28, "No space left on device")


def test_new_that_the_model_fails_keeps_the_previous_study_unsaved() -> None:
    view = _StudyMainView()
    model = _NoRoomModel()
    _add_reference_to_signals(view, model)  # what an application does: the app's model
    view._saved_study = (view._views_digest(), 0)  # noqa: SLF001 (saved before the data changed)
    assert view.has_unsaved_changes()
    with pytest.raises(OSError, match="No space"):
        new_study(view, model)
    assert view.has_unsaved_changes()  # the previous data, still not saved


def test_new_with_a_loaded_callback_that_raises_is_a_new_study() -> None:
    view = _StudyMainView()
    view.note.text = "saved"
    view._mark_saved()  # noqa: SLF001 (as Open does: a study that isn't a new one)

    def fail() -> None:
        raise RuntimeError

    view.loaded.connect(fail)
    with pytest.raises(RuntimeError):
        new_study(view, None)

    assert view.note.text == _StudyMainView().note.text
    assert not view.has_unsaved_changes()


@pytest.mark.parametrize("callback", ["raises", "refuses", "moves the study and raises"])
def test_a_reload_whose_loaded_callback_raises_goes_on(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, callback: str
) -> None:
    previous = _StudyMainView()
    save_study(previous, None, tmp_path / "mine.study")
    previous.note.text = "draft"
    assert previous.has_unsaved_changes()
    session = tmp_path / "session"
    session.mkdir()
    save_reloaded_state(previous, None, session)
    reloaded = _StudyMainView()

    def fail() -> None:
        if callback == "refuses":
            msg = "the results folder is missing"
            raise InvalidStateError(msg)
        if callback == "moves the study and raises":
            reloaded.state_filepath = None
        raise RuntimeError

    reloaded.loaded.connect(fail)
    load_reloaded_state(reloaded, None, session)

    # the user's study, file and unsaved work, not the reload's scratch copy
    assert reloaded.note.text == "draft"
    assert reloaded.state_filepath == tmp_path / "mine.study"
    assert reloaded.has_unsaved_changes()
    assert "`loaded` raised as the session opened again" in caplog.text


@pytest.mark.parametrize("signal", ["loaded", "session_restored"])
def test_a_reload_lets_an_exit_from_a_callback_through(tmp_path: Path, signal: str) -> None:
    session = tmp_path / "session"
    session.mkdir()
    save_reloaded_state(_StudyMainView(), None, session)
    reloaded = _StudyMainView()

    def leave() -> None:
        raise SystemExit

    getattr(reloaded, signal).connect(leave)
    with pytest.raises(SystemExit):  # the user's or the app's wish to stop, not an error
        load_reloaded_state(reloaded, None, session)


def _fits_and_left_out(tmp_path: Path) -> tuple[Path, Path]:
    """Save a study that fits `_LeftOutMainView`, and one with a sort that it doesn't take."""
    fits, left_out = tmp_path / "fits.study", tmp_path / "left-out.study"
    _LeftOutMainView().save_state(fits)
    _LeftOutMainView().save_state(left_out)
    _change_study(left_out, lambda views: views["table"].update(sort_column=0))
    return fits, left_out


def test_open_s_warning_goes_at_the_next_new_or_open(tmp_path: Path) -> None:
    fits, left_out = _fits_and_left_out(tmp_path)
    view = _LeftOutMainView()

    open_study(view, None, left_out)
    assert view.notification.message.startswith("Opened left-out.study")
    open_study(view, None, fits)
    assert view.notification.message == ""
    open_study(view, None, left_out)
    new_study(view, None)
    assert view.notification.message == ""


def test_open_s_warning_leaves_the_app_s_own_notifications(tmp_path: Path) -> None:
    fits, left_out = _fits_and_left_out(tmp_path)
    view = _LeftOutMainView()
    notes = ["Loaded"]

    def notify_once() -> None:  # at the first `loaded` only
        for note in notes:
            view.notify(note, LogType.WARNING)
        notes.clear()

    view.loaded.connect(notify_once)

    open_study(view, None, left_out)
    assert view.notification.message.startswith("Opened left-out.study")  # after `loaded`'s
    view.notify("The app's own", LogType.WARNING)  # in place of Open's
    open_study(view, None, fits)
    assert view.notification.message == "The app's own"
    open_study(view, None, left_out)
    view.notification.dismiss(view.notification.number)  # the user closes Open's
    view.notify("The app's own", LogType.WARNING)
    new_study(view, None)
    assert view.notification.message == "The app's own"


@pytest.mark.parametrize("has_file", [True, False])
def test_a_reload_that_leaves_values_out_names_the_user_s_file(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, *, has_file: bool
) -> None:
    previous = _LeftOutMainView()
    if has_file:
        previous.save_state(tmp_path / "mine.study")
    session = tmp_path / "session"
    session.mkdir()
    save_reloaded_state(previous, None, session)
    # as the changed code no longer takes it
    _change_study(session / "study", lambda views: views["table"].update(sort_column=0))

    reloaded = _LeftOutMainView()
    with caplog.at_level(logging.WARNING, logger="COMPOSEUI_VIEW"):
        load_reloaded_state(reloaded, None, session)
    assert reloaded.table.sort_column is None
    assert reloaded.notification.message == (
        "Opened mine.study, but 1 value no longer fits this version of the app and was left out."
        " Save under another name to keep the original file."
        if has_file
        else ""  # no file holds the value: the log alone tells of it
    )
    assert len(caplog.records) == 1


@define_view
class _PartsView(View):
    title: LabelView = child(LabelView, text="Parts")
    count: SliderView = child(SliderView, value=3)
    unit: _StrRadioGroupView = Factory(_StrRadioGroupView)
    #: what the view works out itself
    is_counted: bool = attrs.field(default=False, init=False)


@define_view
class _PartsMainView(MainView):
    level: SliderView = child(SliderView, value=3)
    kind: _StrRadioGroupView = Factory(_StrRadioGroupView)
    parts: _PartsView = Factory(_PartsView)
    #: a view that the app's code adds
    detail: Optional[LabelView] = None

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.kind.value = "a"


def test_a_field_that_a_study_lacks_takes_the_value_of_a_new_study(tmp_path: Path) -> None:
    view = _PartsMainView()
    view.level.value, view.kind.value = 9, "b"
    view.parts.count.value, view.parts.unit.value = 8, "b"
    first, older = tmp_path / "first.study", tmp_path / "older.study"
    view.save_state(first)
    _PartsMainView().save_state(older)
    # saved before the app had these fields
    _change_study(
        older,
        lambda views: (
            views["level"].pop("value"),
            views["kind"].pop("value"),
            views.pop("parts"),
            views.pop("detail"),
        ),
    )

    opened = _PartsMainView()
    opened.load_state(first)
    opened.parts.title.text = "Parts of the first study"
    opened.parts.is_counted = True
    opened.detail = detail = LabelView(text="Details")
    opened.kind.values = {"b": "b"}  # the app no longer offers "a", a new study's choice
    open_study(opened, None, older)

    assert (opened.level.value, opened.kind.value) == (3, None)
    assert opened.notification.message == ""  # the file left out nothing
    assert (opened.parts.count.value, opened.parts.unit.value) == (3, None)
    assert opened.parts.title.text == "Parts of the first study"  # not study data: Open keeps it
    assert opened.parts.is_counted  # the view's own to set, not a new study's
    assert opened.detail is detail  # the live views stay, with their renderers


@attrs.frozen
class Reading:
    sensor: str
    value: int


class ReadingsModel(Model):
    def __init__(self) -> None:
        self.readings: list[Reading] = []

    @override
    def new(self) -> None:
        self.readings = [Reading("a", 1), Reading("b", 5), Reading("c", 9)]

    @override
    def loaded(self) -> None:
        if not self.readings:  # an opened study's: the data the model would read from it
            self.new()


@define_view
class ReadingsMainView(MainView):
    extension = ".readings"

    threshold: SliderView = child(SliderView, maximum=10)
    #: the readings above the threshold: its source is never saved, the app gives it again
    above: SourceTableView = Factory(SourceTableView)

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.loaded.connect(self._show_above)

    def _show_above(self, *, model: ReadingsModel) -> None:
        records = [r for r in model.readings if r.value > self.threshold.value]
        self.above.source = ListSource(Reading, {"sensor": "Sensor"}, records)


def _sensors(view: ReadingsMainView) -> list[object]:
    source = view.above.source
    assert source is not None
    ids = source.ordered_ids(None, "", {})
    return [cells[0] for cells in source.cells(ids, ["sensor"]).values()]


def test_loaded_lets_the_app_give_again_what_new_and_open_leave_out(tmp_path: Path) -> None:
    app = ModelApplication(build_main_view=ReadingsMainView, build_model=ReadingsModel)
    view = app.main_view
    view.file_menu.new.triggered.emit()
    assert _sensors(view) == ["a", "b", "c"]  # after the model's data is in place
    view.threshold.value = 4
    view.file_view.filepath = tmp_path / "high.readings"
    view.file_menu.save.triggered.emit()
    view.file_menu.new.triggered.emit()
    assert _sensors(view) == ["a", "b", "c"]

    other = ModelApplication(build_main_view=ReadingsMainView, build_model=ReadingsModel)
    other.main_view.file_view.filepath = tmp_path / "high.readings"
    other.main_view.file_menu.open_file.triggered.emit()

    assert other.main_view.threshold.value == 4
    assert _sensors(other.main_view) == ["b", "c"]


def test_save_writes_the_study_s_own_file_and_save_as_asks_for_one(tmp_path: Path) -> None:
    view = _StudyMainView()
    _add_reference_to_signals(view, None)  # what an application does: injects `main_view`
    first, picked = tmp_path / "first.study", tmp_path / "picked.study"
    view.file_view.filepath = first  # the answer a file dialog would give
    view.file_menu.save.triggered.emit()  # no file yet: it asks
    view.note.text = "saved again"
    view.file_view.filepath = picked

    view.file_menu.save.triggered.emit()

    assert not picked.exists()  # not asked: written into its own file
    assert json.loads(first.read_text())["views"]["note"]["text"] == "saved again"
    view.file_menu.save_as.triggered.emit()
    assert view.state_filepath == picked
    assert json.loads(picked.read_text())["views"]["note"]["text"] == "saved again"


def _count_saves(view: MainView) -> list[bool]:
    """Count what `saved` emits: whether the study had unsaved changes then."""
    saves: list[bool] = []
    view.saved.connect(lambda: saves.append(view.has_unsaved_changes()))
    return saves


@pytest.mark.parametrize("action", ["save", "save_as"])
def test_saved_tells_of_a_study_that_the_user_saved_only(tmp_path: Path, action: str) -> None:
    view = _StudyMainView()
    _add_reference_to_signals(view, None)  # what an application does: injects `main_view`
    saves = _count_saves(view)
    menu_action = getattr(view.file_menu, action)

    menu_action.triggered.emit()  # the user cancels the file dialog
    save_study(view, None, tmp_path / "by_code.study")  # the app's own
    view.state_filepath = None
    view.file_view.filepath = tmp_path / "gone" / "mine.study"  # a folder that isn't there
    menu_action.triggered.emit()
    assert saves == []

    view.file_view.filepath = tmp_path / "mine.study"
    menu_action.triggered.emit()
    assert saves == [False]
    menu_action.triggered.emit()  # Save now writes into the study's own file, without asking
    assert saves == [False, False]


def test_saved_waits_for_the_user_to_agree_to_replace_the_file(tmp_path: Path) -> None:
    view = _StudyMainView()
    _add_reference_to_signals(view, None)  # what an application does: injects `main_view`
    view.file_view.filepath = tmp_path / "mine.study"  # the answer a file dialog would give
    view.file_menu.save.triggered.emit()
    saves = _count_saves(view)
    _changed_on_disk(tmp_path / "mine.study")

    view.file_menu.save.triggered.emit()
    view.replace_file.reject()
    assert saves == []
    view.file_menu.save.triggered.emit()
    view.replace_file.accept()

    assert saves == [False]


def test_an_error_of_a_callback_of_saved_is_not_told_as_a_file_that_can_t_be_saved(
    tmp_path: Path,
) -> None:
    view = _StudyMainView()
    _add_reference_to_signals(view, None)  # what an application does: injects `main_view`
    view.file_view.filepath = tmp_path / "mine.study"  # the answer a file dialog would give

    def fail() -> None:
        msg = "the log's folder is gone"
        raise OSError(msg)

    view.saved.connect(fail)

    with pytest.raises(OSError, match="the log's folder is gone"):
        view.file_menu.save.triggered.emit()

    assert view.notification.message == ""
    assert not view.has_unsaved_changes()


def _changed_on_disk(path: Path) -> None:
    """Change the file `path` as another app would: its modification time moves."""
    stat = path.stat()
    os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns + 1_000_000_000))


@pytest.mark.parametrize(
    ("case", "is_asked"),
    [
        ("unchanged", False),
        ("changed on disk", True),
        ("deleted", False),  # nothing to lose: written again
        ("named by the app", False),  # not opened nor saved: nothing known to compare
    ],
)
def test_save_asks_before_it_replaces_a_file_changed_on_disk(
    tmp_path: Path, case: str, is_asked: bool
) -> None:
    view = _StudyMainView()
    _add_reference_to_signals(view, None)  # what an application does: injects `main_view`
    path = tmp_path / "mine.study"
    view.file_view.filepath = path  # the answer a file dialog would give
    view.file_menu.save.triggered.emit()
    view.note.text = "mine"
    if case == "changed on disk":
        _changed_on_disk(path)
    elif case == "deleted":
        path.unlink()
    elif case == "named by the app":
        _changed_on_disk(path)
        view.state_filepath = path = tmp_path / "named.study"
        path.write_text("{}")

    view.file_menu.save.triggered.emit()

    question = view.replace_file
    assert question.is_visible is is_asked
    note = json.loads(path.read_text())["views"]["note"]["text"]
    assert note == ("initial note" if is_asked else "mine")
    if is_asked:
        assert question.text == "mine.study changed on disk since it was opened. Replace it?"
        question.accept()  # Replace
        assert json.loads(path.read_text())["views"]["note"]["text"] == "mine"


def _open_left_out(view: _StudyMainView, path: Path) -> None:
    """Open, from the File menu, a study saved with a choice that the app no longer offers."""
    _StudyMainView().save_state(path)
    _change_study(path, lambda views: views["radio"].update(value="c"))
    view.file_view.filepath = path  # the answer a file dialog would give
    view.file_menu.open_file.triggered.emit()


def _saved_choice(path: Path) -> object:
    return json.loads(path.read_text())["views"]["radio"]["value"]


def test_save_asks_before_it_replaces_a_file_that_open_left_values_out_of(
    tmp_path: Path,
) -> None:
    view = _StudyMainView()
    _add_reference_to_signals(view, None)  # what an application does: injects `main_view`
    path = tmp_path / "mine.study"
    _open_left_out(view, path)

    view.file_menu.save.triggered.emit()
    question = view.replace_file
    assert question.is_visible
    assert question.text == (
        "mine.study holds values that this version of the app left out. Replace it and lose them?"
    )
    question.reject()  # Cancel
    assert _saved_choice(path) == "c"
    view.file_menu.save.triggered.emit()
    question.accept()  # Replace
    assert _saved_choice(path) is None
    assert view.notification.message == ""  # it told of the file as it was
    view.note.text = "mine"
    view.file_menu.save.triggered.emit()  # saved whole: Save asks no more
    assert not question.is_visible
    assert json.loads(path.read_text())["views"]["note"]["text"] == "mine"


def test_save_still_asks_once_the_warning_is_closed_or_another_open_fails(
    tmp_path: Path,
) -> None:
    view = _StudyMainView()
    _add_reference_to_signals(view, None)  # what an application does: injects `main_view`
    path = tmp_path / "mine.study"
    _open_left_out(view, path)
    view.notification.dismiss(view.notification.number)  # the user closes the warning
    broken = tmp_path / "broken.study"
    broken.write_text("not a study")
    view.file_view.filepath = broken
    view.file_menu.open_file.triggered.emit()  # fails: the study stays mine.study
    assert view.notification.message.startswith("Can't open")

    view.file_menu.save.triggered.emit()
    assert view.replace_file.text.startswith("mine.study holds values")


def test_save_as_into_the_file_typed_otherwise_clears_its_warning(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    view = _StudyMainView()
    _add_reference_to_signals(view, None)  # what an application does: injects `main_view`
    monkeypatch.chdir(tmp_path)
    _open_left_out(view, Path("mine.study"))  # as `-f mine.study` gives it

    view.file_view.filepath = tmp_path / "mine.study"  # as a file dialog gives it
    view.file_menu.save_as.triggered.emit()
    assert view.notification.message == ""


def test_save_asks_of_a_change_on_disk_first(tmp_path: Path) -> None:
    view = _StudyMainView()
    _add_reference_to_signals(view, None)  # what an application does: injects `main_view`
    path = tmp_path / "mine.study"
    _open_left_out(view, path)
    _changed_on_disk(path)  # its values left out may be gone already

    view.file_menu.save.triggered.emit()
    assert view.replace_file.text == "mine.study changed on disk since it was opened. Replace it?"


@pytest.mark.parametrize("then", ["save as", "new", "open"])
def test_save_forgets_the_values_left_out_of_a_file_once_another_study_is_there(
    tmp_path: Path, then: str
) -> None:
    view = _StudyMainView()
    _add_reference_to_signals(view, None)  # what an application does: injects `main_view`
    path = tmp_path / "mine.study"
    _open_left_out(view, path)
    if then == "save as":
        view.file_menu.save_as.triggered.emit()  # into the same file, which the user picked
    elif then == "new":
        view.file_menu.new.triggered.emit()
        view.state_filepath = path  # as the app could set it
    else:
        other = tmp_path / "other.study"
        _StudyMainView().save_state(other)
        view.file_view.filepath = other
        view.file_menu.open_file.triggered.emit()
        view.state_filepath = path  # as the app could set it
    view.note.text = "mine"

    view.file_menu.save.triggered.emit()
    assert not view.replace_file.is_visible
    assert json.loads(path.read_text())["views"]["note"]["text"] == "mine"


@pytest.mark.parametrize("left_out_by", ["open", "reload"])
def test_save_asks_after_a_reload_of_a_file_that_values_were_left_out_of(
    tmp_path: Path, left_out_by: str
) -> None:
    previous = _StudyMainView()
    _add_reference_to_signals(previous, None)  # what an application does: injects `main_view`
    path = tmp_path / "mine.study"
    session = tmp_path / "session"
    session.mkdir()
    if left_out_by == "open":
        _open_left_out(previous, path)
        save_reloaded_state(previous, None, session)
        previous.file_menu.save.triggered.emit()
        assert previous.replace_file.is_visible  # the scratch save is not the user's file
    else:
        previous.save_state(path)
        save_reloaded_state(previous, None, session)
        # as the changed code no longer offers it
        _change_study(session / "study", lambda views: views["radio"].update(value="c"))

    reloaded = _StudyMainView()
    _add_reference_to_signals(reloaded, None)  # what an application does: injects `main_view`
    load_reloaded_state(reloaded, None, session)
    reloaded.file_menu.save.triggered.emit()
    assert reloaded.replace_file.is_visible


def test_save_into_a_folder_gone_says_why_in_a_notification(tmp_path: Path) -> None:
    view = _StudyMainView()
    view.status_bar.timeout = 0  # no timer left to clear its message
    _add_reference_to_signals(view, None)  # what an application does: injects `main_view`
    folder = tmp_path / "project"
    folder.mkdir()
    view.file_view.filepath = folder / "mine.study"  # the answer a file dialog would give
    view.file_menu.save.triggered.emit()
    (folder / "mine.study").unlink()
    folder.rmdir()  # e.g. moved away by the user

    view.file_menu.save.triggered.emit()

    assert view.notification.message.startswith("Can't save to mine.study: ")


def test_a_none_choice_is_selected_saved_and_loaded_as_any_other(tmp_path: Path) -> None:
    view = FiltersMainView()
    region = view.form.region
    # None is one of the values: the "All regions" choice, by its position, not nothing
    assert region.serialize_value() == "0"
    assert region.deserialize_value("0") is None
    path = tmp_path / "all.filters"
    view.save_state(path)
    region.value = "south"

    view.load_state(path)

    assert region.value is None
    assert region.serialize_value() == "0"


@define_view
class _RawDataMainView(MainView):
    show_raw_data: CheckBoxView = child(CheckBoxView, text="Show raw data")
    #: after the box: a study sets its own visibility after the box's state
    raw_data: LabelView = child(LabelView, text="12 rows")


def test_a_check_box_shows_its_views_however_it_changes() -> None:
    main_view = _RawDataMainView()
    box, raw_data = main_view.show_raw_data, main_view.raw_data
    box.shows(raw_data)
    assert not raw_data.is_visible
    box.is_checked = True  # in code, emitting no `toggled`
    assert raw_data.is_visible
    checked = main_view.state_data()

    main_view.reset_state()  # New: its view hidden again, whatever its own initial state
    assert not box.is_checked
    assert not raw_data.is_visible
    main_view.load_state_data(checked)  # Open
    assert raw_data.is_visible
    box.is_checked = False
    main_view.load_state_data(main_view.state_data())  # saved unchecked, then opened
    assert not raw_data.is_visible


def test_a_study_keeps_no_uploaded_file(tmp_path: Path) -> None:
    upload = tmp_path / "secret-path.csv"
    upload.write_text("1", encoding="utf-8")
    view = DataFileMainView()
    view.form.dataset.take_file(UploadedFile.of_path(upload))
    study = tmp_path / "study.measurements"
    view.save_state(study)
    assert "secret-path" not in study.read_text(encoding="utf-8")

    reopened = DataFileMainView()
    reopened.load_state(study)
    assert reopened.form.dataset.file is None


@define_view
class ImageMainView(MainView):
    picture: ImageView = child(ImageView, image=Path("logo.png"), description="Logo")


def test_a_study_neither_saves_nor_sets_an_image(tmp_path: Path) -> None:
    """A study comes from a user: an image's path in it would show a file of the server."""
    view = ImageMainView()
    filepath = tmp_path / "state.json"
    view.save_state(filepath)
    assert '"image"' not in filepath.read_text(encoding="utf-8")

    data = view.state_data()
    data["picture"]["image"] = "/etc/passwd"  # a study saved before, or forged
    view.load_state_data(data)

    assert view.picture.image == Path("logo.png")


def test_a_matplotlib_figure_shows_as_a_png_of_its_own_size() -> None:
    figure_module = pytest.importorskip("matplotlib.figure")
    pillow = pytest.importorskip("PIL.Image")  # it comes with matplotlib
    figure = figure_module.Figure(figsize=(4, 2), dpi=50)
    view = ImageView()

    view.show_figure(figure)

    assert isinstance(view.image, bytes)
    with pillow.open(io.BytesIO(view.image)) as image:
        assert (image.format, image.size) == ("PNG", (200, 100))


@pytest.mark.parametrize("height", [0, -1])
def test_an_image_s_height_must_be_positive(height: int) -> None:
    with pytest.raises(ValueError, match=r"ImageView\.height"):
        ImageView(height=height)


@define_view
class _MarkRow(HorizontalView):
    label: LabelView = child(LabelView)
    name: InputView = child(InputView)
    flag: CheckBoxView = child(CheckBoxView)


def _tree_of(name: str, child_type: type[View], size: int) -> type[VerticalView]:
    """Build a view class `name` of `size` fields of `child_type`, as an app's pages repeat."""
    fields = {f"c{index}": child(child_type) for index in range(size)}
    annotations = dict.fromkeys(fields, child_type)
    return define_view(type(name, (VerticalView,), {"__annotations__": annotations, **fields}))


_MarkPage = _tree_of("_MarkPage", _MarkRow, 10)
#: views of 2 and 32 pages of 10 rows, by their count of pages
_MARK_TREES = {size: _tree_of(f"_MarkPages{size}", _MarkPage, size) for size in (2, 32)}


def test_the_study_s_writer_of_a_tree_takes_a_time_that_grows_with_its_classes() -> None:
    tree = _MARK_TREES[32]()
    cast("Any", tree).c31.c9.name.text = "Last"
    # a converter without a cache makes the hooks again, as the app's first study mark does
    assert CONVERTER.copy().unstructure(tree)["c31"]["c9"]["name"]["text"] == "Last"

    def make_hook(size: int) -> Callable[[], object]:
        tree_type = _MARK_TREES[size]
        return lambda: CONVERTER.copy().get_unstructure_hook(tree_type)

    # a page's hook made again for each page grows with the pages: 16 times on 16 times them
    assert growth(make_hook, 2, factor=16) < 6


@define_view
class _Stamp(InputView):
    """An input that the next test gives a hook of its own."""


@define_view
class _StampRow(HorizontalView):
    stamp: _Stamp = child(_Stamp)


@define_view
class _StampPage(VerticalView):
    row: _StampRow = child(_StampRow)


def test_a_hook_registered_after_a_first_save_applies_to_views_inside_others() -> None:
    page = _StampPage()
    CONVERTER.unstructure(page)  # makes the hooks of the page and of its row
    # a new text at each run: a repeated run registers again, and the latest hook wins
    stamp = f"stamped {id(object())}"
    CONVERTER.register_unstructure_hook(_Stamp, lambda _: stamp)
    # the row's hook made before the registration must not serve the next generation
    assert CONVERTER.unstructure(page)["row"]["stamp"] == stamp


@define_view
class _OwnViewMainView(MainView):
    """Makes a child view itself, as one that its other fields set."""

    first: int = 3
    notes: SliderView = attrs.field(init=False)
    more: Optional[SliderView] = attrs.field(init=False)

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.notes = SliderView(value=self.first)
        self.more = SliderView()


def test_a_study_holds_a_view_that_the_class_makes_itself() -> None:
    view = _OwnViewMainView()
    assert view.more is not None
    view.notes.value, view.more.value = 5, 6
    data = view.state_data()
    view.notes.value, view.more.value = 9, 9
    view.load_state_data(data)
    assert (view.notes.value, view.more.value) == (5, 6)


def test_a_password_is_in_no_study_nor_log_and_new_and_open_empty_it(tmp_path: Path) -> None:
    main_view = ServerMainView()
    main_view.form.study.text = "beam"
    path = tmp_path / "beam.run"
    save_study(main_view, None, path)
    token = main_view.form.token

    token.text = "hf_secret"
    assert not main_view.has_unsaved_changes()  # nothing that Save would write
    assert "hf_secret" not in json.dumps(main_view.state_data())
    assert "hf_secret" not in repr(main_view)

    open_study(main_view, None, path)
    assert (main_view.form.study.text, token.text) == ("beam", "")

    token.text = "hf_secret"
    new_study(main_view, None)
    assert (main_view.form.study.text, token.text) == ("", "")


@define_view
class _TrialMainView(MainView):
    token: PasswordInputView = child(PasswordInputView, text="hf_trial")


@define_view
class _TrialPasswordInputView(PasswordInputView):
    text: str = "hf_trial"


def test_new_and_open_give_a_password_the_text_that_a_new_study_has() -> None:
    main_view = _TrialMainView()
    data = main_view.state_data()
    for start_again in (main_view.reset_state, lambda: main_view.load_state_data(data)):
        main_view.token.text = "hf_secret"
        start_again()
        assert main_view.token.text == "hf_trial"


def test_a_password_whose_default_an_app_changes_stays_out_of_its_repr() -> None:
    assert "hf_trial" not in repr(_TrialPasswordInputView())


def test_a_study_that_holds_a_password_opens_without_it() -> None:
    """As one saved while the app still asked for it in a text field."""
    main_view = ServerMainView()
    data = main_view.state_data()
    data["form"]["token"]["text"] = "hf_secret"

    main_view.load_state_data(data)

    assert main_view.form.token.text == ""


@define_view
class _PlateMainView(MainView):
    extension = ".plate"

    #: given in millimeters, held in meters
    thickness: float = attrs.field(default=12.0, converter=lambda mm: mm / 1000)
    day: datetime.date = attrs.field(
        default=cast("Any", "2026-01-02"), converter=datetime.date.fromisoformat
    )
    place: float = attrs.field(
        default=3000.0, converter=lambda mm: mm / 1000, metadata={SESSION: True}
    )


def test_a_study_opened_or_new_and_a_reload_don_t_convert_a_value_again(tmp_path: Path) -> None:
    view = _PlateMainView()
    held = (0.012, datetime.date(2026, 1, 2), 3.0)
    path = tmp_path / "a.plate"
    view.save_state(path)

    view.load_state(path)
    assert (view.thickness, view.day, view.place) == held
    view.reset_state()
    assert (view.thickness, view.day, view.place) == held
    _apply_state(view, {}, _PlateMainView())  # a study without the fields
    assert (view.thickness, view.day, view.place) == held

    other = _PlateMainView()
    view.place = 5000.0
    load_session_data(other, session_data(view))
    assert other.place == 5.0
    view.thickness = 8.0  # the app's own: converted as ever
    assert view.thickness == 0.008
