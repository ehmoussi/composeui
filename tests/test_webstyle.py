"""Tests of `WebStyle`'s and `QtStyle`'s checks: the names of the stylesheets they load."""

from __future__ import annotations

import re

import pytest

from composeui.core.qtstyle import QtStyle
from composeui.core.webstyle import WebStyle


@pytest.mark.parametrize("style", [WebStyle, QtStyle])
@pytest.mark.parametrize(
    ("stylesheet", "folder", "message"),
    [
        ("studio{suffix}", None, "pass folder too"),
        ("../studio{suffix}", "style", "by its relative path"),
        ("/srv/studio{suffix}", "style", "by its relative path"),
        ("css\\studio{suffix}", "style", "by its relative path"),
        ("studio.txt", "style", "by its relative path"),
        ("studio{other}", "style", "by its relative path"),  # the other backend's
    ],
)
def test_a_stylesheet_out_of_the_folder_is_refused(
    style: type[WebStyle | QtStyle], stylesheet: str, folder: str | None, message: str
) -> None:
    suffix, other = (".css", ".qss") if style is WebStyle else (".qss", ".css")
    with pytest.raises(ValueError, match=re.escape(message)):
        style(folder=folder, stylesheets=[stylesheet.format(suffix=suffix, other=other)])
