"""The web driver: the posts the page sends, through the Starlette test client.

The page posts a field's text on `input`, as the user types, and again on `change`, when the field
loses the focus after a change, with the values of its box (`hx-vals`, a date range's end),
and a text area's line breaks as the form encodes them, CRLF. A check box posts on
`change`, and a slider its value, or a range its two positions, on `input` and `change`.
A radio button or a drop-down list posts its choice's key on `change`, a choice's box
its key and its state, the search field its text, a tree's button its node's path. A button, an
entry of a menu and a dialog's answer post the values that they hold (`hx-vals`) on a click. What
the page's scripts do is for `tests/test_browser.py`.
"""

from __future__ import annotations

from tests.contracts.webdriver.charts import WebCharts
from tests.contracts.webdriver.choices import WebChoices
from tests.contracts.webdriver.containers import WebContainers
from tests.contracts.webdriver.content import WebContent
from tests.contracts.webdriver.controls import WebControls
from tests.contracts.webdriver.dialogs import WebDialogs
from tests.contracts.webdriver.files import WebFiles
from tests.contracts.webdriver.forms import WebForms
from tests.contracts.webdriver.graphics import WebGraphics
from tests.contracts.webdriver.inputs import WebInputs
from tests.contracts.webdriver.navigation import WebNavigation
from tests.contracts.webdriver.tables import WebTables


class WebDriver(
    WebInputs,
    WebControls,
    WebChoices,
    WebTables,
    WebContainers,
    WebContent,
    WebNavigation,
    WebDialogs,
    WebFiles,
    WebForms,
    WebCharts,
    WebGraphics,
):
    """Works the views of every family."""
