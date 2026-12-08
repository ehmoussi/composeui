"""A window with a Theme menu, shared by the backend tests of the menu."""

from __future__ import annotations

from attrs import Factory

from composeui.core.view import LabelView, MainView, ThemeMenu, define_view


@define_view
class ThemeMenuMainView(MainView):
    theme_menu: ThemeMenu = Factory(ThemeMenu)
    label: LabelView = Factory(LabelView)
