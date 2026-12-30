"""The rules of the texts, images, consoles, metrics and messages on every backend."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Any, Union

import numpy as np
import pytest
from attrs import Factory

from composeui.core.view import (
    Better,
    CircleShape,
    ConsoleView,
    DimensionShape,
    DrawingView,
    ImageView,
    LabelView,
    LogType,
    LogView,
    MainView,
    MetricView,
    ProgressBarView,
    TextShape,
    child,
    define_view,
)
from tests.console import FIVES, MAX_LINES, ColoredRunMainView, FilteredRunMainView, RunMainView
from tests.markdown import HelpMainView
from tests.statuszones import ZonesMainView

if TYPE_CHECKING:
    from tests.contracts.driver import Driver

#: a text that a toolkit can read as markup or as a shortcut's letter
_PLAIN_TEXT = "<b>R&D</b> [b]& more"


@define_view
class _LogMainView(MainView):
    log: LogView = Factory(LogView)


@pytest.mark.asyncio
async def test_a_notification_shows_until_the_user_closes_it_and_then_takes_no_room(
    driver: Driver,
) -> None:
    main_view = MainView()
    notification = main_view.notification
    closes: list[str] = []
    notification.closed.connect(lambda: closes.append(notification.message))
    async with driver.open(main_view):
        assert driver.notification_message(notification) == ""
        async with driver.by_code():
            main_view.notify(_PLAIN_TEXT, LogType.WARNING)
        assert driver.notification_message(notification) == _PLAIN_TEXT
        async with driver.by_code():
            main_view.notify("Can't open b.txt", LogType.ERROR)
        assert driver.notification_message(notification) == "Can't open b.txt"

        await driver.close_notification(notification)
        assert driver.notification_message(notification) == ""
        assert closes == [""]  # once, after the message is gone

        async with driver.by_code():
            main_view.notify("Can't open b.txt", LogType.ERROR)  # the same message again
        assert driver.notification_message(notification) == "Can't open b.txt"
        async with driver.by_code():
            main_view.clear_notification()
        assert driver.notification_message(notification) == ""
        assert closes == [""]  # the user didn't close it


@pytest.mark.asyncio
async def test_a_disabled_notification_keeps_its_message(driver: Driver) -> None:
    main_view = MainView()
    async with driver.open(main_view):
        async with driver.by_code():
            main_view.notify("Can't open b.txt", LogType.ERROR)
            main_view.notification.is_enabled = False
        await driver.close_notification(main_view.notification)
        assert driver.notification_message(main_view.notification) == "Can't open b.txt"


@pytest.mark.asyncio
async def test_a_status_bar_shows_a_message_after_a_change_of_its_timeout(driver: Driver) -> None:
    view = MainView()
    bar = view.status_bar

    async with driver.open(view):
        async with driver.by_code():
            bar.timeout = 0  # no timer clears the message during the test
        async with driver.by_code():
            bar.show_message("Saved")
        assert driver.status_message(bar) == "Saved"


@pytest.mark.asyncio
async def test_a_status_bar_s_zones_stay_shown_while_messages_come_and_go(driver: Driver) -> None:
    view = ZonesMainView()
    bar, zones = view.status_bar, view.zones
    bar.timeout = 0  # no timer clears the message during the test
    last_run = zones.last_run.text

    async with driver.open(view):
        assert driver.status_zones(view) == ["Ready", last_run, "40"]
        async with driver.by_code():
            bar.show_message("Saved")
        assert (driver.status_message(bar), driver.status_zones(view)) == (
            "Saved",
            ["Ready", last_run, "40"],
        )

        async with driver.by_code():
            zones.state.text = "Running"
            zones.progress.value = 70
        assert driver.status_message(bar) == "Saved"
        assert driver.status_zones(view) == ["Running", last_run, "70"]

        async with driver.by_code():
            bar.clear_message()
            zones.progress.is_visible = False
        assert (driver.status_message(bar), driver.status_zones(view)) == (
            "",
            ["Running", last_run],
        )

        async with driver.by_code():
            zones.is_visible = False
        assert driver.status_zones(view) == []


@pytest.mark.asyncio
async def test_a_log_shows_the_message_of_a_validator_set_once_shown(driver: Driver) -> None:
    view = _LogMainView()
    log = view.log

    async with driver.open(view):
        async with driver.by_code():
            log.set_validator(lambda: "Required")
            log.run_validator()
        assert driver.log_text(log) == "Required"


@define_view
class _ContentMainView(MainView):
    label: LabelView = child(LabelView, text=_PLAIN_TEXT)
    drawing: DrawingView = child(DrawingView, height=80)
    progress: ProgressBarView = child(ProgressBarView)
    metric: MetricView = child(MetricView, label=_PLAIN_TEXT, value="3")
    picture: ImageView = child(ImageView, description=_PLAIN_TEXT)


@define_view
class _ErrorsMainView(MainView):
    """The errors of a run's output, whose whole text the user saves."""

    output: ConsoleView = child(
        ConsoleView,
        line_filter=lambda line: line.startswith("Error"),
        export_filename="run é.log",
    )


@pytest.mark.asyncio
async def test_a_label_shows_its_text_as_it_is_with_its_line_breaks(driver: Driver) -> None:
    view = _ContentMainView()

    async with driver.open(view):
        assert driver.label_text(view.label) == _PLAIN_TEXT

        async with driver.by_code():
            view.label.text = "Plan\n<i>Steel</i>"
        assert driver.label_text(view.label) == "Plan\n<i>Steel</i>"


@pytest.mark.asyncio
async def test_a_markdown_text_shows_formatted_and_its_html_as_text(driver: Driver) -> None:
    view = HelpMainView()

    async with driver.open(view):
        expected = [("h1", "Help"), ("item", "Open a study"), ("item", "Run it")]
        await driver.wait_until(lambda: driver.markdown_blocks(view.help) == expected)

        async with driver.by_code():
            view.help.text = (
                "## Results\n\nAll [done](https://example.com), <b>twice</b>.\n\n<p>End</p>"
            )
        changed = [("h2", "Results"), ("text", "All done, <b>twice</b>."), ("text", "<p>End</p>")]
        await driver.wait_until(lambda: driver.markdown_blocks(view.help) == changed)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "image", [None, b"not an image", Path("missing.png")], ids=["none", "unreadable", "no file"]
)
async def test_an_image_that_can_t_be_drawn_shows_its_description_as_it_is(
    driver: Driver, image: Union[Path, bytes, None]
) -> None:
    view = _ContentMainView()
    view.picture.image = image

    async with driver.open(view):
        assert driver.image_text(view.picture) == _PLAIN_TEXT

        async with driver.by_code():
            view.picture.description = "A curve"
        assert driver.image_text(view.picture) == "A curve"


@pytest.mark.asyncio
async def test_a_drawing_is_described_by_its_description_or_else_by_its_texts(
    driver: Driver,
) -> None:
    view = _ContentMainView()
    drawing = view.drawing

    async with driver.open(view):
        async with driver.by_code():
            drawing.shapes = [
                TextShape((0, 0), "F = 25 kN"),
                CircleShape((1, 1), 1),
                DimensionShape((0, 0), (2, 0), "2 m"),
            ]
        assert driver.drawing_text(drawing) == "F = 25 kN, 2 m"

        async with driver.by_code():
            drawing.description = _PLAIN_TEXT
        assert driver.drawing_text(drawing) == _PLAIN_TEXT


@pytest.mark.asyncio
async def test_a_progress_bar_shows_its_steps_within_its_range(driver: Driver) -> None:
    view = _ContentMainView()
    bar = view.progress

    async with driver.open(view):
        assert driver.progress(bar) == (0, 100)

        async with driver.by_code():
            bar.value = 40
        assert driver.progress(bar) == (40, 100)
        async with driver.by_code():
            bar.maximum = 200
        assert driver.progress(bar) == (40, 200)
        async with driver.by_code():
            bar.value = 250  # a count past its total: a full bar
        assert driver.progress(bar) == (200, 200)
        async with driver.by_code():
            bar.maximum = 30
        assert driver.progress(bar) == (30, 30)

        async with driver.by_code():
            bar.maximum = None
        assert driver.progress(bar) is None
        async with driver.by_code():
            bar.maximum = 300  # its length known at last
        assert driver.progress(bar) == (250, 300)


@pytest.mark.asyncio
async def test_a_metric_shows_its_change_in_a_badge_only_when_it_has_one(driver: Driver) -> None:
    view = _ContentMainView()
    metric = view.metric

    async with driver.open(view):
        assert driver.metric_texts(metric) == [_PLAIN_TEXT, "3"]

        async with driver.by_code():
            metric.label = "Running"
            metric.value = "12.5 GB"
            metric.delta_format = ".1f"  # no change given yet: still no badge
            metric.delta_text = "since yesterday"
        assert driver.metric_texts(metric) == ["Running", "12.5 GB"]
        async with driver.by_code():
            metric.delta = 2
        assert driver.metric_texts(metric) == ["Running", "12.5 GB", "↑ 2.0 since yesterday"]

        async with driver.by_code():
            fall_from_pandas: Any = np.float64(-1.5)  # numpy 2.0's stubs don't make it a float
            metric.delta = fall_from_pandas
        assert driver.metric_texts(metric)[2:] == ["↓ 1.5 since yesterday"]
        async with driver.by_code():
            metric.delta_format = ".2f"
        assert driver.metric_texts(metric)[2:] == ["↓ 1.50 since yesterday"]
        async with driver.by_code():
            metric.delta_text = ""
        assert driver.metric_texts(metric)[2:] == ["↓ 1.50"]

        async with driver.by_code():
            metric.delta = None
        assert driver.metric_texts(metric) == ["Running", "12.5 GB"]


@pytest.mark.asyncio
async def test_a_metric_s_badge_is_green_for_a_change_the_better_way_and_red_for_the_other(
    driver: Driver,
) -> None:
    view = _ContentMainView()
    metric = view.metric
    metric.delta = 2

    async with driver.open(view):
        assert driver.badge_color(metric) == "green"
        async with driver.by_code():
            metric.delta = -2
        assert driver.badge_color(metric) == "red"

        async with driver.by_code():
            metric.better = Better.LOWER
        assert driver.badge_color(metric) == "green"
        async with driver.by_code():  # its next changes keep the way
            metric.delta = 2
            metric.delta_text = "today"
            metric.delta_format = ".1f"
        assert driver.badge_color(metric) == "red"

        async with driver.by_code():
            metric.delta = 0
        assert driver.badge_color(metric) == "gray"
        async with driver.by_code():
            metric.delta = 2
            metric.better = Better.NEITHER
        assert driver.badge_color(metric) == "gray"


@pytest.mark.asyncio
async def test_a_console_shows_the_lines_that_come_and_drops_the_oldest(driver: Driver) -> None:
    view = RunMainView()
    output = view.output
    steps = [f"Step {step}" for step in range(1, 61)]

    async with driver.open(view):
        assert driver.console_text(output) == "Ready <ok>\n"

        async with driver.by_code():
            view.run.clicked.emit()
        assert driver.console_text(output) == "\n".join(
            ["Ready <ok>", *steps[:30], "Progress 100%"]
        )
        async with driver.by_code():
            view.run.clicked.emit()  # its first line replaces the progress line
        assert driver.console_text(output) == "\n".join([*steps[-MAX_LINES:], "Progress 100%"])

        async with driver.by_code():
            output.max_lines = 2
        assert driver.console_text(output) == "Step 59\nStep 60\nProgress 100%"
        async with driver.by_code():
            output.text = "New run"
        assert driver.console_text(output) == "New run"


@pytest.mark.asyncio
async def test_a_console_shows_the_lines_of_its_filter_and_marks_one_only_once_shown(
    driver: Driver,
) -> None:
    view = FilteredRunMainView()
    output = view.output
    is_shown = output.line_filter

    async with driver.open(view):
        async with driver.by_code():
            view.run.clicked.emit()  # Ready, Step 1 to Step 30, then Progress 100%, hidden
        assert driver.console_text(output) == "\n".join([*FIVES, ""])
        async with driver.by_code():
            view.show_hidden.clicked.emit()
        assert driver.marked_lines(output) == []
        async with driver.by_code():
            view.run.clicked.emit()  # Step 5 and Step 10 go with the oldest lines
        fives = [f"Step {step}" for step in range(15, 61, 5)]
        assert driver.console_text(output) == "\n".join([*fives, ""])

        async with driver.by_code():
            view.all_lines.clicked.emit()
        assert driver.console_text(output) == output.text
        assert driver.marked_lines(output) == ["Step 24"]

        # the line being written, marked, then hidden as it ends: the next line isn't marked
        async with driver.by_code():
            output.line_filter = is_shown
            output.append("\nStep 65")
            output.show_line(output.line_count)
        assert driver.marked_lines(output) == ["Step 65"]
        async with driver.by_code():
            output.append(" failed\nStep 70\n")
        assert driver.console_text(output) == "\n".join([*fives, "Step 70", ""])
        assert driver.marked_lines(output) == []
        async with driver.by_code():
            output.max_lines = 3  # Progress 100%, Step 65 failed and Step 70 kept
        assert driver.console_text(output) == "Step 70\n"


@pytest.mark.asyncio
async def test_a_console_shows_its_ansi_colors_and_drops_them_when_asked(driver: Driver) -> None:
    view = ColoredRunMainView()
    output = view.output

    async with driver.open(view):
        assert driver.console_text(output) == "ERROR <x> bg\ngreen"
        parts = [("ERR", "#cd3131 bold"), ("bg", "on #0dbc79"), ("green", "#0dbc79")]
        assert driver.styled_parts(output) == parts

        async with driver.by_code():
            view.more.clicked.emit()  # the green line ends, a plain one comes
        assert driver.console_text(output) == "ERROR <x> bg\ngreen blue\nerror again\n"
        ended = [("green ", "#0dbc79"), ("blue", "#2472c8 italic underline")]
        assert driver.styled_parts(output) == [*parts[:2], *ended]

        async with driver.by_code():
            output.ansi_colors = False
        assert driver.styled_parts(output) == []


@pytest.mark.asyncio
async def test_a_console_saves_its_whole_text_under_the_name_it_offers(
    driver: Driver, tmp_path: Path
) -> None:
    view = _ErrorsMainView()
    view.status_bar.timeout = 0  # else a timer clears "Saved" after the test, its window gone
    output = view.output
    output.append("Ready <ok>\nError 1\n")

    async with driver.open(view):
        async with driver.by_code():
            output.append("Step 1")  # the line being written too
        assert driver.console_text(output) == "Error 1\n"

        path = await driver.save_console(output, tmp_path)
        assert path == tmp_path / "run é.log"
        assert path.read_text(encoding="utf-8") == "Ready <ok>\nError 1\nStep 1"
