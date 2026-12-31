"""Textual labels, images, Markdown, console, metrics, notification and status."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from textual.content import Content
from textual.widgets import Static
from typing_extensions import Protocol, override

from composeui.core._views.content import matches_text
from composeui.core.backend import image_content, shown_index, shown_last_line, shown_lines_after
from composeui.core.renderer import ViewLike
from composeui.core.view import (
    ConsoleView,
    LogType,
    MetricView,
    NotificationBar,
    StatusBar,
    StatusZones,
    TextRole,
)
from composeui.textualcore._renderers.forms import _widget_of
from composeui.textualcore.textualrenderer import PIXELS_PER_ROW, TextualWidgetRenderer
from composeui.textualcore.widgets.composebutton import ComposeButton
from composeui.textualcore.widgets.composeconsole import ComposeConsoleBox
from composeui.textualcore.widgets.composeimage import ComposeImage
from composeui.textualcore.widgets.composelabel import ComposeLabel
from composeui.textualcore.widgets.composemarkdown import ComposeMarkdown
from composeui.textualcore.widgets.composemetric import ComposeMetric
from composeui.textualcore.widgets.composenotificationbar import ComposeNotificationBar
from composeui.textualcore.widgets.composestatusbar import ComposeStatusBar, ComposeStatusZones

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from composeui.core.view import Better


class LabelViewLike(ViewLike, Protocol):
    text: str
    role: TextRole


class TextualLabelRenderer(TextualWidgetRenderer[LabelViewLike, ComposeLabel]):
    def __init__(self, view: LabelViewLike) -> None:
        super().__init__(view)
        self._refresh_dispatcher.update(
            {
                "text": self._refresh_text,
                "role": self._refresh_role,
            }
        )

    @override
    def render(self) -> None:
        if self._rendered_object is None:
            self._rendered_object = ComposeLabel(markup=False)

    @staticmethod
    def _refresh_text(_view: LabelViewLike, rendered_object: ComposeLabel, value: str) -> None:
        rendered_object.update(value)

    @staticmethod
    def _refresh_role(_view: LabelViewLike, rendered_object: ComposeLabel, value: TextRole) -> None:
        rendered_object.show_role(value)


class ImageViewLike(ViewLike, Protocol):
    image: Path | bytes | None
    description: str
    height: int | None


class TextualImageRenderer(TextualWidgetRenderer[ImageViewLike, ComposeImage]):
    def __init__(self, view: ImageViewLike) -> None:
        super().__init__(view)
        self._refresh_dispatcher.update(
            {
                "image": self._refresh_image,
                "description": self._refresh_description,
                "height": self._refresh_height,
            }
        )

    @override
    def render(self) -> None:
        if self._rendered_object is None:
            self._rendered_object = ComposeImage()

    @override
    def fill(self, minimum_height: int | None = None) -> None:
        super().fill(minimum_height)
        assert self._rendered_object is not None
        self._rendered_object.fill()

    @staticmethod
    def _refresh_image(
        _view: ImageViewLike, rendered_object: ComposeImage, value: Path | bytes | None
    ) -> None:
        rendered_object.set_image(image_content(value))

    @staticmethod
    def _refresh_description(
        _view: ImageViewLike, rendered_object: ComposeImage, value: str
    ) -> None:
        rendered_object.set_description(value)

    @staticmethod
    def _refresh_height(
        _view: ImageViewLike, rendered_object: ComposeImage, value: int | None
    ) -> None:
        rendered_object.set_image_height(value)

    @override
    def _grow(self, *, grows: bool) -> None:
        image = self._rendered_object
        assert image is not None
        image.fill(fills=grows or self.fills)


class MarkdownViewLike(ViewLike, Protocol):
    text: str
    max_height: int | None


class TextualMarkdownRenderer(TextualWidgetRenderer[MarkdownViewLike, ComposeMarkdown]):
    """A `Markdown`, whose links open in the browser (Textual's `open_links`)."""

    def __init__(self, view: MarkdownViewLike) -> None:
        super().__init__(view)
        self._refresh_dispatcher.update(
            {"text": self._refresh_text, "max_height": self._refresh_max_height}
        )

    @override
    def render(self) -> None:
        if self._rendered_object is None:
            self._rendered_object = ComposeMarkdown()

    @staticmethod
    def _refresh_max_height(
        _view: MarkdownViewLike, rendered_object: ComposeMarkdown, value: int | None
    ) -> None:
        rendered_object.set_most_lines(
            None if value is None else max(1, round(value / PIXELS_PER_ROW))
        )

    @staticmethod
    def _refresh_text(
        _view: MarkdownViewLike, rendered_object: ComposeMarkdown, value: str
    ) -> None:
        # not awaited: Textual mounts the new blocks in a task, one update after another
        rendered_object.update(value)


class ConsoleViewLike(ViewLike, Protocol):
    text: str
    max_lines: int
    line_count: int
    last_line: str
    ansi_colors: bool
    texts: dict[str, str]
    export_filename: str
    height: int | None

    def export_text(self, path: Path) -> None: ...


class TextualConsoleRenderer(TextualWidgetRenderer[ConsoleViewLike, ComposeConsoleBox]):
    """The console's lines shown in a `ComposeConsole`, its new ones added to those it shows.

    Above it, the search bar (`ComposeConsoleBox`) shows the count of its matches.
    """

    def __init__(self, view: ConsoleViewLike) -> None:
        super().__init__(view)
        #: how many of the view's lines had ended when the console last showed them
        self._shown_count = 0
        #: the filter of the lines shown: a render shows every field, the filter too
        self._drawn_filter: Callable[[str], bool] | None = None
        self._refresh_dispatcher.update(
            {
                "max_lines": self._refresh_max_lines,
                "text": self._refresh_text,
                "line_count": self._refresh_line_count,
                # the text again: with its colors or without
                "ansi_colors": lambda view, box, value: self._show_text(view, box, colors=value),
                "line_filter": self._refresh_line_filter,
                "texts": self._refresh_texts,
                "export_filename": self._refresh_export_filename,
                "height": self._refresh_height,
                "mark": lambda view, box, _value: self._show_mark(view, box, is_moved=True),
            }
        )

    @override
    def render(self) -> None:
        if self._rendered_object is None:
            self._rendered_object = ComposeConsoleBox()
            console = self._rendered_object.log_view
            console.save_path_chosen.connect(self._view.export_text)
            console.matches_changed.connect(self._show_matches)

    @override
    def fill(self, minimum_height: int | None = None) -> None:
        assert self._rendered_object is not None
        self._rendered_object.set_text_height(None)
        super().fill(minimum_height)

    def _refresh_height(
        self, _view: ConsoleViewLike, rendered_object: ComposeConsoleBox, value: int | None
    ) -> None:
        if self.fills or rendered_object.is_maximized:
            return  # enlarged, it takes its height once back (`_grow`)
        rows = None if value is None else max(1, round(value / PIXELS_PER_ROW))
        rendered_object.set_text_height(rows)

    @override
    def _grow(self, *, grows: bool) -> None:
        box = self._rendered_object
        assert box is not None
        if grows:
            box.set_text_height(None)
        else:
            self._refresh_height(self._view, box, self._view.height)

    @staticmethod
    def _refresh_max_lines(
        view: ConsoleViewLike, rendered_object: ComposeConsoleBox, value: int
    ) -> None:
        assert isinstance(view, ConsoleView)
        rendered_object.log_view.set_max_lines(value)
        rendered_object.log_view.keep(len(view.shown_numbers))

    def _refresh_text(
        self, view: ConsoleViewLike, rendered_object: ComposeConsoleBox, _value: object
    ) -> None:
        self._show_text(view, rendered_object, colors=view.ansi_colors)

    def _refresh_line_filter(
        self,
        view: ConsoleViewLike,
        rendered_object: ComposeConsoleBox,
        value: Callable[[str], bool] | None,
    ) -> None:
        if value is not self._drawn_filter:
            self._show_text(view, rendered_object, colors=view.ansi_colors)

    def _show_text(self, view: ConsoleViewLike, box: ComposeConsoleBox, *, colors: bool) -> None:
        """Show the whole text, with its colors if `colors`: maybe not yet the view's."""
        # the view as it is now: the change has waited for the app's thread
        assert isinstance(view, ConsoleView)
        lines, styles = shown_lines_after(view, view.first_line)
        last_line, last_styles = shown_last_line(view)
        text = "\n".join([*lines, last_line])
        box.log_view.set_text(text, [*styles, last_styles] if colors else ())
        self._shown_count = view.line_count
        self._drawn_filter = view.line_filter
        self._show_mark(view, box, is_moved=False)

    @staticmethod
    def _show_mark(view: ConsoleViewLike, box: ComposeConsoleBox, *, is_moved: bool) -> None:
        """Mark the view's marked line, if shown, and scroll to it if `is_moved`."""
        assert isinstance(view, ConsoleView)
        if view.mark is not None:
            number, level = view.mark
            index = shown_index(view, number)
            if index is None:  # the filter hides it
                box.log_view.clear_mark()
            else:
                box.log_view.set_mark(index, _MARK_COLORS[level], is_moved=is_moved)

    def _refresh_line_count(
        self, view: ConsoleViewLike, rendered_object: ComposeConsoleBox, _value: int
    ) -> None:
        assert isinstance(view, ConsoleView)
        lines, line_styles = shown_lines_after(view, self._shown_count)
        last_line, last_styles = shown_last_line(view)
        styles: list[Any] = [*line_styles, last_styles] if view.ansi_colors else []
        # and the lines shown that the view dropped: without a filter, the widget drops them
        rendered_object.log_view.add(lines, last_line, styles, kept=len(view.shown_numbers))
        if view.mark is not None and view.mark[0] >= self._shown_count:
            # the line being written was marked: the filter may show it no longer, or now
            self._show_mark(view, rendered_object, is_moved=False)
        self._shown_count = view.line_count

    @staticmethod
    def _refresh_texts(
        _view: ConsoleViewLike, rendered_object: ComposeConsoleBox, value: dict[str, str]
    ) -> None:
        rendered_object.log_view.set_texts(save=value.get("save", ""), copy=value.get("copy", ""))
        rendered_object.set_search_text(value.get("search", ""))

    @staticmethod
    def _refresh_export_filename(
        _view: ConsoleViewLike, rendered_object: ComposeConsoleBox, value: str
    ) -> None:
        rendered_object.log_view.export_filename = value

    def _show_matches(self, current: int, count: int) -> None:
        """Show the search's count of matches: none without a search."""
        assert self._rendered_object is not None
        box = self._rendered_object
        box.matches.update(matches_text(self._view.texts, box.search.value, current, count))


class MetricViewLike(ViewLike, Protocol):
    label: str
    value: str
    delta: float | None
    delta_text: str
    delta_format: str
    better: Better


class TextualMetricRenderer(TextualWidgetRenderer[MetricViewLike, ComposeMetric]):
    def __init__(self, view: MetricViewLike) -> None:
        super().__init__(view)
        self._refresh_dispatcher.update(
            {
                "label": self._refresh_label,
                "value": self._refresh_value,
                "delta": self._refresh_delta,
                "delta_text": self._refresh_delta_text,
                "delta_format": self._refresh_delta_format,
                "better": self._refresh_better,
            }
        )

    @override
    def render(self) -> None:
        if self._rendered_object is None:
            self._rendered_object = ComposeMetric()

    @staticmethod
    def _refresh_label(_view: MetricViewLike, rendered_object: ComposeMetric, value: str) -> None:
        rendered_object.label.update(value)

    @staticmethod
    def _refresh_value(_view: MetricViewLike, rendered_object: ComposeMetric, value: str) -> None:
        rendered_object.value.update(value)

    @staticmethod
    def _refresh_delta(
        view: MetricViewLike, rendered_object: ComposeMetric, value: float | None
    ) -> None:
        TextualMetricRenderer._show_badge(
            rendered_object, value, view.delta_text, view.delta_format, view.better
        )

    @staticmethod
    def _refresh_delta_text(
        view: MetricViewLike, rendered_object: ComposeMetric, value: str
    ) -> None:
        TextualMetricRenderer._show_badge(
            rendered_object, view.delta, value, view.delta_format, view.better
        )

    @staticmethod
    def _refresh_delta_format(
        view: MetricViewLike, rendered_object: ComposeMetric, value: str
    ) -> None:
        TextualMetricRenderer._show_badge(
            rendered_object, view.delta, view.delta_text, value, view.better
        )

    @staticmethod
    def _refresh_better(
        view: MetricViewLike, rendered_object: ComposeMetric, value: Better
    ) -> None:
        TextualMetricRenderer._show_badge(
            rendered_object, view.delta, view.delta_text, view.delta_format, value
        )

    @staticmethod
    def _show_badge(
        rendered_object: ComposeMetric,
        delta: float | None,
        delta_text: str,
        delta_format: str,
        better: Better,
    ) -> None:
        if delta is None:
            rendered_object.set_delta("", 0)
        else:
            rendered_object.set_delta(
                MetricView.badge(delta, delta_text, delta_format),
                MetricView.badge_sign(delta, better),
            )


class LogViewLike(ViewLike, Protocol):
    log_message: str
    log_type: LogType


class TextualLogRenderer(TextualWidgetRenderer[LogViewLike, ComposeLabel]):
    _is_row_part = True

    def __init__(self, view: LogViewLike) -> None:
        super().__init__(view)
        self._refresh_dispatcher.update(
            {
                "is_visible": self._refresh_log_visible,
                "log_message": self._refresh_log_message,
                "log_type": self._refresh_log_type,
                # read by `run_validator`; its message shows through `log_message`
                "validator": self._ignore,
            }
        )

    def _ignore(self, _view: LogViewLike, _rendered_object: object, _value: object) -> None:
        pass

    @override
    def render(self) -> None:
        if self._rendered_object is None:
            self._rendered_object = ComposeLabel(markup=False)
            # default `width: auto` sizes to the unwrapped text - fine for a short
            # label, but a long validation message would silently overflow past the
            # terminal width and get clipped instead of wrapping.
            self._rendered_object.styles.width = "1fr"

    def _refresh_log_visible(
        self, view: LogViewLike, rendered_object: ComposeLabel, value: bool
    ) -> None:
        # empty, it takes no room
        self._refresh_visible(view, rendered_object, value=value and view.log_message != "")

    def _refresh_log_message(
        self, view: LogViewLike, rendered_object: ComposeLabel, value: str
    ) -> None:
        self._refresh_visible(view, rendered_object, value=view.is_visible and value != "")
        rendered_object.update(value)

    @staticmethod
    def _refresh_log_type(
        _view: LogViewLike, rendered_object: ComposeLabel, value: LogType
    ) -> None:
        # in the theme's colors, as a label of the role
        rendered_object.show_role(_LOG_ROLES[value])


#: a marked line's background, by its level: a variable of the theme
_MARK_COLORS = {
    LogType.ERROR: "error-muted",
    LogType.WARNING: "warning-muted",
    LogType.INFO: "primary-muted",
}


#: the role whose look a log's message takes, by its type
_LOG_ROLES = {
    LogType.ERROR: TextRole.ERROR,
    LogType.WARNING: TextRole.WARNING,
    LogType.INFO: TextRole.BODY,
}


class TextualNotificationBarRenderer(
    TextualWidgetRenderer[NotificationBar, ComposeNotificationBar]
):
    """A bordered line above the content, outside its scrolling: the message and a close button."""

    def __init__(self, view: NotificationBar) -> None:
        super().__init__(view)
        self._label = Static(markup=False, classes="-message")
        self._close = ComposeButton()
        #: the last message sent to the system: the render's refresh sends none
        self._sent_number = view.system_number
        self._refresh_dispatcher.update(
            {
                "is_visible": self._refresh_shown,
                "message": self._refresh_message,
                "kind": self._refresh_kind,
                "timeout": self._noop,
                "close_text": self._refresh_close_text,
                "title": self._noop,  # a bell has none
                "system_message": self._noop,
                "system_number": self._refresh_system_number,
                "permission": self._noop,
                "permission_asks": self._noop,  # a terminal asks no permission
            }
        )

    @override
    def render(self) -> None:
        if self._rendered_object is None:
            self._label.styles.width = "1fr"
            self._close.label = Content("✕")
            self._close.compact = True
            self._close.styles.min_width = 3  # a button's default fits a word, not a cross
            self._close.styles.width = "auto"
            self._close.clicked.connect(self._dismiss)
            self._rendered_object = ComposeNotificationBar(self._label, self._close)

    def _dismiss(self) -> None:
        self._view.dismiss(self._view.number)

    @staticmethod
    def _refresh_shown(
        view: NotificationBar, rendered_object: ComposeNotificationBar, _value: bool
    ) -> None:
        # an empty bar takes no room
        rendered_object.display = view.is_visible and view.message != ""

    def _refresh_message(
        self, view: NotificationBar, rendered_object: ComposeNotificationBar, value: str
    ) -> None:
        self._label.update(value)
        rendered_object.display = view.is_visible and value != ""

    def _refresh_kind(
        self, _view: NotificationBar, rendered_object: ComposeNotificationBar, value: LogType
    ) -> None:
        rendered_object.show_kind(value)

    def _refresh_close_text(
        self, _view: NotificationBar, _bar: ComposeNotificationBar, value: str
    ) -> None:
        self._close.tooltip = value

    def _refresh_system_number(
        self, _view: NotificationBar, bar: ComposeNotificationBar, value: int
    ) -> None:
        if value <= self._sent_number:
            return
        self._sent_number = value
        # the terminal's own focus, which it reports when it can; else always in front. Not
        # before the app runs (no `app` yet): the bar shows the message once it does
        if bar.is_attached and not bar.app.app_focus:
            bar.app.bell()

    @staticmethod
    def _noop(_view: NotificationBar, _bar: ComposeNotificationBar, _value: Any) -> None:
        pass


class TextualStatusBarRenderer(TextualWidgetRenderer[StatusBar, ComposeStatusBar]):
    def __init__(self, view: StatusBar) -> None:
        super().__init__(view)
        self._refresh_dispatcher.update(
            {
                "message": self._refresh_message,
                "timeout": self._noop,  # read by the view's timer at each message
            }
        )

    @override
    def render(self) -> None:
        if self._rendered_object is None:
            self._rendered_object = ComposeStatusBar()

    @staticmethod
    def _refresh_message(_view: StatusBar, rendered_object: ComposeStatusBar, value: str) -> None:
        rendered_object.message.update(value)

    @staticmethod
    def _noop(_view: StatusBar, _bar: ComposeStatusBar, _value: Any) -> None:
        pass


class TextualStatusZonesRenderer(TextualWidgetRenderer[StatusZones, ComposeStatusZones]):
    """The zones side by side, which the main renderer docks in the screen's status bar."""

    @override
    def render(self) -> None:
        if self._rendered_object is None:
            zones = [
                widget
                for zone in self._view.children_views
                if (widget := _widget_of(zone)) is not None
            ]
            self._rendered_object = ComposeStatusZones(*zones)
