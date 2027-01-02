"""How one backend shows a main view, a page or a dialog: the settings that no other one has."""

from __future__ import annotations

from typing import TYPE_CHECKING, Optional, Union

import attrs

from composeui.core._views.base import PageWidth, view_fields

if TYPE_CHECKING:
    from composeui.core._views.base import View


@attrs.frozen(kw_only=True)
class QtWindow:
    """The window of a main view on Qt: the size that it opens at, and its least size.

    A main view sets it as its `MainView.qt`, e.g. ``qt = QtWindow(size=(1200, 800))``. Each
    size is a width and a height, in pixels. The user can then resize the window, down to
    `minimum_size`.
    """

    #: the size that the window opens at, or less on a screen with less room. None opens it at
    #: the size that its content asks for, at least `minimum_size`
    size: Optional[tuple[int, int]] = None
    #: the least size that the user can give to the window
    minimum_size: tuple[int, int] = (720, 480)

    def __attrs_post_init__(self) -> None:
        if self.size is None:
            return
        if self.size[0] < self.minimum_size[0] or self.size[1] < self.minimum_size[1]:
            msg = (
                f"size={self.size!r} is below minimum_size={self.minimum_size!r}: the window can't"
                " open at it. Give a smaller minimum_size too"
            )
            raise ValueError(msg)


@attrs.frozen(kw_only=True)
class WebPage:
    """How the web shows a page, or the content of a main view: its width, and its card.

    A page or a main view sets it as its ``web``, e.g. ``web = WebPage(width=PageWidth.WIDE)``.
    """

    #: how wide the content may grow
    width: PageWidth = PageWidth.NARROW
    #: whether the content is in a card. Without it, the content shows on the window's
    #: background, e.g. sections drawn as cards of their own (``Frame(card=True)``)
    has_card: bool = True


@attrs.frozen(kw_only=True)
class QtDialog:
    """The window of a dialog on Qt: the size that it opens at.

    A form, content or blank dialog takes it as its ``qt``, e.g. ``qt=QtDialog(size=(900, 600))``.
    With None for the height, the dialog is as high as its content: ``size=(900, None)``.
    The user can then resize the dialog, which opens again at the user's size until the app closes.
    """

    #: the width and the height that the dialog opens at, in pixels: less on a screen with less
    #: room, and more when its content needs it. A height of None is the one that the content asks
    #: for at this width. None opens the dialog at the size that its content asks for
    size: Optional[tuple[int, Optional[int]]] = None

    def __attrs_post_init__(self) -> None:
        if self.size is None:
            return
        width, height = self.size
        if width <= 0 or (height is not None and height <= 0):
            msg = (
                f"size={self.size!r} must be a positive width and height, in pixels, or None for"
                " the height"
            )
            raise ValueError(msg)


@attrs.frozen(kw_only=True)
class TextualDialog:
    """How a terminal shows a dialog: its width, e.g. ``textual=TextualDialog(width=140)``."""

    #: the width of the dialog, its border included, in columns: less in a narrower terminal. None
    #: takes 70% of the terminal, and at most 100 columns
    width: Optional[int] = None

    def __attrs_post_init__(self) -> None:
        if self.width is not None and self.width <= 0:
            msg = f"width={self.width!r} must be a positive number of columns"
            raise ValueError(msg)


@attrs.frozen(kw_only=True)
class WebDialog:
    """How the web shows a dialog: its width, e.g. ``web=WebDialog(width=PageWidth.WIDE)``.

    Or in pixels: ``web=WebDialog(width=700)``.
    """

    #: how wide the dialog may grow, e.g. for a table or a chart: a width of the web's pages, or a
    #: number of pixels. Less in a narrower window
    width: Union[PageWidth, int] = PageWidth.NARROW

    def __attrs_post_init__(self) -> None:
        if not isinstance(self.width, PageWidth) and self.width <= 0:
            msg = f"width={self.width!r} must be a PageWidth or a positive number of pixels"
            raise ValueError(msg)


#: the settings that a page or a main view held before, each with its type and what replaces it
_MOVED = (
    ("width", PageWidth, "web = WebPage(width=...)"),
    ("has_card", bool, "web = WebPage(has_card=...)"),
)
#: and those of a main view alone
_MOVED_FROM_MAIN_VIEW = (
    ("minimum_width", int, "qt = QtWindow(minimum_size=(..., ...))"),
    ("minimum_height", int, "qt = QtWindow(minimum_size=(..., ...))"),
    ("max_upload_size", int, "run(..., web_settings=WebSettings(max_upload_size=...))"),
    ("max_study_size", int, "run(..., web_settings=WebSettings(max_study_size=...))"),
    ("min_free_disk", int, "run(..., web_settings=WebSettings(min_free_disk=...))"),
)


def check_looks(view: View, **looks: type) -> None:
    """Raise `TypeError` if `view` has another value than a setting of `looks`, by its name.

    Or if its class still has a setting that moved, which would change nothing without a word.
    """
    cls = type(view)
    for name, kind in looks.items():
        if not isinstance(getattr(view, name), kind):
            message = (
                f"{cls.__name__}.{name} must be a {kind.__name__}: give another name to a view"
                " or a value of the app"
            )
            raise TypeError(message)
    fields = {field.name for field in view_fields(cls)}
    for name, kind, replacement in (*_MOVED, *(_MOVED_FROM_MAIN_VIEW if "qt" in looks else ())):
        # its type tells it from a view of the app with the same name. Only a field is read from
        # `view`: a property could need what isn't built yet
        if isinstance(getattr(view if name in fields else cls, name, None), kind):
            message = f"{cls.__name__} sets {name}, which changes nothing: write {replacement}"
            raise TypeError(message)
