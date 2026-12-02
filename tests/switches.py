"""A switch, shared by the backend tests of `SwitchView`."""

from __future__ import annotations

from composeui.core.view import MainView, SwitchView, child, define_view


@define_view
class SwitchMainView(MainView):
    """A setting that applies at once, shown as a switch."""

    live: SwitchView = child(SwitchView, text="Live updates")
