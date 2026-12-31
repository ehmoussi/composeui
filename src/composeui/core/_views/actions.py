"""The views of the menus and the toolbar: actions, menus, menu buttons and the file menu."""

from __future__ import annotations

import functools
import threading
from collections.abc import Mapping, Sequence
from enum import Enum
from pathlib import Path
from typing import (
    TYPE_CHECKING,
    Any,
    ClassVar,
    Optional,
    cast,
)

import attrs
from typing_extensions import assert_never, override

from composeui.core import study
from composeui.core._filework import FileWorkCanceledError
from composeui.core._json import UnsavableStateError
from composeui.core._views.base import (
    LOGGER,
    OMIT,
    UI_TEXT,
    LogType,
    View,
    define_view,
    emit_if_made,
    notify_renderer,
)
from composeui.core._views.controls import ButtonVariant
from composeui.core._views.dialogs import _CHANGED_ON_DISK_QUESTION, _LEFT_OUT_QUESTION
from composeui.core.model import InvalidStateError, Model
from composeui.core.renderer import MainRenderer
from composeui.core.signal import Signal, SignalNoArgs
from composeui.core.translation import (
    LANGUAGE_NAMES,
    T,
    TranslatedText,
    language_name,
)

if TYPE_CHECKING:
    from collections.abc import Callable

    from composeui.core._views.main import MainView


@define_view
class ActionView(View):
    """An entry of a menu or a toolbar that the user triggers, for example Save.

    `triggered` emits when the user triggers it. A checkable action (`is_checkable`) changes
    `is_checked` first, so the callbacks see the new state.
    """

    _renderer_key = "action"

    text: str = attrs.field(default="", metadata={UI_TEXT: True})
    #: an image file's path; set by the app, not study data: never saved, loaded or
    #: reset (the web backend serves the file, so a study must not name one)
    icon: Optional[str] = attrs.field(default=None, metadata={OMIT: True})
    #: what the app attaches to the action; set by the app, not study data
    data: Any = attrs.field(default=None, metadata={OMIT: True})
    #: the key that triggers it, e.g. "Ctrl+G"; the app's setup, not study data
    shortcut: Optional[str] = attrs.field(default=None, metadata={OMIT: True})
    #: whether it toggles `is_checked`; the app's setup, not study data
    is_checkable: bool = attrs.field(default=False, metadata={OMIT: True})
    is_checked: bool = attrs.field(default=False)

    triggered: SignalNoArgs = attrs.Factory(SignalNoArgs)

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        # first, so the callbacks connected after it see the new check state; on Qt,
        # `QAction` has already toggled itself, and this brings the view in line
        self.triggered.connect(self._toggle_checked)

    def _toggle_checked(self) -> None:
        if self.is_checkable:
            self.is_checked = not self.is_checked


@define_view
class SeparatorAction(View):
    """A line between two groups of entries in a menu or a toolbar."""

    _renderer_key = "separator"


@define_view
class Menu(View):
    """A menu of the window, with an entry for each of its action fields.

    Its `ActionView` and `SeparatorAction` fields are its entries, in order. `title` names it.
    """

    _renderer_key = "menu"

    title: str = attrs.field(default="", metadata={UI_TEXT: True})

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        # the menu should be visible only when triggered
        self.is_visible = False


@define_view
class ToolBar(View):
    """A row of actions at the top of the window, for the ones the user runs most.

    Its `ActionView` and `SeparatorAction` fields are its entries, in order; a field of
    the main view, docked by the window. `title` names it, e.g. for a screen reader.
    """

    _renderer_key = "toolbar"

    title: str = attrs.field(default="", metadata={UI_TEXT: True})


@define_view
class RibbonGroup(View):
    """A group of a ribbon's tab: its actions, as large buttons, under its title.

    Its `ActionView` fields are its buttons, in order. Hiding or disabling the group
    stops its actions, their shortcuts too.
    """

    _renderer_key = "ribbon_group"

    title: str = attrs.field(default="", metadata={UI_TEXT: True})


@define_view
class RibbonTab(View):
    """A tab of a ribbon: its groups, side by side, under its title.

    Its `RibbonGroup` fields are its groups, in order. Hiding or disabling the tab stops
    the actions of its groups, their shortcuts too.
    """

    _renderer_key = "ribbon_tab"

    title: str = attrs.field(default="", metadata={UI_TEXT: True})


@define_view
class Ribbon(View):
    """The commands of the window as tabs of groups of large buttons, at the top.

    Its `RibbonTab` fields are its tabs, in order; a field of the main view. Qt shows a
    ribbon: a tab of groups, each a row of buttons with the text under the icon and the
    group's title under them. The web shows each tab as a menu of the page header, and
    Textual as a button that lists the tab's actions.
    """

    _renderer_key = "ribbon"


@define_view
class MenuButtonView(View):
    """A button of a page that opens a list of actions, for example a More button.

    Its `ActionView` and `SeparatorAction` fields are its entries, in order, as in `Menu`.
    The user picks an entry, which emits its `triggered`.
    """

    _renderer_key = "menu_button"
    # as wide as its text in a row, as a `ButtonView`
    default_stretch = 0

    text: str = attrs.field(default="", metadata={UI_TEXT: True})
    #: how much the button stands out: the app's setup, not study data
    variant: ButtonVariant = attrs.field(default=ButtonVariant.SECONDARY, metadata={OMIT: True})


@define_view
class NewAction(ActionView):
    """The New action of the File menu, which starts a new study."""

    text: str = attrs.field(default=T("New"), metadata={UI_TEXT: True})

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.shortcut = "Ctrl+n"
        self.is_checkable = False
        self.icon = None
        self.data = None
        self.triggered.connect(self._new_study)

    def _new_study(self, *, main_view: MainView, model: Optional[Model] = None) -> None:
        main_view.ask_discard_changes(functools.partial(study.new_study, main_view, model))


@define_view
class OpenFileAction(ActionView):
    """The Open action of the File menu, which opens a study from a file."""

    text: str = attrs.field(default=T("Open"), metadata={UI_TEXT: True})

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.shortcut = "Ctrl+o"
        self.is_checkable = False
        self.icon = None
        self.data = None
        self.triggered.connect(self._open_study)

    def _open_study(self) -> None: ...


@define_view
class PickFileAction(ActionView):
    """An action picking a file to open; `file_picked` emits its path.

    On Qt and Textual, triggering it shows the file picker. On the web, the browser's
    picker uploads the file: the path is then a copy, gone once `file_picked`'s
    callbacks have run. Unlike `OpenFileAction`, the file is the app's to read, not a
    study.
    """

    _renderer_key = "action"

    #: the file types the picker offers, by name: ``{"Markdown": (".md", ".markdown")}``;
    #: on the web, a file of another type is refused
    extensions: dict[str, tuple[str, ...]] = attrs.field(
        factory=dict[str, tuple[str, ...]], metadata={OMIT: True}
    )
    file_picked: Signal[Path] = attrs.Factory(Signal[Path])

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.triggered.connect(self._pick_file)

    def _pick_file(self, *, main_view: MainView) -> None:
        path = main_view.ask_open_filepath(extensions=self.extensions)
        if path is not None:
            self.file_picked.emit(path)


@define_view
class SaveAction(ActionView):
    """The Save action of the File menu, which saves the study into its file.

    The file it was opened from or saved to; without one, it asks for it, as Save As does.
    On the web, Save downloads the study.
    """

    text: str = attrs.field(default=T("Save"), metadata={UI_TEXT: True})

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.shortcut = "Ctrl+s"
        self.is_checkable = False
        self.icon = None
        self.data = None
        self.triggered.connect(self._save_study)

    def _save_study(self) -> None: ...


@define_view
class SaveAsAction(ActionView):
    """The Save As action of the File menu, which saves the study to a file the user picks."""

    text: str = attrs.field(default=T("Save As"), metadata={UI_TEXT: True})

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.shortcut = "Ctrl+Shift+s"
        self.is_checkable = False
        self.icon = None
        self.data = None


@define_view
class ExitAppAction(ActionView):
    """The Exit action of the File menu, which closes the app."""

    text: str = attrs.field(default=T("Exit"), metadata={UI_TEXT: True})

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.shortcut = "Ctrl+q"
        self.is_checkable = False
        self.icon = None
        self.data = None
        self.triggered.connect(self._exit_app)

    def _exit_app(self, *, main_view: MainView) -> None:
        main_view.ask_discard_changes(main_view.close)


@define_view
class FileMenu(Menu):
    """The File menu of the main view, with New, Open, Save, Save As and Exit.

    An app without studies sets `MainView.has_file_menu` to False to leave it out.
    """

    _renderer_key = "menu"

    new: NewAction = attrs.Factory(NewAction)
    open_file: OpenFileAction = attrs.Factory(OpenFileAction)
    save: SaveAction = attrs.Factory(SaveAction)
    save_as: SaveAsAction = attrs.Factory(SaveAsAction)
    separator_exit: SeparatorAction = attrs.Factory(SeparatorAction)
    exit_app: ExitAppAction = attrs.Factory(ExitAppAction)

    title: str = attrs.field(default=T("File"), metadata={UI_TEXT: True})

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.save.triggered.connect(self._save)
        self.save_as.triggered.connect(self._save_state)
        self.open_file.triggered.connect(self._load_state)

    def _load_state(self, *, main_view: MainView, model: Optional[Model] = None) -> None:
        filepath = main_view.ask_open_filepath(
            extensions={main_view.extension: (f"{main_view.extension}",)}
        )
        if filepath is not None:
            # once the file is picked: on Textual, only a worker thread may show the picker,
            # and the answer comes on the app's
            main_view.ask_discard_changes(
                functools.partial(self._open_study, main_view, model, filepath)
            )

    def _open_study(self, main_view: MainView, model: Optional[Model], filepath: Path) -> None:
        """Open the study in `filepath`, read apart from the main thread; tell why it can't."""
        self._on_main_thread(
            main_view, functools.partial(self._start_opening, main_view, model, filepath)
        )

    @staticmethod
    def _on_main_thread(main_view: MainView, callback: Callable[[], None]) -> None:
        # Textual shows its file picker from a worker's thread, which then goes on
        renderer = main_view.renderer
        if renderer is None or threading.current_thread() is threading.main_thread():
            callback()
        else:
            renderer.call_on_main_thread(callback)

    @staticmethod
    def _start_opening(main_view: MainView, model: Optional[Model], filepath: Path) -> None:
        def finish(error: Optional[BaseException], close: Callable[[], None]) -> None:
            try:
                if error is not None:
                    raise error
                # the dialog stays while the study takes its place, which can take long too
                opening.finish(filepath.name, placed=close)
            except FileWorkCanceledError:
                pass  # the study shown stays
            except (InvalidStateError, OSError) as refused:
                message = main_view.tr("Can't open {name}: {error}.")
                main_view.notify(
                    message.format(name=repr(filepath.name), error=refused), LogType.ERROR
                )
            finally:
                close()
                opening.release()

        opening = study.StudyOpening(main_view, model, filepath)
        text = main_view.tr("Opening {name}…").format(name=filepath.name)
        main_view._file_work.run(main_view, text, opening.read, finish, ends_canceled=True)  # noqa: SLF001 (the main view's own)

    def _save(self, *, main_view: MainView, model: Optional[Model] = None) -> None:
        """Save the study into its file; without one, ask for it, as Save As does.

        A file changed on disk since it was opened or saved, e.g. by another app or after a
        restore, is replaced once the user agrees, and so is a file that Open left values out
        of, which the study would lose.
        """
        filepath = main_view.state_filepath
        renderer = main_view.renderer
        if filepath is None or (isinstance(renderer, MainRenderer) and not renderer.saves_in_place):
            self._save_state(main_view=main_view, model=model)
            return
        write = functools.partial(self._save_study, main_view, model)
        # changed on disk first: the file's values left out may be gone already
        if main_view._is_study_file_changed(filepath):  # noqa: SLF001 (the study's own)
            question = _CHANGED_ON_DISK_QUESTION
        elif main_view._is_left_out_file(filepath):  # noqa: SLF001 (the study's own)
            question = _LEFT_OUT_QUESTION
        else:
            write(filepath)
            return
        dialog = main_view.replace_file
        dialog.title, dialog.accept_text = "", main_view.tr("Replace")
        dialog.save(filepath, write, question=question)

    def _save_state(self, *, main_view: MainView, model: Optional[Model] = None) -> None:
        filepath = main_view.ask_save_filepath(
            extensions={main_view.extension: (f"{main_view.extension}",)}
        )
        if filepath is not None:
            self._save_study(main_view, model, filepath)

    def _save_study(self, main_view: MainView, model: Optional[Model], filepath: Path) -> None:
        """Save the study into `filepath`, written apart from the main thread."""
        self._on_main_thread(
            main_view, functools.partial(self._start_saving, main_view, model, filepath)
        )

    @staticmethod
    def _start_saving(main_view: MainView, model: Optional[Model], filepath: Path) -> None:
        def finish(error: Optional[BaseException], close: Callable[[], None]) -> None:
            close()
            is_saved = False
            try:
                if error is not None:
                    raise error
                is_saved = saving.finish()
            except FileWorkCanceledError:
                pass  # the file stays as it was
            except (UnsavableStateError, OSError) as refused:
                _tell_unsaved(main_view, filepath, refused)
            if is_saved:  # an error of a callback isn't one of the file
                emit_if_made(main_view, "saved")

        work = main_view._file_work  # noqa: SLF001 (the main view's own)
        if work.is_busy:
            return
        try:
            saving = study.StudySaving(main_view, model, filepath, pins=True)
        except (UnsavableStateError, OSError) as refused:
            _tell_unsaved(main_view, filepath, refused)
            return
        text = main_view.tr("Saving {name}…").format(name=filepath.name)
        try:
            work.run(main_view, text, saving.write, finish, ends_canceled=False)
        finally:
            if not work.is_busy:  # e.g. no thread left to write it
                saving.release()


def _tell_unsaved(main_view: MainView, filepath: Path, error: Exception) -> None:
    """Tell why the study can't be saved into `filepath`."""
    if isinstance(error, UnsavableStateError):
        LOGGER.error("The study can't be saved: %s", error)
        main_view.notify(main_view.tr(study.UNSAVABLE_MESSAGE), LogType.ERROR)
    else:  # e.g. its folder is gone, or the disk is full
        failed = main_view.tr("Can't save to {name}: {error}.")
        main_view.notify(failed.format(name=filepath.name, error=error), LogType.ERROR)


@define_view
class LanguageMenu(Menu):
    """A menu of the app's languages, the one shown checked; triggering one shows it.

    Make it a field of the main view. The main view gives it the languages it has catalogs
    for (`MainView.languages`), and keeps the shown one checked. The menu names each
    language in itself, whatever the language shown. The language isn't study data:
    never saved, loaded or reset.
    """

    _renderer_key = "menu"

    title: str = attrs.field(default=T("Language"), metadata={UI_TEXT: True})
    #: each language's action, its code as `data`; set with `set_languages`
    actions: list[ActionView] = attrs.field(factory=list[ActionView], metadata={OMIT: True})
    #: the languages' names, by code; a subclass extends it for a language it lacks:
    #: ``names = {**LanguageMenu.names, "eo": "Esperanto"}``
    names: ClassVar[Mapping[str, str]] = LANGUAGE_NAMES

    @property
    @override
    def children_views(self) -> list[View]:
        return [*super().children_views, *self.actions]

    def set_languages(self, languages: Sequence[str]) -> None:
        """Offer `languages`, by code, before the menu is rendered.

        A language whose first letter no other one shares gets a Ctrl+Shift shortcut.
        """
        initials = [language[:1].lower() for language in languages]
        self.actions = [
            ActionView(
                text=language_name(language, self.names),
                data=language,
                is_checkable=True,
                shortcut=f"Ctrl+Shift+{initial}" if initials.count(initial) == 1 else None,
            )
            for language, initial in zip(languages, initials)
        ]

    def action(self, language: str) -> ActionView:
        """Get the action of `language`, e.g. "fr"."""
        for action in self.actions:
            if action.data == language:
                return action
        msg = f"{type(self).__name__} doesn't offer {language!r}."
        raise KeyError(msg)

    def check(self, language: str) -> None:
        """Check `language`'s action, else its base language's: "fr-CA" checks French."""
        offered = [action.data for action in self.actions]
        base = language.replace("_", "-").split("-")[0]
        checked = language if language in offered else base
        for action in self.actions:
            action.is_checked = action.data == checked


class ColorScheme(Enum):
    """The colors that a `ThemeMenu` shows the app in: light, dark, or the system's."""

    LIGHT = "light"
    DARK = "dark"
    #: the system's light or dark scheme, followed as it changes
    SYSTEM = "system"


#: the title of a Theme menu, the web header's too
THEME_TEXT = T("Theme")


def scheme_text(scheme: ColorScheme) -> TranslatedText:
    """Get the name of `scheme` in a Theme menu, as written, to translate."""
    if scheme is ColorScheme.LIGHT:
        return T("Light")
    if scheme is ColorScheme.DARK:
        return T("Dark")
    if scheme is ColorScheme.SYSTEM:
        return T("System")
    assert_never(scheme)


def _scheme_action(scheme: ColorScheme) -> Callable[[], ActionView]:
    return lambda: ActionView(text=scheme_text(scheme), is_checkable=True)


@define_view
class ThemeMenu(Menu):
    """A menu of the app's color schemes, Light, Dark and System, the one shown checked.

    Make it a field of the main view. Triggering an action sets `scheme`, which the app can
    set too. Qt and Textual show the app in it; the web's header has a Theme menu of its own,
    and this one shows nothing there. The scheme isn't study data: never saved, loaded or
    reset.
    """

    _renderer_key = "theme_menu"

    title: str = attrs.field(default=THEME_TEXT, metadata={UI_TEXT: True})
    light: ActionView = attrs.Factory(_scheme_action(ColorScheme.LIGHT))
    dark: ActionView = attrs.Factory(_scheme_action(ColorScheme.DARK))
    system: ActionView = attrs.Factory(_scheme_action(ColorScheme.SYSTEM))

    def _show_scheme(self, attribute: attrs.Attribute[Any], scheme: ColorScheme) -> ColorScheme:
        """Check the action of the new `scheme`, then notify the renderer."""
        self._check(scheme)
        return cast("ColorScheme", notify_renderer(self, attribute, scheme))

    scheme: ColorScheme = attrs.field(default=ColorScheme.SYSTEM, on_setattr=_show_scheme)

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        for scheme in ColorScheme:
            self._action(scheme).triggered.connect(functools.partial(self._choose, scheme))
        self._check(self.scheme)

    def _action(self, scheme: ColorScheme) -> ActionView:
        """Get the action of `scheme`."""
        if scheme is ColorScheme.LIGHT:
            return self.light
        if scheme is ColorScheme.DARK:
            return self.dark
        if scheme is ColorScheme.SYSTEM:
            return self.system
        assert_never(scheme)

    def _choose(self, scheme: ColorScheme) -> None:
        # also the checked one: triggering it unchecked it
        self.scheme = scheme

    def _check(self, scheme: ColorScheme) -> None:
        for each in ColorScheme:
            self._action(each).is_checked = each is scheme
