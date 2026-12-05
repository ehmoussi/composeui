"""Tests of `WebStyle`'s checks: the stylesheets that the page may load."""

from __future__ import annotations

import re

import pytest

from composeui.core.webstyle import WebStyle


@pytest.mark.parametrize(
    ("stylesheets", "folder", "message"),
    [
        (("studio.css",), None, "pass folder too"),
        (("../studio.css",), "style", "by its relative path"),
        (("/srv/studio.css",), "style", "by its relative path"),
        (("css\\studio.css",), "style", "by its relative path"),
        (("studio.txt",), "style", "by its relative path"),
    ],
)
def test_a_stylesheet_out_of_the_folder_is_refused(
    stylesheets: tuple[str, ...], folder: str | None, message: str
) -> None:
    with pytest.raises(ValueError, match=re.escape(message)):
        WebStyle(folder=folder, stylesheets=stylesheets)
