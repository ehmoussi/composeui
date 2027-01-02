"""A package that shows a 3D solid on the web, with the scenes that ComposeUI lends to scripts.

Its entry point is installed by `install_solid_package`: the tests use the real path of a package.
"""

from __future__ import annotations

import math
import struct
import sys
from pathlib import Path
from typing import TYPE_CHECKING, ClassVar, Optional

from typing_extensions import override

import composeui as cui
from composeui.webcore.markup import Html
from composeui.webcore.pagefiles import WebFiles
from composeui.webcore.webrenderer import (
    OutdatedDataError,
    UnknownPlaceError,
    UnsupportedEventError,
    WebRenderer,
    is_index,
)
from tests.packages import install_package

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

    from markupsafe import Markup

#: the sides of the cylinder, few enough to see each of them when the faces are flat
SIDES = 8


@cui.define_view(renderer_key="tests_solid.solid")
class SolidView(cui.View):
    """A cylinder of radius 1, whose sides the user clicks."""

    title: str = ""
    height: float = 2.0
    #: whether its round face has normals
    is_smooth: bool = True
    #: the side clicked last
    side: Optional[int] = None


def solid_bytes(height: float) -> bytes:
    """Get x, y and z of each point, the bottom one of a side then the top one, as floats."""
    points = b""
    for side in range(SIDES):
        angle = 2 * math.pi * side / SIDES
        for z in (0.0, height):
            points += struct.pack("<3f", math.cos(angle), math.sin(angle), z)
    return points


class SolidRenderer(WebRenderer[SolidView]):
    _role = "solid"
    page_files: ClassVar[WebFiles | None] = WebFiles(
        folder=Path(__file__).parent / "solid_files", scripts=("solid.js",)
    )

    def __init__(self, view: SolidView) -> None:
        super().__init__(view)
        self._refresh_dispatcher.update(
            dict.fromkeys(("title", "height", "is_smooth", "side"), self._mark_dirty)
        )

    @property
    def _version(self) -> str:
        return str(self._view.height)

    @override
    def to_html(self, *, oob: bool = False) -> Markup:
        return Html(
            '<div {}><test-solid data-version="{}" data-title="{}" data-smooth="{}" role="region"'
            ' aria-label="Solid" tabindex="0" class="bg-base-100"'
            ' style="display:block;position:relative;height:300px;width:300px"></test-solid>'
            '<button type="button">Save the solid</button><p>Side: {}</p></div>'
        ).format(
            self._root_attributes(oob=oob),
            self._version,
            self._view.title,
            self._view.is_smooth,
            self._view.side,
        )

    @override
    def data_at(self, name: str, version: str) -> Callable[[], bytes] | None:
        if name != "points":
            return None
        if version != self._version:
            raise OutdatedDataError
        height = self._view.height
        return lambda: solid_bytes(height)

    @override
    def text_at(self, query: Mapping[str, str]) -> Callable[[], str]:
        side = self._read_side(query)
        return lambda: f"Side {side}"

    @override
    def dispatch(self, event: str, form: Mapping[str, str]) -> None:
        if event != "side":
            super().dispatch(event, form)
        try:
            self._view.side = self._read_side(form)
        except UnknownPlaceError:
            raise UnsupportedEventError(self, event) from None

    @staticmethod
    def _read_side(form: Mapping[str, str]) -> int:
        side = form.get("side", "")
        if not is_index(side) or int(side) >= SIDES:
            raise UnknownPlaceError(side)
        return int(side)


RENDERERS = {"tests_solid.solid": SolidRenderer}


def install_solid_package(folder: Path) -> None:
    """Install the package in `folder`; the test uses the fixture `packages`."""
    source = "from tests.solid import RENDERERS\n"
    install_package(folder, "tests-solid", "web = tests_solid:RENDERERS", {"tests_solid": source})
    sys.path.insert(0, str(folder))
