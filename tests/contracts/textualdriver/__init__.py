"""The Textual driver: keys pressed through the headless pilot."""

from __future__ import annotations

from tests.contracts.textualdriver.actions import TextualActions
from tests.contracts.textualdriver.charts import TextualCharts
from tests.contracts.textualdriver.choices import TextualChoices
from tests.contracts.textualdriver.containers import TextualContainers
from tests.contracts.textualdriver.content import TextualContent
from tests.contracts.textualdriver.controls import TextualControls
from tests.contracts.textualdriver.dialogs import TextualDialogs
from tests.contracts.textualdriver.files import TextualFiles
from tests.contracts.textualdriver.forms import TextualForms
from tests.contracts.textualdriver.graphics import TextualGraphics
from tests.contracts.textualdriver.inputs import TextualInputs
from tests.contracts.textualdriver.navigation import TextualNavigation
from tests.contracts.textualdriver.tables import TextualTables


class TextualDriver(
    TextualInputs,
    TextualControls,
    TextualChoices,
    TextualTables,
    TextualContainers,
    TextualContent,
    TextualNavigation,
    TextualDialogs,
    TextualActions,
    TextualFiles,
    TextualForms,
    TextualCharts,
    TextualGraphics,
):
    """Works the views of every family."""
