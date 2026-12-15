"""A main view with zones in its status bar, shared by the tests of every backend."""

from __future__ import annotations

from composeui.core.view import (
    ButtonView,
    LabelView,
    MainView,
    ProgressBarView,
    StatusZones,
    child,
    define_view,
)


@define_view
class RunZones(StatusZones):
    state: LabelView = child(LabelView, text="Ready")
    last_run: LabelView = child(LabelView, text="Last run: 2026-12-15 12:03")
    progress: ProgressBarView = child(ProgressBarView, value=40)


@define_view
class ZonesMainView(MainView):
    zones: RunZones = child(RunZones)
    save: ButtonView = child(ButtonView, text="Save")
    run: ButtonView = child(ButtonView, text="Run")
