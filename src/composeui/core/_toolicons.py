"""The icons of a chart's toolbar and of a password's button, drawn alike by Qt and the web."""

from __future__ import annotations

from typing import Final

#: what draws each icon in an SVG of 24 by 24, with lines 2 wide and rounded
TOOL_ICONS: Final = {
    "zoom": (
        '<circle cx="11" cy="11" r="8"/><path d="m21 21-4.35-4.35"/>'
        '<path d="M11 8v6"/><path d="M8 11h6"/>'
    ),
    "pan": (
        '<path d="M12 2v20"/><path d="m15 19-3 3-3-3"/><path d="m19 9 3 3-3 3"/>'
        '<path d="M2 12h20"/><path d="m5 9-3 3 3 3"/><path d="m9 5 3-3 3 3"/>'
    ),
    "reset": ('<path d="M3 12a9 9 0 1 0 9-9 9.75 9.75 0 0 0-6.74 2.74L3 8"/><path d="M3 3v5h5"/>'),
    "save": (
        '<path d="M12 15V3"/><path d="m7 10 5 5 5-5"/>'
        '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/>'
    ),
}

#: what draws a password's button, as `TOOL_ICONS`: the text hidden, then shown
SHOW_ICON: Final = (
    '<path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12Z"/><circle cx="12" cy="12" r="3"/>'
)
HIDE_ICON: Final = SHOW_ICON + '<path d="m3 3 18 18"/>'
