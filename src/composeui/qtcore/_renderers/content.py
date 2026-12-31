"""Qt renderers for labels, images, Markdown, console, metrics, log, notification, status bar."""

from __future__ import annotations

import functools
from pathlib import Path
from typing import TYPE_CHECKING, Any

from qtpy.QtCore import Qt
from qtpy.QtGui import QColor, QTextDocument
from qtpy.QtWidgets import (
    QApplication,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QSizePolicy,
    QStatusBar,
    QStyle,
    QSystemTrayIcon,
    QTextBrowser,
    QToolButton,
    QWidget,
)
from typing_extensions import Protocol, override

from composeui.core._views.content import (
    image_content,
    shown_index,
    shown_last_line,
    shown_lines_after,
)
from composeui.core.renderer import ViewLike
from composeui.core.view import (
    ConsoleView,
    LogType,
    MetricView,
    NotificationBar,
    NotificationPermission,
    StatusBar,
    StatusZones,
    TextRole,
)
from composeui.qtcore._renderers.containers import _place_capped
from composeui.qtcore._renderers.forms import _widget_of
from composeui.qtcore.qtrenderer import _QWIDGETSIZE_MAX, QtWidgetRenderer
from composeui.qtcore.qtslot import connect_slot
from composeui.qtcore.theme import set_theme_style, theme_color, theme_text_color
from composeui.qtcore.widgets.qcapped import QCappedTextBrowser
from composeui.qtcore.widgets.qconsole import QConsoleBox
from composeui.qtcore.widgets.qimagelabel import QImageLabel
from composeui.qtcore.widgets.qmetric import QMetric
from composeui.qtcore.widgets.qplaintext import plain_label
from composeui.qtcore.widgets.qtextrole import role_color, role_font, role_palette_color

if TYPE_CHECKING:
    from collections.abc import Callable

    from composeui.core.view import Better
    from composeui.qtcore.widgets.qenlarger import QEnlarger


class LabelViewLike(ViewLike, Protocol):
    text: str
    role: TextRole


class QtLabelRenderer(QtWidgetRenderer[LabelViewLike, QLabel]):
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
            self._rendered_object = plain_label()
            # a long line wraps to its page's width, as on the web, rather than widening the page
            self._rendered_object.setWordWrap(True)
            self.refresh()

    @staticmethod
    def _refresh_text(_view: LabelViewLike, rendered_object: QLabel, value: str) -> None:
        rendered_object.setText(value)

    @staticmethod
    def _refresh_role(_view: LabelViewLike, rendered_object: QLabel, value: TextRole) -> None:
        # a font that sets nothing takes all of the parent's, so the body text follows the app
        rendered_object.setFont(role_font(value))
        rendered_object.setForegroundRole(role_palette_color(value))
        if role_color(value) is None:
            set_theme_style(rendered_object)
        else:
            set_theme_style(rendered_object, lambda: f"QLabel {{ color : {role_color(value)}; }}")


class ImageViewLike(ViewLike, Protocol):
    image: Path | bytes | None
    description: str
    height: int | None


class QtImageRenderer(QtWidgetRenderer[ImageViewLike, QImageLabel]):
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
            self._rendered_object = QImageLabel()
            self.refresh()

    @staticmethod
    def _refresh_image(
        _view: ImageViewLike, rendered_object: QImageLabel, value: Path | bytes | None
    ) -> None:
        rendered_object.set_image(image_content(value))

    @staticmethod
    def _refresh_description(
        _view: ImageViewLike, rendered_object: QImageLabel, value: str
    ) -> None:
        rendered_object.setText(value)
        rendered_object.setAccessibleName(value)

    @override
    def fill(self, minimum_height: int | None = None) -> None:
        label = self._rendered_object
        assert label is not None
        label.fill()
        label.setMinimumHeight(0)
        label.setMaximumHeight(_QWIDGETSIZE_MAX)
        super().fill(minimum_height)

    @override
    def _grow(self, *, grows: bool) -> None:
        label = self._rendered_object
        assert label is not None
        if grows:
            label.fill()
            label.setMinimumHeight(0)
            label.setMaximumHeight(_QWIDGETSIZE_MAX)
        elif not self.fills:
            label.fill(fills=False)
            self._refresh_height(self._view, label, self._view.height)

    def _refresh_height(
        self, _view: ImageViewLike, rendered_object: QImageLabel, value: int | None
    ) -> None:
        rendered_object.set_image_height(value)
        if not self.fills:
            rendered_object.setMinimumHeight(0 if value is None else value)
            rendered_object.setMaximumHeight(_QWIDGETSIZE_MAX if value is None else value)


class MarkdownViewLike(ViewLike, Protocol):
    text: str
    max_height: int | None


class QtMarkdownRenderer(QtWidgetRenderer[MarkdownViewLike, QTextBrowser]):
    def __init__(self, view: MarkdownViewLike) -> None:
        super().__init__(view)
        self._refresh_dispatcher.update(
            {"text": self._refresh_text, "max_height": self._refresh_max_height}
        )

    @staticmethod
    def _refresh_max_height(
        _view: MarkdownViewLike, rendered_object: QTextBrowser, value: int | None
    ) -> None:
        # it scrolls the rest of its text
        rendered_object.setMaximumHeight(_QWIDGETSIZE_MAX if value is None else value)
        _place_capped(rendered_object, value)

    @override
    def render(self) -> None:
        if self._rendered_object is None:
            self._rendered_object = QCappedTextBrowser()
            self._rendered_object.setOpenExternalLinks(True)
            self.refresh()

    @staticmethod
    def _refresh_text(_view: MarkdownViewLike, rendered_object: QTextBrowser, value: str) -> None:
        # raw HTML shown as text, as on the web
        features = QTextDocument.MarkdownFeature
        rendered_object.document().setMarkdown(
            value, features.MarkdownDialectGitHub | features.MarkdownNoHTML
        )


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


class QtConsoleRenderer(QtWidgetRenderer[ConsoleViewLike, QConsoleBox]):
    """The console's lines shown in a `QConsole`, its new ones added to those it shows.

    Its search field highlights the matches, its Copy button copies the text shown to the
    clipboard, and its Save button asks where to save it, in Qt's file dialog.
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
                # the dialog's, read as it opens
                "export_filename": lambda _view, _box, _value: None,
                "height": self._refresh_height,
                "mark": lambda view, box, _value: self._show_mark(view, box, is_moved=True),
            }
        )

    @override
    def render(self) -> None:
        if self._rendered_object is None:
            self._rendered_object = QConsoleBox()
            self._connect(self._rendered_object.save.clicked, self._save)
            self._connect(self._rendered_object.copy.clicked, self._copy)
            text = self._rendered_object.text
            connect_slot(text.matches_changed, text, self._show_matches)  # the code's text too
            self.refresh()

    @override
    def fill(self, minimum_height: int | None = None) -> None:
        super().fill(minimum_height)
        assert self._rendered_object is not None
        self._rendered_object.set_text_height(None)

    def _refresh_height(
        self, _view: ConsoleViewLike, rendered_object: QConsoleBox, value: int | None
    ) -> None:
        is_enlarged = self._enlarger is not None and self._enlarger.is_enlarged
        rendered_object.set_text_height(None if self.fills or is_enlarged else value)

    @override
    def _place_enlarge_button(self, enlarger: QEnlarger) -> None:
        # beside Copy and Save, which it would cover over the corner
        assert self._rendered_object is not None
        enlarger.place_button(self._rendered_object.controls.addWidget)

    @override
    def _grow(self, *, grows: bool) -> None:
        box = self._rendered_object
        assert box is not None
        box.set_text_height(None if grows or self.fills else self._view.height)

    @staticmethod
    def _refresh_max_lines(view: ConsoleViewLike, rendered_object: QConsoleBox, value: int) -> None:
        assert isinstance(view, ConsoleView)
        rendered_object.text.set_max_lines(value)
        rendered_object.text.keep(len(view.shown_numbers))

    def _refresh_text(
        self, view: ConsoleViewLike, rendered_object: QConsoleBox, value: object
    ) -> None:
        self._show_text(view, rendered_object, colors=view.ansi_colors)

    def _refresh_line_filter(
        self,
        view: ConsoleViewLike,
        rendered_object: QConsoleBox,
        value: Callable[[str], bool] | None,
    ) -> None:
        if value is not self._drawn_filter:
            self._show_text(view, rendered_object, colors=view.ansi_colors)

    def _show_text(self, view: ConsoleViewLike, box: QConsoleBox, *, colors: bool) -> None:
        """Show the whole text, with its colors if `colors`: maybe not yet the view's."""
        assert isinstance(view, ConsoleView)
        lines, styles = shown_lines_after(view, view.first_line)
        last_line, last_styles = shown_last_line(view)
        box.text.set_text("\n".join([*lines, last_line]), [*styles, last_styles] if colors else ())
        self._shown_count = view.line_count
        self._drawn_filter = view.line_filter
        self._show_mark(view, box, is_moved=False)

    @staticmethod
    def _show_mark(view: ConsoleViewLike, box: QConsoleBox, *, is_moved: bool) -> None:
        """Mark the view's marked line, if shown, and scroll to it if `is_moved`."""
        assert isinstance(view, ConsoleView)
        if view.mark is not None:
            number, level = view.mark
            index = shown_index(view, number)
            if index is None:  # the filter hides it
                box.text.clear_mark()
            else:
                color = functools.partial(_mark_color, level)
                box.text.set_mark(index, color, is_moved=is_moved)

    def _refresh_line_count(
        self, view: ConsoleViewLike, rendered_object: QConsoleBox, value: int
    ) -> None:
        assert isinstance(view, ConsoleView)
        lines, line_styles = shown_lines_after(view, self._shown_count)
        last_line, last_styles = shown_last_line(view)
        styles: list[Any] = [*line_styles, last_styles] if view.ansi_colors else []
        # and the lines shown that the view dropped: without a filter, the widget drops them
        rendered_object.text.add(lines, last_line, styles, kept=len(view.shown_numbers))
        if view.mark is not None and view.mark[0] >= self._shown_count:
            # the line being written was marked: the filter may show it no longer, or now
            self._show_mark(view, rendered_object, is_moved=False)
        self._shown_count = value

    @staticmethod
    def _refresh_texts(
        _view: ConsoleViewLike, rendered_object: QConsoleBox, value: dict[str, str]
    ) -> None:
        rendered_object.set_texts(value)

    def _show_matches(self, current: int, count: int) -> None:
        assert self._rendered_object is not None
        self._rendered_object.show_matches(current, count, self._view.texts)

    def _copy(self) -> None:
        assert self._rendered_object is not None
        QApplication.clipboard().setText(self._rendered_object.text.toPlainText())

    def _save(self) -> None:
        """Ask where to save the text, and save it there."""
        assert self._rendered_object is not None
        path, _chosen = QFileDialog.getSaveFileName(
            self._rendered_object, self._view.texts.get("save", ""), self._view.export_filename
        )
        if path != "":
            self._view.export_text(Path(path))


#: a marked line's color, by its level: the theme's, else Qt's without a theme
_MARK_COLORS = {
    LogType.ERROR: ("error", "#dc2626"),
    LogType.WARNING: ("warning", "#d97706"),
    LogType.INFO: ("info", "#2563eb"),
}
#: how much of its color a marked line's background takes: its text reads on it, on a light
#: or a dark palette, in its own colors too
_MARK_ALPHA = 0.3


def _mark_color(level: LogType) -> QColor:
    """Get a marked line's background, in the current theme's color of `level`."""
    color = QColor(theme_color(*_MARK_COLORS[level]))
    color.setAlphaF(_MARK_ALPHA)
    return color


class MetricViewLike(ViewLike, Protocol):
    label: str
    value: str
    delta: float | None
    delta_text: str
    delta_format: str
    better: Better


class QtMetricRenderer(QtWidgetRenderer[MetricViewLike, QMetric]):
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
            self._rendered_object = QMetric()
            self.refresh()

    @staticmethod
    def _refresh_label(_view: MetricViewLike, rendered_object: QMetric, value: str) -> None:
        rendered_object.label.setText(value)

    @staticmethod
    def _refresh_value(_view: MetricViewLike, rendered_object: QMetric, value: str) -> None:
        rendered_object.value.setText(value)

    @staticmethod
    def _refresh_delta(view: MetricViewLike, rendered_object: QMetric, value: float | None) -> None:
        QtMetricRenderer._show_badge(
            rendered_object, value, view.delta_text, view.delta_format, view.better
        )

    @staticmethod
    def _refresh_delta_text(view: MetricViewLike, rendered_object: QMetric, value: str) -> None:
        QtMetricRenderer._show_badge(
            rendered_object, view.delta, value, view.delta_format, view.better
        )

    @staticmethod
    def _refresh_delta_format(view: MetricViewLike, rendered_object: QMetric, value: str) -> None:
        QtMetricRenderer._show_badge(
            rendered_object, view.delta, view.delta_text, value, view.better
        )

    @staticmethod
    def _refresh_better(view: MetricViewLike, rendered_object: QMetric, value: Better) -> None:
        QtMetricRenderer._show_badge(
            rendered_object, view.delta, view.delta_text, view.delta_format, value
        )

    @staticmethod
    def _show_badge(
        rendered_object: QMetric,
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


class QtLogRenderer(QtWidgetRenderer[LogViewLike, QLabel]):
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
            self._rendered_object = plain_label()
            self._rendered_object.setWordWrap(True)
            self.refresh()

    def _refresh_log_visible(self, view: LogViewLike, rendered_object: QLabel, value: bool) -> None:
        # empty, it takes no room
        self._refresh_visible(view, rendered_object, value=value and view.log_message != "")

    def _refresh_log_message(self, view: LogViewLike, rendered_object: QLabel, value: str) -> None:
        self._refresh_visible(view, rendered_object, value=view.is_visible and value != "")
        rendered_object.setText(value)

    @staticmethod
    def _refresh_log_type(_view: LogViewLike, rendered_object: QLabel, value: LogType) -> None:
        if value == LogType.ERROR:
            set_theme_style(
                rendered_object, lambda: f"QLabel {{ color : {theme_text_color('error', 'red')}; }}"
            )
        elif value == LogType.WARNING:
            set_theme_style(
                rendered_object,
                lambda: f"QLabel {{ color : {theme_text_color('warning', 'orange')}; }}",
            )
        else:
            set_theme_style(rendered_object)


#: a notification's accent, by its kind: its border and its tint behind, translucent, so it
#: reads on a light and a dark palette alike (as a metric's badge), as the web's alert does
_NOTIFICATION_ACCENTS = {
    LogType.ERROR: (220, 38, 38),
    LogType.WARNING: (217, 119, 6),
    LogType.INFO: (37, 99, 235),
}
_NOTIFICATION_ICONS = {
    LogType.ERROR: QStyle.StandardPixmap.SP_MessageBoxCritical,
    LogType.WARNING: QStyle.StandardPixmap.SP_MessageBoxWarning,
    LogType.INFO: QStyle.StandardPixmap.SP_MessageBoxInformation,
}
#: the close button: a cross without a frame, a round tint under the pointer. No hand
#: cursor: the button hides under the pointer, and WSLg's Wayland kept the hand until it moved
_NOTIFICATION_CLOSE_STYLE = (
    "QToolButton { border: none; border-radius: 11px; padding: 2px 6px; }"
    " QToolButton:hover { background: rgba(128, 128, 128, 0.25); }"
)


_TRAY_ICONS = {
    LogType.ERROR: QSystemTrayIcon.MessageIcon.Critical,
    LogType.WARNING: QSystemTrayIcon.MessageIcon.Warning,
    LogType.INFO: QSystemTrayIcon.MessageIcon.Information,
}


class QtNotificationBarRenderer(QtWidgetRenderer[NotificationBar, QFrame]):
    """A tinted line above the pages: an icon of its kind, the message, a button to close it.

    A message for the system (`MainView.notify_system`) also goes to the notification area,
    while the app isn't the one in front: with an icon there until the app is in front
    again, as a message of an icon that leaves at once can go with it. The taskbar shows
    that the window wants the user, also without a notification area (e.g. GNOME's).
    """

    def __init__(self, view: NotificationBar) -> None:
        super().__init__(view)
        self._label: QLabel | None = None
        self._icon: QLabel | None = None
        self._close: QToolButton | None = None
        self._tray: QSystemTrayIcon | None = None
        #: the last message sent to the system: the render's refresh sends none
        self._sent_number = view.system_number
        self._refresh_dispatcher.update(
            {
                "is_visible": self._refresh_shown,
                "message": self._refresh_message,
                "kind": self._refresh_kind,
                "timeout": self._noop,
                "close_text": self._refresh_close_text,
                "title": self._noop,  # read as the message goes to the system
                "system_message": self._noop,
                "system_number": self._refresh_system_number,
                "permission": self._noop,
                "permission_asks": self._noop,  # the desktop asks no permission
            }
        )

    @override
    def render(self) -> None:
        if self._rendered_object is None:
            frame = QFrame()
            frame.setObjectName("notification")
            layout = QHBoxLayout(frame)
            layout.setContentsMargins(12, 8, 8, 8)
            layout.setSpacing(10)
            label = plain_label()
            label.setWordWrap(True)
            icon = QLabel()
            icon.setAlignment(Qt.AlignmentFlag.AlignTop)
            layout.addWidget(label, 1)
            layout.insertWidget(0, icon)  # shown first, but the message stays the first QLabel
            close = QToolButton()
            close.setText("\u2715")
            close.setStyleSheet(_NOTIFICATION_CLOSE_STYLE)
            layout.addWidget(close, alignment=Qt.AlignmentFlag.AlignTop)
            self._label, self._icon, self._close = label, icon, close
            self._rendered_object = frame
            self._connect(close.clicked, self._dismiss)
            self._view.permission = (
                NotificationPermission.GRANTED
                if QSystemTrayIcon.isSystemTrayAvailable()
                else NotificationPermission.UNAVAILABLE
            )
            self.refresh()

    def _dismiss(self) -> None:
        self._view.dismiss(self._view.number)

    def _refresh_system_number(self, view: NotificationBar, frame: QFrame, value: int) -> None:
        if value <= self._sent_number:
            return
        self._sent_number = value
        if QApplication.applicationState() == Qt.ApplicationState.ApplicationActive:
            return  # the bar shows it
        window = frame.window()
        QApplication.alert(window)
        if view.permission == NotificationPermission.GRANTED:
            tray = self._tray_icon(window)
            tray.show()
            tray.showMessage(view.title, view.system_message, _TRAY_ICONS[view.kind])

    def _tray_icon(self, window: QWidget) -> QSystemTrayIcon:
        """Get the icon of the notification area, made at the first message."""
        if self._tray is None:
            icon = window.windowIcon()  # the app's (`MainView.app_icon`)
            if icon.isNull():  # none: a tray icon needs one to show
                icon = window.style().standardIcon(QStyle.StandardPixmap.SP_ComputerIcon)
            tray = QSystemTrayIcon(icon, self._rendered_object)
            tray.setToolTip(window.windowTitle())
            self._connect(tray.messageClicked, self._show_window)
            self._connect(tray.activated, self._show_window)
            application = QApplication.instance()
            assert isinstance(application, QApplication)  # a widget is shown
            self._connect(application.applicationStateChanged, self._hide_tray)
            self._tray = tray
        return self._tray

    def _show_window(self) -> None:
        assert self._rendered_object is not None  # it holds the tray icon
        window = self._rendered_object.window()
        window.setWindowState(window.windowState() & ~Qt.WindowState.WindowMinimized)
        window.raise_()
        window.activateWindow()

    def _hide_tray(self, state: Qt.ApplicationState) -> None:
        if state == Qt.ApplicationState.ApplicationActive:
            assert self._tray is not None  # connected as it's made
            self._tray.hide()

    @staticmethod
    def _refresh_shown(view: NotificationBar, rendered_object: QFrame, _value: bool) -> None:
        # an empty bar takes no room
        rendered_object.setVisible(view.is_visible and view.message != "")

    def _refresh_message(self, view: NotificationBar, rendered_object: QFrame, value: str) -> None:
        assert self._label is not None  # made with the frame
        self._label.setText(value)
        rendered_object.setVisible(view.is_visible and value != "")

    def _refresh_kind(
        self, _view: NotificationBar, rendered_object: QFrame, value: LogType
    ) -> None:
        assert self._icon is not None  # made with the frame
        red, green, blue = _NOTIFICATION_ACCENTS[value]
        rendered_object.setStyleSheet(
            "QFrame#notification {{ background: rgba({0}, 0.12);"
            " border: 1px solid rgba({0}, 0.45); border-radius: 6px; }}".format(
                f"{red}, {green}, {blue}"
            )
        )
        size = rendered_object.style().pixelMetric(QStyle.PixelMetric.PM_SmallIconSize) + 2
        icon = rendered_object.style().standardIcon(_NOTIFICATION_ICONS[value])
        self._icon.setPixmap(icon.pixmap(size, size))

    def _refresh_close_text(self, _view: NotificationBar, _frame: QFrame, value: str) -> None:
        assert self._close is not None  # made with the frame
        self._close.setToolTip(value)
        self._close.setAccessibleName(value)

    @staticmethod
    def _noop(_view: NotificationBar, _frame: QFrame, _value: Any) -> None:
        pass


class QtStatusBarRenderer(QtWidgetRenderer[StatusBar, QStatusBar]):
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
            self._rendered_object = QStatusBar()
            self._relay(self._view.message_changed, self._rendered_object.messageChanged)
            self.refresh()

    @staticmethod
    def _refresh_message(_view: StatusBar, rendered_object: QStatusBar, message: str) -> None:
        rendered_object.showMessage(message)

    @staticmethod
    def _noop(_view: StatusBar, _bar: QStatusBar, _value: Any) -> None:
        pass


#: the width of a status bar's progress bar, in pixels: it leaves the message its room
_ZONE_PROGRESS_WIDTH = 160


class QtStatusZonesRenderer(QtWidgetRenderer[StatusZones, QWidget]):
    """The zones side by side, which the main window makes a permanent widget of its status bar."""

    @override
    def render(self) -> None:
        if self._rendered_object is None:
            self._rendered_object = QWidget()
            # at the bar's right: else Qt gives them half the bar, and spreads them
            self._rendered_object.setSizePolicy(
                QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Preferred
            )
            layout = QHBoxLayout(self._rendered_object)
            layout.setContentsMargins(0, 0, 0, 0)
            zones = [
                widget
                for zone in self._view.children_views
                if (widget := _widget_of(zone)) is not None
            ]
            for widget in zones:
                layout.addWidget(widget)
            for label in self._rendered_object.findChildren(QLabel):
                label.setWordWrap(False)  # the bar is a line
            for progress in self._rendered_object.findChildren(QProgressBar):
                progress.setFixedWidth(_ZONE_PROGRESS_WIDTH)
            self.refresh()
