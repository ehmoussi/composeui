"""The texts, images, consoles, metrics and messages, on Textual."""

from __future__ import annotations

from typing import TYPE_CHECKING, Literal, Optional

from textual.widgets import (
    Button,
    Input,
    Label,
    Markdown,
    ProgressBar,
    Static,
)
from textual.widgets.markdown import MarkdownBlock
from textual_fspicker import FileSave

from composeui.textualcore.widgets.composeconsole import ComposeConsoleBox
from composeui.textualcore.widgets.composeimage import ComposeImage
from composeui.textualcore.widgets.composemetric import ComposeMetric
from composeui.textualcore.widgets.composestatusbar import ComposeStatusBar
from tests.contracts.driver import check_worked
from tests.contracts.support import color_name, look_of, status_groups
from tests.contracts.textualdriver.base import TextualBase, _widget

if TYPE_CHECKING:
    from pathlib import Path

    from rich.style import Style
    from textual.strip import Strip

    from composeui.core.view import MainView, View
    from composeui.textualcore.widgets.composeconsole import ComposeConsole


class TextualContent(TextualBase):
    def notification_message(self, view: View) -> str:
        bar = _widget(view)
        if bar.region.area == 0:
            return ""
        message = str(bar.query_one(".-message", Static).render())
        assert message != ""  # a bar that takes room holds a message
        return message

    async def close_notification(self, view: View) -> None:
        await self._click(_widget(view).query_one(Button))

    def status_message(self, view: View) -> str:
        bar = _widget(view)
        assert isinstance(bar, ComposeStatusBar)
        return str(bar.message.render())

    def status_zones(self, view: MainView) -> list[str]:
        for group in status_groups(view):
            check_worked(group)
        bar = _widget(view.status_bar)
        # no width: hidden, or in a group hidden
        zones = [zone for zone in bar.query("ComposeLabel, ProgressBar") if zone.region.width > 0]
        return [
            f"{zone.progress:.0f}" if isinstance(zone, ProgressBar) else str(zone.render())
            for zone in sorted(zones, key=lambda zone: zone.region.x)
        ]

    def log_text(self, view: View) -> str:
        return str(_widget(view).render())

    def label_text(self, view: View) -> str:
        return str(_widget(view).render())

    def markdown_blocks(self, view: View) -> list[tuple[str, str]]:
        markdown = _widget(view)
        assert isinstance(markdown, Markdown)
        blocks = []
        for block in markdown.query("MarkdownHeader, MarkdownParagraph").results(MarkdownBlock):
            name = type(block).__name__.removeprefix("Markdown")
            if name != "Paragraph":
                kind = name.lower()  # "h1"
            else:
                kind = "text" if block.parent is markdown else "item"
            blocks.append((kind, str(block.render())))
        return blocks

    def image_text(self, view: View) -> str:
        image = _widget(view)
        assert isinstance(image, ComposeImage)
        description = image.query_one(Label)
        assert description.region.area > 0
        return str(description.render())

    def drawing_text(self, view: View) -> str:
        drawing = _widget(view)
        return drawing.render_line(drawing.size.height - 1).text.strip()

    def progress(self, view: View) -> Optional[tuple[int, int]]:
        bar = _widget(view)
        assert isinstance(bar, ProgressBar)
        return None if bar.total is None else (round(bar.progress), round(bar.total))

    def metric_texts(self, view: View) -> list[str]:
        labels = [label for label in _widget(view).query(Label) if label.region.area > 0]
        return [str(label.render()) for label in sorted(labels, key=lambda label: label.region.y)]

    def badge_color(self, view: View) -> Literal["green", "red", "gray"]:
        metric = _widget(view)
        assert isinstance(metric, ComposeMetric)
        assert metric.badge.region.area > 0
        color = metric.badge.styles.color
        return color_name(color.r, color.g, color.b)

    def console_text(self, view: View) -> str:
        return "\n".join(_console(view).lines)

    def marked_lines(self, view: View) -> list[str]:
        console = _console(view)
        plain = console.rich_style.bgcolor
        return [
            strip.text.rstrip()
            for strip in _drawn_lines(console)
            # the background of its last cell, past its text
            if (style := list(strip)[-1].style) is not None and style.bgcolor != plain
        ]

    def styled_parts(self, view: View) -> list[tuple[str, str]]:
        console = _console(view)
        return [
            (segment.text, look)
            for strip in _drawn_lines(console)
            for segment in strip
            if segment.style is not None
            and (look := _look(segment.style, console.rich_style)) != ""
        ]

    async def save_console(self, view: View, folder: Path) -> Path:
        assert self._pilot is not None
        await self._focus(_console(view))
        await self._press("s")
        dialog = self._pilot.app.screen
        assert isinstance(dialog, FileSave)
        name = dialog.query_one(Input)
        path = folder / name.value
        name.value = str(path)
        await self._focus(name)
        await self._press("enter")
        await self.wait_until(path.exists)
        return path


def _console(view: View) -> ComposeConsole:
    box = _widget(view)
    assert isinstance(box, ComposeConsoleBox)
    return box.log_view


def _drawn_lines(console: ComposeConsole) -> list[Strip]:
    """Draw each line of `console`, one out of sight too."""
    width = console.size.width
    return [
        console._render_line(line, 0, width)  # noqa: SLF001 (`render_line` draws those in sight)
        for line in range(len(console.lines))
    ]


def _look(style: Style, plain: Style) -> str:
    return look_of(
        None if style.color is None or style.color == plain.color else style.color.name,
        None if style.bgcolor is None or style.bgcolor == plain.bgcolor else style.bgcolor.name,
        is_bold=bool(style.bold),
        is_italic=bool(style.italic),
        is_underlined=bool(style.underline),
    )
