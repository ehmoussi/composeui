"""Tests of what every Textual renderer shares."""

from __future__ import annotations

import pytest

pytest.importorskip("textual")
pytest.importorskip("textual_fspicker")

import asyncio
import os
import subprocess
import sys
import threading
from typing import TYPE_CHECKING, ClassVar

from textual.widget import Widget
from textual.widgets import (
    Button,
    Checkbox,
    Input,
    Label,
    Static,
)
from textual.widgets._select import SelectCurrent

from composeui.core.application import Application
from composeui.core.reactivity import reactive, start_reactions
from composeui.core.registry import RendererType, create_renderer
from composeui.core.renderer import NoRenderedObjectError, RendererContainer
from composeui.core.view import (
    InputView,
    LabelView,
    MainView,
    StatusBar,
    View,
    child,
    define_view,
)
from composeui.textualcore._renderers.navigation import TextualMainRenderer
from composeui.textualcore.textualrenderer import TextualWidgetRenderer
from composeui.textualcore.widgets.composecombobox import ComposeComboBox
from composeui.textualcore.widgets.composedialog import ComposeDialog
from composeui.textualcore.widgets.composefiltertable import (
    ComposeFilterChip,
    ComposeFilterTable,
)
from composeui.textualcore.widgets.composesearchinput import ComposeSearchInput
from composeui.textualcore.widgets.composestatusbar import ComposeStatusBar
from examples.pipecatalogue import PipeCatalogueMainView
from tests.bookings import BookingMainView
from tests.charts import ChartPagesMainView
from tests.choices import ChoicesMainView
from tests.colorscales import ColorsMainView
from tests.console import RunMainView
from tests.datafiles import DataFileMainView
from tests.deck import DeckMainView
from tests.dialogs import DialogsMainView
from tests.expander import RecordMainView
from tests.formdialog import PipeMainView as EditedPipeMainView
from tests.grid import GridMainView
from tests.hours import HoursMainView
from tests.links import LinksMainView
from tests.listview import PipesMainView
from tests.markdown import HelpMainView
from tests.markup import MARKUP, MarkupMainView
from tests.menubutton import MenuButtonMainView
from tests.metrics import JobsMainView
from tests.piecharts import PiesMainView
from tests.pipeform import PipeMainView
from tests.ranges import RangesMainView
from tests.ribbon import RibbonMainView
from tests.sidebar import SidebarMainView
from tests.splitter import SplitterMainView
from tests.statuszones import ZonesMainView
from tests.tables import (
    CellWidgetsMainView,
    RoomsDataMainView,
)
from tests.tabs import TabsMainView
from tests.textualform import TextualDemoMainView
from tests.toolbar import ToolBarMainView
from tests.translated import Size, TranslatedMainView
from tests.workers import WorkersMainView

if TYPE_CHECKING:
    from composeui.core.jobs import Job
    from composeui.core.view import View

from tests.enlarging import VIEW_HEIGHT, EnlargeMainView, EveryViewMainView
from tests.textualcore.support import _app_of, _field_widget, _wait_until, _widget


@pytest.mark.asyncio
async def test_textual_app_renders_and_round_trips_input_and_radio_selection() -> None:
    view = TextualDemoMainView()
    view.status_bar.timeout = 0  # its message stays: a slow runner reads it after a timeout
    view.render(RendererType.TEXTUAL)
    assert isinstance(view.renderer, TextualMainRenderer)
    app = view.renderer.app
    assert app is not None

    async with app.run_test() as pilot:
        size_widget = _field_widget(view.form.size.renderer)
        assert isinstance(size_widget, Input)
        assert size_widget.value == "3.0"  # pushed post-mount from the view's initial state

        name_widget = _field_widget(view.form.name.renderer)
        name_widget.focus()
        await pilot.press(*"hi")
        await pilot.pause()
        assert view.form.name.text == "hi"

        shape_widget = _field_widget(view.form.shape.renderer)
        shape_widget.focus()
        await pilot.press("space")
        await pilot.pause()
        assert view.form.shape.value == "ROUND"
        assert view.status_bar.message == "Shape changed: ROUND"


@pytest.mark.asyncio
async def test_a_language_set_once_rendered_relabels_the_widgets() -> None:
    view = TranslatedMainView()
    view.render(RendererType.TEXTUAL)
    assert isinstance(view.renderer, TextualMainRenderer)
    app = view.renderer.app
    assert app is not None
    size = view.shape.size
    seen: list[object] = []
    size.value_changed.connect(seen.append)

    async with app.run_test() as pilot:
        await pilot.pause()
        view.set_language("fr")
        await pilot.pause()

        group = view.shape.renderer
        assert isinstance(group, TextualWidgetRenderer)
        assert group.widget is not None
        assert group.widget.border_title == "Forme"
        assert isinstance(size.renderer, RendererContainer)
        label = size.renderer.get_renderer("label")
        assert isinstance(label, TextualWidgetRenderer)
        assert isinstance(label.widget, Label)
        assert str(label.widget.render()) == "Taille de la forme"
        combobox = _field_widget(size.renderer)
        assert isinstance(combobox, ComposeComboBox)
        # Selection is restored after refresh; pause() can return before that callback.
        await asyncio.wait_for(combobox.wait_for_refresh(), timeout=5)
        await pilot.pause()
        assert [str(prompt) for prompt, _ in combobox._options[1:]] == ["Petite", "Grande"]  # noqa: SLF001 (Textual has no public call for the options)
        assert combobox.selection is Size.LARGE
        assert size.value is Size.LARGE
        assert seen == []


@pytest.mark.asyncio
async def test_a_text_like_markup_shows_as_it_is() -> None:
    """Textual reads a string as its markup: `[/]` would crash it, an action would run."""
    view = MarkupMainView()
    view.render(RendererType.TEXTUAL)
    assert isinstance(view.renderer, TextualMainRenderer)
    app = view.renderer.app
    assert app is not None

    async with app.run_test(size=(160, 60)) as pilot:
        await pilot.pause()
        note, run, keep = _widget(view.note), _widget(view.run), _widget(view.keep)
        assert isinstance(run, Button)
        assert isinstance(keep, Checkbox)
        assert [str(note.render()), str(run.label), str(keep.label)] == [MARKUP] * 3
        (current,) = _widget(view.size).query(SelectCurrent)
        assert MARKUP in [str(static.render()) for static in current.query(Static)]
        assert isinstance(view.form.name.renderer, RendererContainer)
        label = view.form.name.renderer.get_renderer("label")
        assert isinstance(label, TextualWidgetRenderer)
        assert label.widget is not None
        assert str(label.widget.render()) == f"{MARKUP}\n{MARKUP}"  # the label, its help
        status_bar = _widget(view.status_bar)
        assert isinstance(status_bar, ComposeStatusBar)
        assert str(status_bar.message.render()) == MARKUP
        box = _widget(view.notes)
        assert isinstance(box, ComposeFilterTable)
        (chip,) = box.bar.chips.query(ComposeFilterChip)
        assert str(chip.open_button.label) == f"{MARKUP}: ={MARKUP} ✎"

        view.warning.open()
        await pilot.pause()
        dialog = app.screen
        assert isinstance(dialog, ComposeDialog)
        title, text = dialog.title_label.render(), dialog.text_label.render()
        assert [str(title), str(text)] == [MARKUP] * 2


_PROGRESS_IN_A_TRANSACTION = """
import asyncio, faulthandler
faulthandler.dump_traceback_later(30, exit=True)
from composeui.core.registry import RendererType
from composeui.core.sqlitemodel import DatabaseModel, SqliteDatabase, SqliteTable, per_session
from composeui.core.view import MainView

class Numbers(SqliteTable):
    create = "CREATE TABLE number(value INTEGER);"

class NumbersDatabase(SqliteDatabase):
    def __init__(self):
        super().__init__()
        self.numbers = self.add_table(Numbers)

class NumbersModel(DatabaseModel):
    study = per_session(NumbersDatabase)

async def main():
    model, view = NumbersModel(), MainView()
    view.render(RendererType.TEXTUAL)
    read = []

    def work(job):
        with model.study.numbers.connection() as db:
            db.execute("INSERT INTO number VALUES (1)")
            job.report_progress(1)

    def show_progress(_value):
        read.append(model.study.numbers.fetch_column("SELECT value FROM number"))

    async with view.renderer.app.run_test() as pilot:
        job = view.jobs.start(work)
        job.progress.connect(show_progress)
        while not read or view.jobs.is_running:
            await pilot.pause(0.01)
    assert read == [[1]], read
    print("finished")

asyncio.run(main())
"""


def test_a_job_reporting_inside_a_transaction_and_a_callback_reading_the_model_both_end() -> None:
    result = subprocess.run(  # noqa: S603 (the script above)
        [sys.executable, "-c", _PROGRESS_IN_A_TRANSACTION],
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )
    assert result.returncode == 0, result.stderr  # the stacks of a deadlock
    assert "finished" in result.stdout


_STARTED_AFTER_ASYNCIO_RUN = """
import asyncio, faulthandler
faulthandler.dump_traceback_later(30, exit=True)
from composeui.core.view import LabelView, MainView, child, define_view
from composeui.textualcore.textualapplication import TextualApplication

@define_view
class Hello(MainView):
    label: LabelView = child(LabelView, text="hi")

class App(TextualApplication):
    def render(self, renderer_type):
        super().render(renderer_type)
        app = self.main_view.renderer.app
        app.mounted_callbacks.append(app.exit)

asyncio.run(asyncio.sleep(0))  # some async setup: it leaves the main thread without a loop
App(build_main_view=Hello).run()
print("finished")
"""


def test_an_app_started_after_asyncio_run_runs() -> None:
    # Python 3.9 failed: a widget's lock asked the main thread for its loop when built
    result = subprocess.run(  # noqa: S603 (the script above)
        [sys.executable, "-c", _STARTED_AFTER_ASYNCIO_RUN],
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
        env={**os.environ, "TEXTUAL_DRIVER": "textual.drivers.headless_driver:HeadlessDriver"},
    )
    assert result.returncode == 0, result.stderr
    assert "finished" in result.stdout


@pytest.mark.asyncio
@pytest.mark.parametrize("through_a_job", [False, True])
async def test_a_callback_that_raises_runtime_error_runs_once_on_the_app_s_thread(
    *, through_a_job: bool
) -> None:
    view = MainView()
    app = _app_of(view)
    renderer = view.renderer
    assert isinstance(renderer, TextualMainRenderer)
    threads: list[int] = []
    errors: list[Exception] = []

    def callback() -> None:
        threads.append(threading.get_ident())
        msg = "after a side effect"
        raise RuntimeError(msg)

    def from_a_thread() -> None:
        with pytest.raises(RuntimeError, match="after a side effect"):
            renderer.call_on_main_thread(callback)

    async with app.run_test() as pilot:
        if through_a_job:
            job = view.jobs.start(lambda job: job.call_on_main_thread(callback))
            job.failed.connect(errors.append)
            for _ in range(600):  # the job's end, not time: a slow runner takes seconds
                await pilot.pause(0.05)
                if not view.jobs.is_running:
                    break
            assert app.is_running  # its error is logged: no thread waits for the callback
            assert errors == []
        else:
            await asyncio.to_thread(from_a_thread)

    assert threads == [threading.get_ident()]


@pytest.mark.asyncio
async def test_what_the_jobs_give_before_the_app_runs_comes_in_order_once_it_does() -> None:
    view = MainView()
    app = _app_of(view)
    given: list[tuple[str, int]] = []
    first_reported, over = threading.Event(), threading.Event()

    def note(value: str) -> None:
        given.append((value, threading.get_ident()))

    def first(job: Job[str, str]) -> str:
        job.report_progress("first")
        first_reported.set()
        return "first is over"

    def second(job: Job[None, str]) -> None:
        assert first_reported.wait(30)
        job.report_progress("second")

    first_job, second_job = view.jobs.start(first), view.jobs.start(second)
    first_job.progress.connect(note)
    second_job.progress.connect(note)
    first_job.finished.connect(note)
    view.jobs.after_workers(over.set)
    assert over.wait(30)
    assert given == []  # not in a job's thread, which can't touch the widgets

    async with app.run_test() as pilot:
        await _wait_until(pilot, lambda: not view.jobs.is_running)

    values = [value for value, _thread in given]
    assert sorted(values) == ["first", "first is over", "second"]
    assert values.index("first") < values.index("second")
    assert values.index("first") < values.index("first is over")
    assert {thread for _value, thread in given} == {threading.get_ident()}


@define_view
class _StatusMainView(MainView):
    status: StatusBar = child(StatusBar, timeout=0.01)
    #: the threads that cleared the message
    cleared_by: ClassVar[list[int]] = []

    @reactive
    def _note_the_clear(self) -> None:
        if self.status.message == "":
            self.cleared_by.append(threading.get_ident())


@pytest.mark.asyncio
async def test_a_message_that_times_out_before_the_app_runs_is_cleared_on_its_thread() -> None:
    view = Application(build_main_view=_StatusMainView).main_view
    app = _app_of(view)
    start_reactions(view)
    view.cleared_by.clear()

    view.status.show_message("Saved")
    timers = [thread for thread in threading.enumerate() if isinstance(thread, threading.Timer)]
    for timer in timers:
        timer.join(30)  # it fired
    assert view.status.message == "Saved"

    async with app.run_test() as pilot:
        await _wait_until(pilot, lambda: view.status.message == "")
    assert view.cleared_by == [threading.get_ident()]


def test_a_test_waits_for_the_jobs_of_an_app_rendered_and_not_run() -> None:
    view = MainView()
    _app_of(view)
    results: list[int] = []
    view.jobs.start(lambda _job: 3).finished.connect(results.append)

    view.jobs.wait()

    assert results == [3]


@define_view
class _PipeNameMainView(MainView):
    name: InputView = child(InputView)


@pytest.mark.asyncio
async def test_a_field_filled_before_the_app_runs_shows_its_text_once_it_does() -> None:
    view = _PipeNameMainView()
    app = _app_of(view)
    field = _widget(view.name)
    assert isinstance(field, Input)

    # e.g. by a job of `loaded` that ended before the view was rendered
    view.name.text = "DN 100"

    async with app.run_test() as pilot:
        await pilot.pause()
        assert field.value == "DN 100"


def _textual_widgets_of(view: View) -> list[object]:
    """Get the widgets of `view` and of its children, depth first."""
    renderer = view.renderer
    if isinstance(renderer, RendererContainer):
        widgets: list[object] = []
        for part in renderer.renderers:
            assert isinstance(part, TextualWidgetRenderer)
            widgets.append(part.widget)
    else:
        widgets = [getattr(renderer, "widget", getattr(renderer, "app", None))]
    for child_view in view.children_views:
        widgets.extend(_textual_widgets_of(child_view))
    return widgets


@pytest.mark.parametrize(
    "main_view_type",
    [
        PipeMainView,
        PipeCatalogueMainView,
        ChartPagesMainView,
        DialogsMainView,
        GridMainView,
        PipesMainView,
        RecordMainView,
        SidebarMainView,
        SplitterMainView,
        TabsMainView,
        ToolBarMainView,
        RibbonMainView,
        MenuButtonMainView,
        CellWidgetsMainView,
        RoomsDataMainView,
        HelpMainView,
        RunMainView,
        JobsMainView,
        ColorsMainView,
        PiesMainView,
        BookingMainView,
        DataFileMainView,
        EditedPipeMainView,
        HoursMainView,
        WorkersMainView,
        ChoicesMainView,
        RangesMainView,
        DeckMainView,
        LinksMainView,
        ZonesMainView,
    ],
)
def test_a_main_view_rendered_again_keeps_every_widget(main_view_type: type[MainView]) -> None:
    view = main_view_type()
    view.render(RendererType.TEXTUAL)
    before = _textual_widgets_of(view)

    view.render(RendererType.TEXTUAL)

    assert [id(widget) for widget in _textual_widgets_of(view)] == [id(widget) for widget in before]


def test_a_view_shown_before_its_widget_is_built_raises() -> None:
    view = LabelView()
    view.renderer = create_renderer(RendererType.TEXTUAL, "label", view)

    with pytest.raises(NoRenderedObjectError):
        view.text = "Too early"


def _focus_in(widget: Widget) -> None:
    """Give the focus to `widget`, or to its part that the user moves around, not a field."""
    focusable = [
        part
        for part in widget.walk_children(with_self=True)
        if isinstance(part, Widget) and part.focusable and not isinstance(part, (Input, Button))
    ]
    focusable[0].focus()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "name", ["chart", "pie", "heatmap", "image", "table", "source_table", "console"]
)
async def test_a_view_enlarged_by_its_key_takes_the_screen_then_its_place_again(
    name: str,
) -> None:
    view = EveryViewMainView()
    app = _app_of(view)
    widget = _widget(getattr(view, name))

    async with app.run_test(size=(80, 40)) as pilot:
        await pilot.pause()
        own = widget.region
        _focus_in(widget)

        await pilot.press("f")
        await pilot.pause()
        assert app.screen.maximized is widget
        assert widget.region.height > 30
        assert widget.region.height > 2 * max(own.height, VIEW_HEIGHT // 16)

        await pilot.press("escape")
        await pilot.pause()
        assert app.screen.maximized is None
        assert widget.region == own


@pytest.mark.asyncio
async def test_escape_in_an_enlarged_table_s_search_empties_it_first() -> None:
    view = EnlargeMainView()
    app = _app_of(view)
    table = _widget(view.router.results.table)

    async with app.run_test(size=(80, 40)) as pilot:
        await pilot.pause()
        _focus_in(table)
        await pilot.press("f")
        search = table.query(ComposeSearchInput).first()
        search.focus()
        await pilot.press("R", "u", "n")
        assert search.value == "Run"

        await pilot.press("escape")
        assert search.value == ""
        assert app.screen.maximized is table

        await pilot.press("escape")
        assert app.screen.maximized is None


@pytest.mark.asyncio
async def test_an_enlarged_view_goes_back_as_its_page_or_tab_changes_or_a_view_around_hides() -> (
    None
):
    view = EnlargeMainView()
    app = _app_of(view)
    results = view.router.results
    chart = _widget(results.row.chart)
    tab_chart = _widget(view.router.other.tabs.plot.chart)

    async with app.run_test(size=(80, 40)) as pilot:
        await pilot.pause()
        own = chart.region
        chart.focus()
        await pilot.press("f")
        assert app.screen.maximized is chart

        view.router.navigate("other")
        await pilot.pause()
        assert app.screen.maximized is None
        tab_chart.focus()
        await pilot.press("f")
        assert app.screen.maximized is tab_chart

        view.router.other.tabs.current_index = 1
        await pilot.pause()
        assert app.screen.maximized is None

        view.router.navigate("results")
        await _wait_until(pilot, lambda: chart.region == own)
        chart.focus()
        await pilot.press("f")
        assert app.screen.maximized is chart

        results.row.is_visible = False
        await pilot.pause()
        assert app.screen.maximized is None


@pytest.mark.asyncio
async def test_an_enlarged_view_goes_back_as_its_key_goes_or_it_is_taken_away() -> None:
    view = EnlargeMainView()
    app = _app_of(view)
    results = view.router.results
    chart = _widget(results.row.chart)

    async with app.run_test(size=(80, 40)) as pilot:
        await pilot.pause()
        chart.focus()
        await pilot.press("f")
        assert app.screen.maximized is chart

        results.row.chart.can_enlarge = False
        await pilot.pause()
        assert app.screen.maximized is None
        await pilot.press("f")
        assert app.screen.maximized is None

        # a record's chart, taken away with its record
        charts = view.router.other.charts
        charts.items = ["Run 1"]
        view.router.navigate("other")
        await pilot.pause()
        record_chart = _widget(charts.item_views[0])
        record_chart.focus()
        await pilot.press("f")
        assert app.screen.maximized is record_chart

        charts.items = []
        await pilot.pause()
        assert not record_chart.is_attached
        assert app.screen.maximized is None


@pytest.mark.asyncio
async def test_the_enlarge_key_says_the_view_s_texts_of_each_state() -> None:
    view = EnlargeMainView()
    app = _app_of(view)
    chart = view.router.results.row.chart

    async with app.run_test(size=(80, 40)) as pilot:
        await pilot.pause()
        _widget(chart).focus()
        chart.enlarge_text = "Agrandir"
        chart.restore_text = "Réduire"
        await pilot.pause()
        assert app.screen.active_bindings["f"].binding.description == "Agrandir"

        await pilot.press("f")
        await pilot.pause()
        assert app.screen.active_bindings["f"].binding.description == "Réduire"

        await pilot.press("f")  # puts it back, as Escape does
        await pilot.pause()
        assert app.screen.maximized is None
        assert app.screen.active_bindings["f"].binding.description == "Agrandir"
