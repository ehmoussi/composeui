"""Choices shared by the backend tests: a check list, a multi-combobox, a list with a search."""

from __future__ import annotations

import enum

import attrs
from typing_extensions import override

from composeui.core.view import (
    STRETCH,
    CheckListView,
    FormView,
    HorizontalView,
    LabelRowComboBoxView,
    LabelRowInputView,
    LabelRowMultiComboBoxView,
    LabelRowRadioGroupView,
    LabelView,
    MainView,
    Orientation,
    RadioGroupView,
    child,
    define_view,
)


class Base(enum.Enum):
    UNTER = 1
    HINTER = 2
    WEITER = 3


@define_view
class BasesRow(LabelRowMultiComboBoxView[Base]):
    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.values = {"Unter": Base.UNTER, "Hinter": Base.HINTER, "Weiter": Base.WEITER}


@define_view
class HoursList(CheckListView[int]):
    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.values = {"Early morning": 5, "Morning": 9, "Noon": 12, "Evening": 19}


@define_view
class ChoicesMainView(MainView):
    app_title = "Choices"
    extension = ".choices"

    bases: BasesRow = child(BasesRow, label="Bases")
    hours: HoursList = child(HoursList, has_search=True)


@define_view
class OneBaseMainView(ChoicesMainView):
    """Keeps a base chosen: the last one unchecked is checked again, in code."""

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.bases.selected_changed.connect(self._keep_one)

    def _keep_one(self, selected: list[Base]) -> None:
        if selected == []:
            self.bases.selected = [Base.UNTER]


@define_view
class GroupForm(FormView):
    group: LabelRowComboBoxView[str] = child(
        LabelRowComboBoxView,
        label="Group",
        values={f"Wall {number}": f"wall {number}" for number in range(1, 13)},
        value="wall 5",
        has_search=True,
    )


@define_view
class GroupMainView(MainView):
    """A drop-down list with a search, among more choices than a list shows."""

    app_title = "Groups"

    form: GroupForm = child(GroupForm)


@define_view
class CheckedGroupMainView(GroupMainView):
    """Checks its groups each time the user opens their list, and shows the count in the labels."""

    checks: LabelView = child(LabelView, text="Checks: 0")

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self._count = 0
        self.form.group.opened.connect(self._check)

    def _check(self) -> None:
        self._count += 1
        self.checks.text = f"Checks: {self._count}"
        self.form.group.values = {
            f"Wall {number} ({self._count})": f"wall {number}" for number in range(1, 13)
        }


#: longer than the summaries "None" and "Roof", and than a phone's screen
_LONG_GROUPS = {
    f"Wall {number} along the north side of the building's second floor": f"wall {number}"
    for number in range(1, 4)
}


@define_view
class CompactControls(HorizontalView):
    """Two drop-down lists in a row without shares: each as wide as its closed summary."""

    groups: LabelRowMultiComboBoxView[str] = attrs.field(
        factory=lambda: LabelRowMultiComboBoxView(
            label="Groups", values=_LONG_GROUPS, has_search=True
        ),
        metadata={STRETCH: 0},
    )
    group: LabelRowComboBoxView[str] = attrs.field(
        factory=lambda: LabelRowComboBoxView(
            label="Group",
            values={"Roof": "roof", **_LONG_GROUPS},
            value="roof",
            has_search=True,
        ),
        metadata={STRETCH: 0},
    )


@define_view
class CompactMainView(MainView):
    """Drop-down lists whose choices are longer than their closed summaries."""

    app_title = "Compact"

    controls: CompactControls = child(CompactControls)


@define_view
class OrientedMainView(MainView):
    """A radio group and a check list, laid out side by side or one above the other."""

    edge: RadioGroupView[str] = child(
        RadioGroupView,
        values={"Normal": "normal", "Chamfer": "chamfer", "Fillet": "fillet"},
        value="chamfer",
    )
    hours: CheckListView[int] = child(
        CheckListView,
        values={"Morning": 9, "Noon": 12, "Evening": 19},
        selected=[12],
        orientation=Orientation.HORIZONTAL,
    )


@define_view
class ElementForm(FormView):
    """A form with a group of radio buttons that wraps in a narrow window, and a field after it."""

    element: LabelRowRadioGroupView[str] = child(
        LabelRowRadioGroupView,
        label="Element",
        values={
            f"{order} elements": order.lower()
            for order in ("Linear", "Quadratic", "Cubic", "Quartic", "Quintic")
        },
        value="linear",
    )
    name: LabelRowInputView = child(LabelRowInputView, label="Name")


@define_view
class ElementFormMainView(MainView):
    form: ElementForm = child(ElementForm)
