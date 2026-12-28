"""The web renderer of `tests.angle`, which only the web backend imports."""

from __future__ import annotations

from typing import TYPE_CHECKING

from typing_extensions import override

from composeui.webcore.markup import Html
from composeui.webcore.webrenderer import WebRenderer
from tests.angle import AngleView

if TYPE_CHECKING:
    from markupsafe import Markup

_ANGLE = Html("<p {}>{} degrees</p>")


class WebAngle(WebRenderer[AngleView]):
    _role = "angle"

    @override
    def to_html(self, *, oob: bool = False) -> Markup:
        return _ANGLE.format(self._root_attributes(oob=oob), self._view.value)
