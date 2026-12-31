"""Two dialogs without OK and Cancel: the tests of `BlankDialogView` on every backend."""

from __future__ import annotations

from attrs import Factory

from composeui.core.view import (
    BlankDialogView,
    DialogButtonView,
    InputView,
    LabelView,
    MainView,
    child,
    define_view,
)


@define_view
class PlotDialog(BlankDialogView[LabelView]):
    content: LabelView = child(LabelView, text="Head and flow")
    export: DialogButtonView = child(DialogButtonView, text="Print")
    close: DialogButtonView = child(DialogButtonView, text="Close", closes=True, checks=False)


@define_view
class PlotMainView(MainView):
    plot: PlotDialog = child(PlotDialog, title="Plot", text="Pump P-101")
    #: no button at all
    notice: BlankDialogView[InputView] = Factory(lambda: BlankDialogView(content=InputView()))
