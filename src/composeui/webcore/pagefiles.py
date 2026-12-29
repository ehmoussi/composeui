"""The scripts and the stylesheets that a package's web renderer adds to the page.

A renderer class names them in its `page_files`. The page loads them once, when it shows the first
widget that needs them (`widgets.js`). As the renderer classes, this module can change in any
release.
"""

from __future__ import annotations

import hashlib
import json
import logging
import threading
from pathlib import Path
from typing import TYPE_CHECKING, Final
from urllib.parse import quote

import attrs

from composeui.core.webwidget import (
    NO_NEEDS,
    PageNeeds,
    _names,
    _resolved,
    check_files,
    joined_needs,
    missing_needs,
    needs_code,
)
from composeui.webcore.markup import Html

if TYPE_CHECKING:
    from collections.abc import Callable

    from markupsafe import Markup

_LOGGER = logging.getLogger("COMPOSEUI")
#: the folders that the page can load files of, by the name that their address holds
_FOLDERS: Final[dict[str, Path]] = {}
#: what the log said already: a page draws a widget again and again
_REFUSED: Final[set[tuple[str, str]]] = set()
_REFUSED_LOCK: Final = threading.Lock()


@attrs.frozen(kw_only=True)
class WebFiles:
    """The scripts and the stylesheets that the HTML of a web renderer needs.

    Raise `ValueError` when the folder doesn't hold one of them.
    """

    #: the folder whose scripts, styles, JSON, fonts and images the page can load. Anyone who
    #: reaches the server can read them: keep nothing else in it
    folder: Path = attrs.field(converter=_resolved)
    #: the scripts, by their path in `folder`: JavaScript modules, which the page runs once, in
    #: this order
    scripts: tuple[str, ...] = attrs.field(default=(), converter=_names)
    #: the stylesheets, by their path in `folder`, which the page loads before the scripts
    stylesheets: tuple[str, ...] = attrs.field(default=(), converter=_names)
    #: what the scripts need that the page refuses by default. The page shows the widget only
    #: once the app agrees to all of it (`WebSettings.page_needs`)
    needs: PageNeeds = attrs.field(factory=PageNeeds)

    def __attrs_post_init__(self) -> None:
        check_files(self.folder, self.scripts, self.stylesheets)
        _FOLDERS[self._folder_name] = self.folder

    @property
    def _folder_name(self) -> str:
        """Name the folder in an address, without its path.

        Two renderers that name one script of a folder have one address for it: the page runs it
        once. Without a dot, unlike a view's key (`add_web_widget`).
        """
        return hashlib.blake2b(str(self.folder).encode(), digest_size=8).hexdigest()

    def attribute(self, name: str, agreed: PageNeeds, tr: Callable[[str], str]) -> Markup:
        """Get the attribute that names the files to the page, for the root tag of a widget.

        Without the files when the app didn't agree to all that they need (`agreed`): the page
        shows the message in the widget's place. `name` is the renderer's, for the log.
        """
        is_shown = is_agreed(self.needs, agreed)
        if not is_shown:
            log_refused(f"{name} doesn't show", self._folder_name, self.needs, agreed)
        folder = f"/_composeui/widget-files/{self._folder_name}/"
        files = {
            "stylesheets": [folder + quote(name) for name in self.stylesheets],
            "scripts": [folder + quote(name) for name in self.scripts],
        }
        return Html('data-page-files="{}" data-page-files-message="{}"').format(
            json.dumps(files) if is_shown else "",
            failed_text(tr) if is_shown else refused_text(tr),
        )


def page_folder(name: str) -> Path | None:
    """Get the folder of a `WebFiles` by the name that its address holds; None if none has it."""
    return _FOLDERS.get(name)


def failed_text(tr: Callable[[str], str]) -> str:
    """Get what shows in the place of a widget whose files didn't load."""
    return tr("This widget can't be shown. Reload the page to try again.")


def refused_text(tr: Callable[[str], str]) -> str:
    """Get what shows in the place of a widget whose needs the app didn't agree to."""
    return tr("This widget can't be shown: the app doesn't allow what it needs.")


def is_agreed(needs: PageNeeds, agreed: PageNeeds) -> bool:
    """Tell whether the app agreed to all of `needs`."""
    return needs == NO_NEEDS or missing_needs(needs, agreed) == NO_NEEDS


def log_refused(what: str, key: str, needs: PageNeeds, agreed: PageNeeds) -> None:
    """Log once `what` doesn't show, and what to write for the app to agree to its `needs`."""
    # with what the app agreed to before: the line replaces its own
    code = needs_code(joined_needs(agreed, needs))
    with _REFUSED_LOCK:
        if (key, code) in _REFUSED:
            return
        _REFUSED.add((key, code))
    _LOGGER.error(
        "%s: the page doesn't allow all that this needs. If you agree, write"
        " this in the app's WebSettings: page_needs=%s",
        what,
        code,
    )
