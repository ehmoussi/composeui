"""The Qt driver: keys and clicks on the real widgets, in an active window."""

from __future__ import annotations

from tests.contracts.qtdriver.actions import QtActions
from tests.contracts.qtdriver.charts import QtCharts
from tests.contracts.qtdriver.choices import QtChoices
from tests.contracts.qtdriver.containers import QtContainers
from tests.contracts.qtdriver.content import QtContent
from tests.contracts.qtdriver.controls import QtControls
from tests.contracts.qtdriver.dialogs import QtDialogs
from tests.contracts.qtdriver.files import QtFiles
from tests.contracts.qtdriver.forms import QtForms
from tests.contracts.qtdriver.graphics import QtGraphics
from tests.contracts.qtdriver.inputs import QtInputs
from tests.contracts.qtdriver.navigation import QtNavigation
from tests.contracts.qtdriver.tables import QtTables


class QtDriver(
    QtInputs,
    QtControls,
    QtChoices,
    QtTables,
    QtContainers,
    QtContent,
    QtNavigation,
    QtDialogs,
    QtActions,
    QtFiles,
    QtForms,
    QtCharts,
    QtGraphics,
):
    """Works the views of every family."""
