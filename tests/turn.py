"""A package whose web renderer writes HTML, with a script and a stylesheet of its own.

Its entry point is installed by `install_turn_package`: the tests use the real path of a package.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import TYPE_CHECKING, ClassVar

import attrs
from typing_extensions import override

import composeui as cui
from composeui.webcore.markup import Html
from composeui.webcore.pagefiles import WebFiles
from composeui.webcore.webrenderer import WebRenderer
from tests.packages import install_package

if TYPE_CHECKING:
    from collections.abc import Mapping

    from markupsafe import Markup

FOLDER = Path(__file__).parent / "turn_files"
FILES = WebFiles(folder=FOLDER, scripts=("steps.js", "turn.js"), stylesheets=("turn.css",))


@cui.define_view(renderer_key="tests_turn.turn")
class TurnView(cui.View):
    """A number that the user turns up."""

    name: str = ""
    value: int = 0
    turned: cui.Signal[int] = attrs.field(factory=cui.Signal)


class TurnRenderer(WebRenderer[TurnView]):
    _role = "turn"
    page_files: ClassVar[WebFiles | None] = FILES

    def __init__(self, view: TurnView) -> None:
        super().__init__(view)
        self._refresh_dispatcher.update({"name": self._mark_dirty, "value": self._mark_dirty})

    @override
    def to_html(self, *, oob: bool = False) -> Markup:
        return Html(
            "<div {}><p>{} is at {}</p><p hidden>Kept hidden</p>"
            '<test-turn class="test-turn" data-name="{}">'
            '<input type="hidden" name="value" value="{}" hx-post="/_composeui/widget/{}"'
            ' hx-trigger="turned" data-post-event hx-swap="none"></test-turn></div>'
        ).format(
            self._root_attributes(oob=oob),
            self._view.name,
            self._view.value,
            self._view.name,
            self._view.value,
            self.widget_id,
        )

    @override
    def dispatch(self, event: str, form: Mapping[str, str]) -> None:
        if event != "turned":
            super().dispatch(event, form)
        self._view.value = int(form["value"])
        self._view.turned.emit(self._view.value)


RENDERERS = {"tests_turn.turn": TurnRenderer}


def install_turn_package(folder: Path) -> None:
    """Install the package in `folder`; the test uses the fixture `packages`."""
    source = "from tests.turn import RENDERERS\n"
    install_package(folder, "tests-turn", "web = tests_turn:RENDERERS", {"tests_turn": source})
    sys.path.insert(0, str(folder))
