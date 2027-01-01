"""Textual actions, menu buttons, toolbars, ribbons and the app that dispatches their events."""

from __future__ import annotations

import dataclasses
import functools
import threading
from collections import Counter, deque
from typing import TYPE_CHECKING, Any, TypeVar

from textual.content import Content
from textual.worker import WorkerFailed
from typing_extensions import assert_never, override

from composeui.core._views.actions import OpenFileAction, SaveAction, SaveAsAction
from composeui.core.backend import FOLLOW_SECONDS, GivenBackError, take_fields
from composeui.core.renderer import Renderer, ViewLike
from composeui.core.theme import Theme
from composeui.core.view import (
    ActionView,
    ButtonVariant,
    ColorScheme,
    MainView,
    Menu,
    MenuButtonView,
    PageAction,
    PickFileAction,
    Ribbon,
    RibbonGroup,
    RibbonTab,
    SeparatorAction,
    ThemeMenu,
    ToolBar,
    View,
)
from composeui.textualcore._renderers.controls import _BUTTON_VARIANTS
from composeui.textualcore.keyorder import OrderedKeysApp
from composeui.textualcore.textualrenderer import (
    SharedKeysApp,
    TextualWidgetRenderer,
    _app_of,
    _call_on_app_thread,
    _refresh_tree,
)
from composeui.textualcore.theme import DARK_THEME, LIGHT_THEME, apply_theme
from composeui.textualcore.widgets.composebutton import ComposeButton
from composeui.textualcore.widgets.composeenlarge import takes_escape
from composeui.textualcore.widgets.composefooter import ComposeFooter
from composeui.textualcore.widgets.composemenubutton import (
    ComposeMenuPopup,
    ComposeRibbonPopup,
    Neighbour,
    RibbonPopupResult,
)
from composeui.textualcore.widgets.composetoolbar import (
    ComposeToolbar,
    ComposeToolbarButton,
    ComposeToolbarSeparator,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping, Sequence

    from textual.actions import ActionParseResult
    from textual.app import App, ComposeResult
    from textual.dom import DOMNode
    from textual.widget import Widget

    from composeui.core._views.navigation import NavigationHistory


TNoopView = TypeVar("TNoopView", bound=ViewLike)


class _TextualNoopRenderer(Renderer[TNoopView, TNoopView]):
    """A renderer with no widget of its own - just a placeholder in the view tree.

    Used for `Menu`/`ActionView`/`SeparatorAction`, which don't render as widgets under
    Textual (see `_ComposeUIApp`/`TextualMainRenderer.open_file`). Still needs
    `is_visible`/`is_enabled` dispatch entries (even as no-ops) because `Menu.
    __attrs_post_init__` sets `is_visible = False` and `notify_renderer` would otherwise
    raise `MissingRefreshAttributeFunctionError` the first time either is set again.
    """

    def __init__(self, view: TNoopView) -> None:
        super().__init__(view)
        self._refresh_dispatcher.update(
            {
                "is_visible": self._noop,
                "is_enabled": self._noop,
                "tooltip": self._noop,
            }
        )

    @override
    def render(self) -> None:
        if self._rendered_object is None:
            self._rendered_object = self._view

    @staticmethod
    def _noop(_view: TNoopView, _rendered_object: TNoopView, _value: Any) -> None:
        pass


class TextualActionRenderer(_TextualNoopRenderer[ActionView]):
    """No widget of its own: key bindings + `Footer` entries, or toolbar buttons.

    `_ComposeUIApp` turns actions with a shortcut into key bindings, and a toolbar, or a
    router's for its pages' actions, shows them as buttons.
    """

    def __init__(self, view: ActionView) -> None:
        super().__init__(view)
        #: set once `_register_actions` has bound the action to a key
        self.app: _ComposeUIApp | None = None
        #: set by the toolbar showing the action (`TextualToolBarRenderer`, or
        #: `TextualRouterRenderer` for a page's action): its button
        self.button: ComposeToolbarButton | None = None
        #: set by the widget listing the action, such as a toolbar, a menu button or a table with
        #: a row menu: the action's key and entry work only while it shows them, as on Qt and the
        #: web
        self.shown_by: Widget | None = None
        #: set by the table whose row menu lists the action: no key binding, as on Qt and
        #: the web, else its key would act on the row of the menu opened last
        self.is_row_entry = False
        #: set by its menu, toolbar or ribbon: the menu, the toolbar or the ribbon's group,
        #: whose state stops the action, its key too. A menu and a group have no widget, and a
        #: toolbar's doesn't follow it in a closed dialog (a ribbon's tab is its `shown_by`)
        self.holders: tuple[View, ...] = ()
        self._refresh_dispatcher.update(
            {
                name: functools.partial(self._refresh_label, name)
                for name in ("text", "is_checkable", "is_checked")
            }
        )
        self._refresh_dispatcher.update(
            {
                "is_visible": self._refresh_button_visible,
                "is_enabled": self._refresh_button_enabled,
                "tooltip": self._refresh_button_tooltip,
                "shortcut": self._refresh_shortcut,
                # nothing shows them: a toolbar button shows its text, the app reads data
                "icon": self._noop,
                "data": self._noop,
            }
        )
        if isinstance(view, PickFileAction):
            # read by the picker each time it opens
            self._refresh_dispatcher["extensions"] = self._noop
        #: set by its router's side list, for a page's action: called with the name and the
        #: new value of its `section` or `is_visible`, which group the list's buttons
        self.entry_changed: Callable[[str, Any], None] | None = None
        #: set by the breadcrumb showing a page's title: called with the new text
        self.title_changed: Callable[[str], None] | None = None
        if isinstance(view, PageAction):
            self._refresh_dispatcher.update(
                {
                    "badge": functools.partial(self._refresh_label, "badge"),
                    "section": self._refresh_section,
                }
            )

    @property
    def takes_input(self) -> bool:
        """Whether the user may trigger the action: shown and enabled.

        As its menu, its toolbar or its ribbon group, if any, and the widget listing it, if any,
        with the containers around that widget. A list opened earlier can still offer an entry
        hidden since, as its key can.
        """
        if not all(
            # a menu's `is_visible` tells that it is popped up, which Textual never does
            view.is_enabled and (view.is_visible or isinstance(view, Menu))
            for view in (self._view, *self.holders)
        ):
            return False
        widget = self.shown_by
        return widget is None or (
            not widget.is_disabled and all(node.display for node in widget.ancestors_with_self)
        )

    def _refresh_label(
        self, name: str, view: ActionView, _rendered_object: ActionView, value: Any
    ) -> None:
        # called before the view stores `value`: the other fields come from the view
        state: dict[str, Any] = {
            "text": view.text,
            "is_checkable": view.is_checkable,
            "is_checked": view.is_checked,
        }
        badge = view.badge if isinstance(view, PageAction) else ""
        if name == "badge":
            badge = value
        else:
            state[name] = value
        if name == "text" and self.title_changed is not None:
            self.title_changed(value)
        if self.button is not None:
            button = self.button
            _call_on_app_thread(
                _app_of(button), functools.partial(_show_on_button, button, **state, badge=badge)
            )
        if self.app is None:
            return
        label = _action_label(**state)
        _call_on_app_thread(self.app, functools.partial(self.app.refresh_action, view, label))

    def _refresh_shortcut(
        self, view: ActionView, _rendered_object: ActionView, value: str | None
    ) -> None:
        if self.app is None or self.is_row_entry:
            return  # not running yet: `_register_actions` binds the shortcut set by then
        app, previous = self.app, view.shortcut  # called before the view stores `value`
        _call_on_app_thread(app, functools.partial(app.rebind_action, view, previous, value))

    def _refresh_button_visible(
        self, _view: ActionView, _rendered_object: ActionView, value: bool
    ) -> None:
        if self.button is not None:
            button = self.button
            _call_on_app_thread(_app_of(button), lambda: setattr(button, "display", value))
        if self.entry_changed is not None:
            self.entry_changed("is_visible", value)

    def _refresh_section(self, _view: ActionView, _rendered_object: ActionView, value: str) -> None:
        # the toolbar shows no section
        if self.entry_changed is not None:
            self.entry_changed("section", value)

    def _refresh_button_enabled(
        self, _view: ActionView, _rendered_object: ActionView, value: bool
    ) -> None:
        if self.button is not None:
            button = self.button
            _call_on_app_thread(_app_of(button), lambda: setattr(button, "disabled", not value))

    @override
    def follow_use(self) -> None:
        self.refresh_key()

    def refresh_key(self) -> None:
        """Show in the footer the action that has its key now, if several share it."""
        if self.app is not None:
            _call_on_app_thread(self.app, self.app.refresh_shared_keys)

    def _refresh_button_tooltip(
        self, _view: ActionView, _rendered_object: ActionView, value: str
    ) -> None:
        if self.button is not None:
            button = self.button
            tooltip = Content(value) if value else None
            _call_on_app_thread(_app_of(button), lambda: setattr(button, "tooltip", tooltip))


def _show_on_button(
    button: ComposeToolbarButton,
    *,
    text: str,
    is_checkable: bool,
    is_checked: bool,
    badge: str = "",
) -> None:
    """Show an action on its toolbar button: its text and badge, highlighted while checked."""
    # the badge in reverse colors, which read in any theme, as a tab's
    button.label = (
        Content.assemble(text, " ", (f" {badge} ", "reverse")) if badge else Content(text)
    )
    button.variant = "primary" if is_checkable and is_checked else "default"


def _action_label(*, text: str, is_checkable: bool, is_checked: bool) -> str:
    """Describe an action in the footer, with a check mark like the Qt and web menus."""
    return f"✓ {text}" if is_checkable and is_checked else text


class TextualSeparatorRenderer(_TextualNoopRenderer[SeparatorAction]):
    pass


class TextualMenuRenderer(_TextualNoopRenderer[Menu]):
    """No visual widget: a `Menu`'s children register themselves directly with the app."""

    def __init__(self, view: Menu) -> None:
        super().__init__(view)
        # nowhere to show it: its actions are key bindings
        self._refresh_dispatcher.update({"title": self._noop})

    @override
    def render(self) -> None:
        super().render()
        for action in _actions_of(self._view):
            action.holders = (self._view,)

    @override
    def follow_use(self) -> None:
        _refresh_keys_of(self._view)


class TextualThemeMenuRenderer(TextualMenuRenderer):
    """No widget: the app's theme follows `scheme`, and `scheme` the theme the user picks.

    The user picks a theme in the command palette (Ctrl+P). A terminal tells no scheme of its
    own: System shows the dark theme, which the app starts in.
    """

    def __init__(self, view: ThemeMenu) -> None:
        super().__init__(view)
        self._menu = view
        #: set once the app runs (`_register_actions`)
        self.app: App[None] | None = None
        self._refresh_dispatcher.update({"scheme": self._refresh_scheme})

    def attach(self, app: App[None]) -> None:
        """Show `app` in the menu's scheme, and follow the theme that the user picks."""
        self.app = app
        app.theme = self._theme_of(self._menu.scheme)
        app.theme_changed_signal.subscribe(app, self._follow_theme)

    def _refresh_scheme(self, _view: Menu, _rendered_object: Menu, scheme: ColorScheme) -> None:
        app = self.app
        if app is not None:  # else `attach` shows it
            _call_on_app_thread(
                app, functools.partial(setattr, app, "theme", self._theme_of(scheme))
            )

    def _follow_theme(self, _theme: object) -> None:
        # the theme now, not the one published: the code may have set another since
        app = self.app
        assert app is not None
        if app.theme == self._theme_of(self._menu.scheme):
            return  # the code's own, e.g. System's dark theme
        scheme = ColorScheme.DARK if app.current_theme.dark else ColorScheme.LIGHT
        take_fields(self, self._menu, scheme=scheme)

    @staticmethod
    def _theme_of(scheme: ColorScheme) -> str:
        """Get the name of the theme of `scheme`."""
        if scheme is ColorScheme.LIGHT:
            return LIGHT_THEME
        if scheme is ColorScheme.DARK or scheme is ColorScheme.SYSTEM:
            return DARK_THEME
        assert_never(scheme)


class TextualMenuButtonRenderer(TextualWidgetRenderer[MenuButtonView, ComposeButton]):
    """A button opening a popup list of its actions under it."""

    def __init__(self, view: MenuButtonView) -> None:
        super().__init__(view)
        self._refresh_dispatcher.update(
            {"text": self._refresh_text, "variant": self._refresh_variant}
        )

    @override
    def render(self) -> None:
        if self._rendered_object is None:
            self._rendered_object = button = ComposeButton()
            button.clicked.connect(self._open)
            for child_view in self._view.children_views:
                if isinstance(child_view.renderer, TextualActionRenderer):
                    child_view.renderer.shown_by = button

    def _open(self) -> None:
        """List the shown entries under the button, as they are now."""
        button = self._rendered_object
        assert button is not None
        shown = [
            child
            for child in self._view.children_views
            if isinstance(child, (ActionView, SeparatorAction)) and child.is_visible
        ]
        entries = [
            None
            if isinstance(child, SeparatorAction)
            else (
                _action_label(
                    text=child.text, is_checkable=child.is_checkable, is_checked=child.is_checked
                ),
                child.is_enabled,
            )
            for child in shown
        ]
        button.app.push_screen(
            ComposeMenuPopup(entries, button.region),
            functools.partial(self._pick, shown),
        )

    def _pick(self, shown: Sequence[View], index: int | None) -> None:
        if index is None:
            return
        action = shown[index]
        assert isinstance(action, ActionView)
        app = self._get_app()
        assert isinstance(app, _ComposeUIApp)
        app.trigger(action)

    @staticmethod
    def _refresh_text(_view: MenuButtonView, rendered_object: ComposeButton, value: str) -> None:
        # the triangle tells it from a plain button, as Qt's arrow and the web's chevron
        rendered_object.label = Content(f"{value} ▾")

    @staticmethod
    def _refresh_variant(
        _view: MenuButtonView, rendered_object: ComposeButton, value: ButtonVariant
    ) -> None:
        rendered_object.variant = _BUTTON_VARIANTS[value]


class TextualToolBarRenderer(TextualWidgetRenderer[ToolBar, ComposeToolbar]):
    """A row of buttons, one per action, docked at the top by the main renderer."""

    def __init__(self, view: ToolBar) -> None:
        super().__init__(view)
        self._refresh_dispatcher.update({"title": self._noop})

    @override
    def follow_use(self) -> None:
        _refresh_keys_of(self._view)

    @override
    def render(self) -> None:
        if self._rendered_object is None:
            for action in _actions_of(self._view):
                action.holders = (self._view,)
            widgets: list[Widget] = []
            for child_view in self._view.children_views:
                if isinstance(child_view, SeparatorAction):
                    widgets.append(ComposeToolbarSeparator())
                elif isinstance(child_view, ActionView) and isinstance(
                    child_view.renderer, TextualActionRenderer
                ):
                    button = ComposeToolbarButton()
                    button.triggered.connect(functools.partial(self._trigger, child_view))
                    child_view.renderer.button = button
                    widgets.append(button)
            self._rendered_object = bar = ComposeToolbar(*widgets)
            for action in _actions_of(self._view):
                action.shown_by = bar

    def _trigger(self, action_view: ActionView) -> None:
        app = self._get_app()
        assert isinstance(app, _ComposeUIApp)
        app.trigger(action_view)

    @staticmethod
    def _noop(_view: ToolBar, _rendered_object: ComposeToolbar, _value: Any) -> None:
        pass  # a row of buttons has no title to show


def _to_textual_key(shortcut: str) -> str:
    """Convert a Qt-style shortcut (`"Ctrl+Shift+s"`) to Textual's key format (`"ctrl+shift+s"`)."""
    return "+".join(part.lower() for part in shortcut.split("+"))


# Actions that can show a blocking file-picker modal - see `_ComposeUIApp.action_trigger`.
_FILE_DIALOG_ACTIONS = (OpenFileAction, PickFileAction, SaveAction, SaveAsAction)


def _takes_input(action_view: ActionView) -> bool:
    renderer = action_view.renderer
    assert isinstance(renderer, TextualActionRenderer)
    return renderer.takes_input


def _key_of(action_view: ActionView) -> str | None:
    return None if action_view.shortcut is None else _to_textual_key(action_view.shortcut)


def _register_actions(app: _ComposeUIApp, root: View) -> None:
    """Turn every `ActionView` with a shortcut into a key binding, discoverable via `Footer`.

    Menus aren't rendered as widgets under Textual (see `TextualMenuRenderer`). Their
    actions are exposed as app-wide key bindings instead, mirroring the "Menu/Action
    style: key bindings + Footer" scope chosen for this backend.
    """
    views: deque[View] = deque([root])
    while views:
        current = views.popleft()
        if isinstance(current, ActionView):
            assert isinstance(current.renderer, TextualActionRenderer)
            if current.shortcut is not None and not current.renderer.is_row_entry:
                app.bind_action(current, current.shortcut)
            # every action, a shortcut set later binding it then
            current.renderer.app = app
        elif isinstance(current.renderer, TextualThemeMenuRenderer):
            current.renderer.attach(app)
        views.extend(current.children_views)


class _ComposeUIApp(OrderedKeysApp, SharedKeysApp):
    # A frame of a tone takes its class (see `_TextualLayoutRenderer`): rules of the app, not
    # of a widget, as a row, a column and a grid are other widgets.
    CSS = """
    .-tone-neutral { border: round $foreground 40%; background: $panel; }
    .-tone-info { border: round $info; background: $info-muted; }
    .-tone-success { border: round $success; background: $success-muted; }
    .-tone-warning { border: round $warning; background: $warning-muted; }
    .-tone-error { border: round $error; background: $error-muted; }
    /* the file pickers, as the other dialogs: here, to win over textual-fspicker's rules */
    FileSystemPickerScreen Dialog {
        background: $surface;
        border: round $frame;
        border-title-background: $surface;
        border-subtitle-color: $text-error;
        border-subtitle-background: $surface;
        & CurrentDirectory { border: round $frame; }
        & OptionList, & OptionList:focus {
            background: transparent;
            background-tint: transparent;
            border: round $frame;
        }
        & OptionList:focus { border: round $foreground; }
        & Input, & SelectCurrent, & SelectOverlay { background: $surface; border: round $frame; }
        & Input { padding: 0 1; }
        & Input:focus, & Select:focus > SelectCurrent {
            background-tint: transparent;
            border: round $foreground;
        }
    }
    """
    # The buttons, Textual's own inside a widget included, as frames. Default rules, so that the
    # rules of a widget still win; under `Screen`, to win over Textual's. Textual draws the label of
    # the focused one in reverse: its frame would look as a main button's. The scroll bars are as
    # thin as the frames let them be.
    DEFAULT_CSS = """
    Screen, Screen ScrollableContainer, Screen ScrollView, Screen ComposeHeatmapCells,
    Screen ComposeFlow { scrollbar-size-vertical: 1; }
    /* without a frame, in a bar of one line */
    Screen Input.-textual-compact, Screen Select.-textual-compact > SelectCurrent {
        background: $foreground 10%;
    }
    Screen Button {
        min-width: 5;
        &.-style-default {
            &, &:hover, &.-active {
                background: transparent;
                border: round $frame;
                color: $foreground;
                text-style: none;
            }
            &:hover { border: round $foreground 60%; }
            &.-primary, &.-primary:hover, &.-primary.-active {
                background: transparent;
                border: round $primary;
                color: $foreground;
                text-style: bold;
            }
            &.-success, &.-success:hover, &.-success.-active {
                background: transparent;
                border: round $success;
                color: $text-success;
            }
            &.-warning, &.-warning:hover, &.-warning.-active {
                background: transparent;
                border: round $warning;
                color: $text-warning;
            }
            &.-error, &.-error:hover, &.-error.-active {
                background: transparent;
                border: round $error;
                color: $text-error;
            }
            &:focus, &.-primary:focus {
                background-tint: transparent;
                text-style: $button-focus-text-style;
            }
            &:disabled {
                /* Textual fades the whole button, and its label once more */
                border: round $foreground 40%;
            }
            /* without a frame, in a bar or a list: the current page, or an action turned on */
            &.-textual-compact.-primary { background: $foreground 15%; }
            &.-textual-compact:hover { background: $foreground 10%; }
        }
    }
    """

    def __init__(self, view: MainView, root: Widget) -> None:
        self._view = view
        self._root = root
        self.registered_actions: dict[str, ActionView] = {}
        #: called once the app is mounted, e.g. to start a timer, which needs it running
        self.mounted_callbacks: list[Callable[[], None]] = []
        #: the file actions running on worker threads, which may be replacing the study
        self._file_workers = 0
        self._file_workers_lock = threading.Lock()
        self._history: NavigationHistory | None = None
        self._ribbon: TextualRibbonRenderer | None = None
        #: the actions that have a shared key, as the footer shows them
        self._shared_keys_holders: frozenset[str] = frozenset()
        super().__init__()
        apply_theme(self, Theme())  # ComposeUI's colors, until the app gives its own
        # Textual shares the lists of its own keys, such as Ctrl+Q, between a process's apps:
        # an action bound to one would stay bound in the next app, which doesn't know it
        self._bindings.key_to_bindings = {
            key: list(bindings) for key, bindings in self._bindings.key_to_bindings.items()
        }

    @override
    def get_css_variables(self) -> dict[str, str]:
        """Get the theme's colors, with the frames' and those that Textual's own themes lack."""
        variables = super().get_css_variables()
        # let through: it shows on the background of a tone or of a dialog too. Textual's ANSI
        # themes have no such colors: a frame there is as bright as a focused one
        variables["frame"] = f"{variables['foreground']} 25%"
        variables.setdefault("info", variables["primary"])
        variables.setdefault("info-muted", variables["primary-muted"])
        return variables

    @override
    async def run_action(
        self,
        action: str | ActionParseResult,
        default_namespace: DOMNode | None = None,
        namespaces: Mapping[str, DOMNode] | None = None,
    ) -> bool:
        """Run a key's action, and go on after a change that the view refused.

        `_invoke_given_back` doesn't see a `priority` key's, which runs before any handler.
        """
        try:
            return await super().run_action(action, default_namespace, namespaces)
        except GivenBackError:
            return True

    @override
    def _handle_exception(self, error: Exception) -> None:
        """Go on after a change that the view refused, reported from a timer or a worker.

        As `_invoke_given_back` does for a message: these errors don't go through it.
        """
        cause = error.error if isinstance(error, WorkerFailed) else error
        if not isinstance(cause, GivenBackError):
            super()._handle_exception(error)

    @property
    @override
    def escape_to_minimize(self) -> bool:
        # else Textual puts the enlarged widget back before any binding, e.g. its search's
        return super().escape_to_minimize and not takes_escape(self.screen)

    def tick_autosave(self) -> None:
        """Tick the main view's autosave, unless a file action's worker runs.

        The worker may be replacing the study, e.g. Open loading one: the views would be read
        half replaced.
        """
        autosave = self._view._autosave  # noqa: SLF001 (the app's start took it)
        with self._file_workers_lock:
            runs_file_action = self._file_workers > 0
        if autosave is not None and not runs_file_action:
            autosave.tick()

    def follow_others(self) -> None:
        """Emit what other sessions changed, unless a file action runs (`tick_autosave`)."""
        with self._file_workers_lock:
            runs_file_action = self._file_workers > 0
        if not runs_file_action:
            self._view.jobs._catch_up()  # noqa: SLF001 (the backends take them for the session)

    def _run_file_action(self, action_view: ActionView) -> None:
        try:
            action_view.triggered.emit()
        finally:
            with self._file_workers_lock:
                self._file_workers -= 1

    @override
    def compose(self) -> ComposeResult:
        yield self._root
        yield ComposeFooter()

    def on_mount(self) -> None:
        self.title = self._view.title
        _refresh_tree(self._view)
        _register_actions(self, self._view)
        # whatever shows or hides an action's button: its container, its page, its tab
        self.screen.screen_layout_refresh_signal.subscribe(
            self._root, lambda _screen: self._show_shared_keys()
        )
        autosave = self._view._autosave  # noqa: SLF001 (the app's start took it)
        if autosave is not None:
            self.set_interval(type(self._view).autosave_interval, self.tick_autosave)
            autosave.ask_restore()  # once mounted: its question is a screen
        if self._view.jobs.follows_others:
            self.set_interval(FOLLOW_SECONDS, self.follow_others)
        for callback in self.mounted_callbacks:
            callback()

    @override
    async def action_quit(self) -> None:
        """Quit as the Exit action does, as Textual's Ctrl+Q has priority over its key."""
        if self._view.has_file_menu:
            exit_app = self._view.file_menu.exit_app
            # a terminal has no other way to quit: a disabled File menu doesn't stop it
            if exit_app.is_enabled and exit_app.is_visible:
                exit_app.triggered.emit()  # what the app connected to it too
        else:
            self._view.ask_discard_changes(self._view.close)  # its jobs canceled, as by Exit

    def bind_history(self, history: NavigationHistory) -> None:
        """Bind Back and Forward to the router's `history`, unlisted, as a browser's.

        Not behind a dialog: the app's keys don't reach past a modal screen.
        """
        self._history = history
        self.bind("alt+left", "navigate_back", show=False)
        self.bind("alt+right", "navigate_forward", show=False)

    def action_navigate_back(self) -> None:
        assert self._history is not None  # bound with it
        self._history.back()

    def action_navigate_forward(self) -> None:
        assert self._history is not None  # bound with it
        self._history.forward()

    def bind_ribbon(self, ribbon: TextualRibbonRenderer) -> None:
        """Bind F10 to the list of the ribbon's first tab, unlisted, as a desktop's menu bar.

        Not behind a dialog: the app's keys don't reach past a modal screen.
        """
        self._ribbon = ribbon
        self.bind("f10", "open_ribbon", show=False)

    def action_open_ribbon(self) -> None:
        assert self._ribbon is not None  # bound with it
        self._ribbon.open_first()

    @override
    def check_action(self, action: str, parameters: tuple[object, ...]) -> bool | None:
        """Leave the key of an action hidden or disabled to one that shares it, as Qt does.

        Without one, the key stays the action's, in the footer too, and does nothing.
        """
        if action == "trigger":
            action_view = self.registered_actions[str(parameters[0])]
            return _takes_input(action_view) or not any(
                _key_of(other) == _key_of(action_view) and _takes_input(other)
                for other in self.registered_actions.values()
            )
        return super().check_action(action, parameters)

    @override
    def refresh_shared_keys(self) -> None:
        # later: the footer is made again once for the changes that the same code makes
        self.call_later(self._show_shared_keys)

    def _show_shared_keys(self) -> None:
        """Show in the footer the action that each shared key runs, if one changed.

        Only then: the footer makes all its widgets again.
        """
        counts = Counter(_key_of(view) for view in self.registered_actions.values())
        holders = frozenset(
            action_id
            for action_id, view in self.registered_actions.items()
            if counts[_key_of(view)] > 1 and _takes_input(view)
        )
        if holders != self._shared_keys_holders:
            self._shared_keys_holders = holders
            # the footer's screen, even under a dialog
            self._root.screen.refresh_bindings()

    def action_trigger(self, action_id: str) -> None:
        self.trigger(self.registered_actions[action_id])

    def trigger(self, action_view: ActionView) -> None:
        """Trigger an action from its key binding or its toolbar button."""
        # its key stays bound while its button is disabled or its page hidden
        if not _takes_input(action_view):
            return
        if isinstance(action_view, _FILE_DIALOG_ACTIONS):
            # `ask_open_filepath`/`ask_save_filepath` block waiting for a modal file
            # picker; blocking the app's own thread that way would freeze the very
            # loop that has to render and drive that modal, so this specific trigger
            # runs on a worker thread instead (`TextualMainRenderer.open_file`/
            # `save_file` bridge back via `call_from_thread`). Everything else
            # dispatches directly, matching Qt's immediate, synchronous `emit()`.
            with self._file_workers_lock:
                self._file_workers += 1
            self.run_worker(functools.partial(self._run_file_action, action_view), thread=True)
        else:
            action_view.triggered.emit()

    def bind_action(self, action_view: ActionView, shortcut: str) -> None:
        """Bind `shortcut` to an action, its text shown in the footer."""
        action_id = str(id(action_view))
        self.registered_actions[action_id] = action_view
        self.bind(
            _to_textual_key(shortcut),
            f"trigger({action_id!r})",
            description=_action_label(
                text=action_view.text,
                is_checkable=action_view.is_checkable,
                is_checked=action_view.is_checked,
            ),
        )

    def rebind_action(
        self, action_view: ActionView, previous: str | None, shortcut: str | None
    ) -> None:
        """Bind an action to `shortcut` instead of `previous`; `None` for no key."""
        if previous is not None:
            key = _to_textual_key(previous)
            action = f"trigger({str(id(action_view))!r})"
            bindings = self._bindings.key_to_bindings.get(key, [])
            bindings[:] = [binding for binding in bindings if binding.action != action]
            if not bindings:
                self._bindings.key_to_bindings.pop(key, None)
        if shortcut is not None:
            self.bind_action(action_view, shortcut)
        self.refresh_bindings()

    def refresh_action(self, action_view: ActionView, label: str) -> None:
        """Show `label` as an action's description in the footer."""
        if action_view.shortcut is None:
            return
        action = f"trigger({str(id(action_view))!r})"
        # `bind` would add a second binding: replace the existing one in place instead
        bindings = self._bindings.get_bindings_for_key(_to_textual_key(action_view.shortcut))
        for index, binding in enumerate(bindings):
            if binding.action == action:
                bindings[index] = dataclasses.replace(binding, description=label)
        self.refresh_bindings()


class TextualRibbonGroupRenderer(_TextualNoopRenderer[RibbonGroup]):
    """No widget: its tab's list shows its actions, a line between two groups.

    The list reads its shown and enabled state each time it opens, and shows no title.
    """

    def __init__(self, view: RibbonGroup) -> None:
        super().__init__(view)
        self._refresh_dispatcher.update({"title": self._noop})

    @override
    def follow_use(self) -> None:
        _refresh_keys_of(self._view)


class TextualRibbonTabRenderer(TextualWidgetRenderer[RibbonTab, ComposeToolbarButton]):
    """A button of the ribbon's row, which lists the tab's actions under it.

    Left and Right in the list move to the list of the tab beside it.
    """

    def __init__(self, view: RibbonTab) -> None:
        super().__init__(view)
        #: set by the ribbon showing the tab: the tabs beside it
        self.ribbon: TextualRibbonRenderer | None = None
        self._refresh_dispatcher.update({"title": self._refresh_title})

    @override
    def render(self) -> None:
        if self._rendered_object is None:
            self._rendered_object = button = ComposeToolbarButton()
            button.triggered.connect(self._open_clicked)
            for group in self._view.children_views:
                for action in _actions_of(group):
                    action.shown_by = button
                    action.holders = (group,)

    def _open_clicked(self) -> None:
        self.open()

    def open(self) -> bool:
        """List the shown actions of the shown groups under the button, as they are now.

        Return whether the list opened: the tab and its ribbon shown and enabled, with an
        action to list.
        """
        assert self.ribbon is not None  # set as it rendered the tab
        if not (self._view.is_visible and self._view.is_enabled and self.ribbon.takes_input):
            return False
        button = self._rendered_object
        assert button is not None
        shown: list[tuple[View, ActionView | None]] = []
        for group in self._view.children_views:
            actions = [
                (group, action)
                for action in group.children_views
                if group.is_visible and isinstance(action, ActionView) and action.is_visible
            ]
            # a line between two groups: the list draws one for lines in a row, none last
            if len(shown) > 0:
                shown.append((group, None))
            shown.extend(actions)
        if len(shown) == 0:
            return False
        entries = [
            None
            if action is None
            else (
                _action_label(
                    text=action.text,
                    is_checkable=action.is_checkable,
                    is_checked=action.is_checked,
                ),
                action.is_enabled and group.is_enabled,
            )
            for group, action in shown
        ]
        button.app.push_screen(
            ComposeRibbonPopup(entries, button.region),
            functools.partial(self._pick, [action for _, action in shown]),
        )
        return True

    def _pick(self, shown: Sequence[ActionView | None], result: RibbonPopupResult) -> None:
        if result is None:
            return
        if isinstance(result, int):
            action = shown[result]
            assert action is not None  # a separator can't be picked
            app = self._get_app()
            assert isinstance(app, _ComposeUIApp)
            app.trigger(action)
            return
        assert self.ribbon is not None  # set as it rendered the tab
        if result is Neighbour.PREVIOUS:
            self.ribbon.open_beside(self._view, -1)
        elif result is Neighbour.NEXT:
            self.ribbon.open_beside(self._view, 1)
        else:
            assert_never(result)

    @staticmethod
    def _refresh_title(_view: RibbonTab, rendered_object: ComposeToolbarButton, value: str) -> None:
        # the triangle tells it from a toolbar's button, as a menu button's
        rendered_object.label = Content(f"{value} ▾")


def _actions_of(holder: View) -> list[TextualActionRenderer]:
    """Get the renderers of the actions of a menu, a toolbar or a ribbon's group."""
    return [
        action.renderer
        for action in holder.children_views
        if isinstance(action.renderer, TextualActionRenderer)
    ]


def _refresh_keys_of(holder: View) -> None:
    """Show in the footer the actions that have the keys of `holder`'s actions now."""
    for action in _actions_of(holder):
        action.refresh_key()


class TextualRibbonRenderer(TextualWidgetRenderer[Ribbon, ComposeToolbar]):
    """A row of buttons, one per tab, docked at the top by the main renderer.

    F10 opens the list of its first tab that is shown and enabled.
    """

    def __init__(self, view: Ribbon) -> None:
        super().__init__(view)
        self._tabs: list[TextualRibbonTabRenderer] = []

    @override
    def render(self) -> None:
        if self._rendered_object is None:
            self._tabs = [
                tab.renderer
                for tab in self._view.children_views
                if isinstance(tab.renderer, TextualRibbonTabRenderer)
            ]
            buttons: list[Widget] = []
            for renderer in self._tabs:
                renderer.ribbon = self
                assert renderer.widget is not None  # rendered before its ribbon
                buttons.append(renderer.widget)
            self._rendered_object = ComposeToolbar(*buttons)

    @property
    def takes_input(self) -> bool:
        """Whether its tabs' lists may open: the ribbon shown and enabled."""
        return self._view.is_visible and self._view.is_enabled

    def open_first(self) -> None:
        """Open the list of the first tab that can open, if any."""
        any(tab.open() for tab in self._tabs)

    def open_beside(self, tab: RibbonTab, step: int) -> None:
        """Open the list of the next tab that can open, `step` (1 or -1) after `tab`'s.

        Past the last tab, the first one; `tab`'s own again when no other can open.
        """
        index = next(i for i, renderer in enumerate(self._tabs) if renderer is tab.renderer)
        count = len(self._tabs)
        any(self._tabs[(index + step * offset) % count].open() for offset in range(1, count + 1))
