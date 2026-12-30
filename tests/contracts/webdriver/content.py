"""The status bar and the logs, on the web."""

from __future__ import annotations

from typing import TYPE_CHECKING

from tests.contracts.driver import check_worked
from tests.contracts.support import status_groups
from tests.contracts.webdriver.base import WebBase, _view_id
from tests.webcore.support import _element, _widget_id

if TYPE_CHECKING:
    from composeui.core.view import MainView, View


class WebContent(WebBase):
    def status_message(self, view: View) -> str:
        assert self._client is not None
        return _element(self._page(), _view_id(view)).text

    def status_zones(self, view: MainView) -> list[str]:
        for group in status_groups(view):
            check_worked(group)
        page = self._page()
        # the status bar's line, after the page's content: what it doesn't hold isn't found
        line = page[page.index('data-cui="status_line"') :]
        zones = [
            zone
            for group in status_groups(view)
            if "hidden" not in _element(line, _widget_id(group.renderer)).attributes
            for zone in group.children_views
        ]
        ids = sorted((_widget_id(zone.renderer) for zone in zones), key=line.index)
        shown = [_element(line, zone_id) for zone_id in ids]
        return [
            element.attributes.get("value") or element.text
            for element in shown
            if "hidden" not in element.attributes
        ]

    def log_text(self, view: View) -> str:
        assert self._client is not None
        return _element(self._page(), _view_id(view)).text
