"""The names of the core that each backend needs, besides the public ones, in one place.

A change of one of them reaches Qt, Textual and the web: look at how each uses it. A backend takes
them from here, and their definitions stay with their subject. `tests/test_code_rules.py` lists the
internal names that only one or two backends take from elsewhere, and refuses a new one.
These names are ComposeUI's own: they can change in any release.
"""

from __future__ import annotations

from composeui.core._userchanges import (
    take_checked,
    take_end,
    take_expanded,
    take_expanded_node,
    take_handles,
    take_lengths,
    take_node,
    take_number,
    take_tab,
    take_value,
)
from composeui.core._views.base import (
    FilledView,
    RefusingInput,
    emit_if_made,
    filled_view,
    filled_views,
    finish_edit,
    is_vertical,
    take_typed,
)
from composeui.core._views.choices import ChoicesShown, OptionsShown
from composeui.core._views.content import (
    image_content,
    shown_index,
    shown_last_line,
    shown_lines_after,
)
from composeui.core._views.controls import RANGE_DASH, StepRules
from composeui.core._views.dialogs import HoldingDialogView
from composeui.core._views.files import upload_summary, with_extension
from composeui.core._views.inputs import (
    Lexer,
    date_hint,
    highlight_lines,
    parse_decimal,
    read_date,
)
from composeui.core._views.navigation import (
    entries_place,
    inner_routers,
    lists_pages,
    outer_router,
    outermost_router,
    path_inside,
)
from composeui.core._views.tables import (
    PLAIN_CELL,
    ClickAction,
    SourceTableByPosition,
    click_action,
    rows_count,
    split_pattern,
)
from composeui.core.chartcolors import series_color
from composeui.core.colorscale import text_color
from composeui.core.jobs import FOLLOW_SECONDS
from composeui.core.renderer import GivenBackError
from composeui.core.services import RunningServices
from composeui.core.signal import SignalNoArgs

__all__ = [
    "FOLLOW_SECONDS",
    "PLAIN_CELL",
    "RANGE_DASH",
    "ChoicesShown",
    "ClickAction",
    "FilledView",
    "GivenBackError",
    "HoldingDialogView",
    "Lexer",
    "OptionsShown",
    "RefusingInput",
    "RunningServices",
    "SignalNoArgs",
    "SourceTableByPosition",
    "StepRules",
    "click_action",
    "date_hint",
    "emit_if_made",
    "entries_place",
    "filled_view",
    "filled_views",
    "finish_edit",
    "highlight_lines",
    "image_content",
    "inner_routers",
    "is_vertical",
    "lists_pages",
    "outer_router",
    "outermost_router",
    "parse_decimal",
    "path_inside",
    "read_date",
    "rows_count",
    "series_color",
    "shown_index",
    "shown_last_line",
    "shown_lines_after",
    "split_pattern",
    "take_checked",
    "take_end",
    "take_expanded",
    "take_expanded_node",
    "take_handles",
    "take_lengths",
    "take_node",
    "take_number",
    "take_tab",
    "take_typed",
    "take_value",
    "text_color",
    "upload_summary",
    "with_extension",
]
