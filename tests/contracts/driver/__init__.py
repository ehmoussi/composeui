"""What a driver does to a backend's widgets, as the user does.

A module per family of views: its actions, and `VIEWS`, the views that they work. Each backend's
driver has the same modules, such as `qtdriver/tables.py`.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Protocol

import pytest

from composeui.core._views.base import view_fields
from composeui.core.registry import has_renderer
from composeui.core.view import MainView
from tests.contracts.driver.actions import VIEWS as ACTIONS
from tests.contracts.driver.actions import ActionsDriver
from tests.contracts.driver.base import BaseDriver
from tests.contracts.driver.charts import VIEWS as CHARTS
from tests.contracts.driver.charts import ChartsDriver
from tests.contracts.driver.choices import VIEWS as CHOICES
from tests.contracts.driver.choices import ChoicesDriver
from tests.contracts.driver.containers import VIEWS as CONTAINERS
from tests.contracts.driver.containers import ContainersDriver
from tests.contracts.driver.content import VIEWS as CONTENT
from tests.contracts.driver.content import ContentDriver
from tests.contracts.driver.controls import VIEWS as CONTROLS
from tests.contracts.driver.controls import ControlsDriver
from tests.contracts.driver.dialogs import VIEWS as DIALOGS
from tests.contracts.driver.dialogs import DialogsDriver
from tests.contracts.driver.files import VIEWS as FILES
from tests.contracts.driver.files import FilesDriver
from tests.contracts.driver.forms import VIEWS as FORMS
from tests.contracts.driver.forms import FormsDriver
from tests.contracts.driver.graphics import VIEWS as GRAPHICS
from tests.contracts.driver.graphics import GraphicsDriver
from tests.contracts.driver.inputs import VIEWS as INPUTS
from tests.contracts.driver.inputs import InputsDriver
from tests.contracts.driver.navigation import VIEWS as NAVIGATION
from tests.contracts.driver.navigation import NavigationDriver
from tests.contracts.driver.tables import VIEWS as TABLES
from tests.contracts.driver.tables import TablesDriver

if TYPE_CHECKING:
    from composeui.core.registry import RendererType

#: the keys of the views that the actions of a family work
WORKED_VIEWS = (
    INPUTS
    | CONTROLS
    | CHOICES
    | TABLES
    | CONTAINERS
    | CONTENT
    | NAVIGATION
    | DIALOGS
    | ACTIONS
    | FILES
    | FORMS
    | CHARTS
    | GRAPHICS
)

#: the keys of the views that the test running has worked, for its note (`worked_views.py`)
worked_now: set[str] = set()


class Driver(
    BaseDriver,
    InputsDriver,
    ControlsDriver,
    ChoicesDriver,
    TablesDriver,
    ContainersDriver,
    ContentDriver,
    NavigationDriver,
    DialogsDriver,
    ActionsDriver,
    FilesDriver,
    FormsDriver,
    ChartsDriver,
    GraphicsDriver,
    Protocol,
):
    """Shows a main view on one backend and works its views as the user does."""


def skip_unless_shown(main_view: MainView, backend: RendererType) -> None:
    """Skip the test if `backend` has no renderer for a view that the test adds to `main_view`.

    A driver calls it before it renders the main view. The containers count too: without its form,
    a field isn't shown. The parts of every main view, such as its notification bar, don't: a
    backend without one would skip every test.
    """
    parts = [getattr(main_view, field.name) for field in view_fields(MainView)]
    views = [view for view in main_view.children_views if not any(view is part for part in parts)]
    while views:
        view = views.pop()
        views.extend(view.children_views)
        for key in view._renderer_keys():  # noqa: SLF001 (what the renderers' registry reads)
            if not has_renderer(backend, key):
                pytest.skip(f"{backend.name} doesn't show the views of the key {key!r}")  # ty: ignore[too-many-positional-arguments]


def check_worked(view: Any) -> None:
    """Check that `view` is of a family's `VIEWS`, and note that the test works it.

    An action calls it as it finds the view's widget, so that `VIEWS` leaves out no view worked.
    """
    key = view._renderer_keys()[0]  # noqa: SLF001 (what the renderers' registry reads)
    assert key in WORKED_VIEWS, f"add {key!r} to the `VIEWS` of its family, in {__name__}"
    worked_now.add(key)
