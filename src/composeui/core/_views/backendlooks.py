"""How one backend shows a main view, a page or a dialog: the settings that no other one has."""

from __future__ import annotations

from typing import Optional

import attrs

from composeui.core._views.base import PageWidth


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
class WebDialog:
    """How the web shows a dialog: its width, e.g. ``web=WebDialog(width=PageWidth.WIDE)``."""

    #: how wide the dialog may grow, e.g. for a table or a chart
    width: PageWidth = PageWidth.NARROW
