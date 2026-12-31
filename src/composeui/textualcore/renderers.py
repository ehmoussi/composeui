"""The Textual backend's renderers by key, which `composeui.core.registry` looks up."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from composeui.textualcore._renderers.actions import (
    TextualActionRenderer,
    TextualMenuButtonRenderer,
    TextualMenuRenderer,
    TextualRibbonGroupRenderer,
    TextualRibbonRenderer,
    TextualRibbonTabRenderer,
    TextualSeparatorRenderer,
    TextualThemeMenuRenderer,
    TextualToolBarRenderer,
)
from composeui.textualcore._renderers.charts import (
    TextualChartRenderer,
    TextualColorLegendRenderer,
    TextualHeatmapRenderer,
    TextualPieChartRenderer,
)
from composeui.textualcore._renderers.choices import (
    TextualCheckListRenderer,
    TextualComboBoxRenderer,
    TextualMultiComboBoxRenderer,
    TextualRadioGroupRenderer,
    TextualTreeRenderer,
)
from composeui.textualcore._renderers.containers import (
    TextualExpanderRenderer,
    TextualGridRenderer,
    TextualHorizontalRenderer,
    TextualListRenderer,
    TextualPageRenderer,
    TextualSplitterRenderer,
    TextualTabPageRenderer,
    TextualTabsRenderer,
    TextualVerticalRenderer,
)
from composeui.textualcore._renderers.content import (
    TextualConsoleRenderer,
    TextualImageRenderer,
    TextualLabelRenderer,
    TextualLogRenderer,
    TextualMarkdownRenderer,
    TextualMetricRenderer,
    TextualNotificationBarRenderer,
    TextualStatusBarRenderer,
    TextualStatusZonesRenderer,
)
from composeui.textualcore._renderers.controls import (
    TextualButtonRenderer,
    TextualCheckBoxRenderer,
    TextualDialogButtonRenderer,
    TextualDownloadRenderer,
    TextualFloatRangeSliderRenderer,
    TextualFloatSliderRenderer,
    TextualProgressBarRenderer,
    TextualRangeSliderRenderer,
    TextualSliderRenderer,
    TextualSwitchRenderer,
)
from composeui.textualcore._renderers.dialogs import (
    TextualBlankDialogRenderer,
    TextualDialogRenderer,
    TextualFormDialogRenderer,
)
from composeui.textualcore._renderers.files import (
    TextualFilePathInputRenderer,
    TextualFileUploadRenderer,
    TextualFolderPathInputRenderer,
    TextualSavePathInputRenderer,
)
from composeui.textualcore._renderers.forms import (
    TextualFormLabelRenderer,
    TextualFormRenderer,
    TextualGroupFormRenderer,
)
from composeui.textualcore._renderers.graphics import TextualDrawingRenderer
from composeui.textualcore._renderers.inputs import (
    TextualDateInputRenderer,
    TextualDateRangeInputRenderer,
    TextualFloatInputRenderer,
    TextualInputRenderer,
    TextualIntInputRenderer,
    TextualPasswordInputRenderer,
    TextualTextAreaRenderer,
    TextualTextEditorRenderer,
)
from composeui.textualcore._renderers.navigation import (
    TextualBreadcrumbRenderer,
    TextualLinkRenderer,
    TextualMainRenderer,
    TextualRouterRenderer,
    TextualSidebarRenderer,
)
from composeui.textualcore._renderers.tables import TextualSourceTableRenderer, TextualTableRenderer

if TYPE_CHECKING:
    from collections.abc import Callable

    from composeui.core.renderer import Renderer


#: renderer keys of the Textual backend, looked up by `composeui.core.registry.create_renderer`
RENDERERS: dict[str, Callable[[Any], Renderer[Any, Any]]] = {
    "action": TextualActionRenderer,
    "button": TextualButtonRenderer,
    "download": TextualDownloadRenderer,
    "dialog_button": TextualDialogButtonRenderer,
    "chart": TextualChartRenderer,
    "color_legend": TextualColorLegendRenderer,
    "pie_chart": TextualPieChartRenderer,
    "heatmap": TextualHeatmapRenderer,
    "drawing": TextualDrawingRenderer,
    "checkbox": TextualCheckBoxRenderer,
    "switch": TextualSwitchRenderer,
    "check_list": TextualCheckListRenderer,
    "combobox": TextualComboBoxRenderer,
    "source_table": TextualSourceTableRenderer,
    "date_input": TextualDateInputRenderer,
    "date_range_input": TextualDateRangeInputRenderer,
    "file_path_input": TextualFilePathInputRenderer,
    "file_upload": TextualFileUploadRenderer,
    "folder_path_input": TextualFolderPathInputRenderer,
    "save_path_input": TextualSavePathInputRenderer,
    "dialog": TextualDialogRenderer,
    "expander": TextualExpanderRenderer,
    "float_input": TextualFloatInputRenderer,
    "int_input": TextualIntInputRenderer,
    "form": TextualFormRenderer,
    "content_dialog": TextualFormDialogRenderer,
    "blank_dialog": TextualBlankDialogRenderer,
    "form_dialog": TextualFormDialogRenderer,
    "form_label": TextualFormLabelRenderer,
    "grid": TextualGridRenderer,
    "group_form": TextualGroupFormRenderer,
    "horizontal": TextualHorizontalRenderer,
    "input": TextualInputRenderer,
    "password_input": TextualPasswordInputRenderer,
    "label": TextualLabelRenderer,
    "list": TextualListRenderer,
    "log": TextualLogRenderer,
    "main": TextualMainRenderer,
    "image": TextualImageRenderer,
    "markdown": TextualMarkdownRenderer,
    "console": TextualConsoleRenderer,
    "menu": TextualMenuRenderer,
    "menu_button": TextualMenuButtonRenderer,
    "theme_menu": TextualThemeMenuRenderer,
    "metric": TextualMetricRenderer,
    "multi_combobox": TextualMultiComboBoxRenderer,
    "page": TextualPageRenderer,
    "progress_bar": TextualProgressBarRenderer,
    "slider": TextualSliderRenderer,
    "float_range_slider": TextualFloatRangeSliderRenderer,
    "float_slider": TextualFloatSliderRenderer,
    "radio_group": TextualRadioGroupRenderer,
    "range_slider": TextualRangeSliderRenderer,
    "ribbon": TextualRibbonRenderer,
    "ribbon_group": TextualRibbonGroupRenderer,
    "ribbon_tab": TextualRibbonTabRenderer,
    "router": TextualRouterRenderer,
    "link": TextualLinkRenderer,
    "breadcrumb": TextualBreadcrumbRenderer,
    "separator": TextualSeparatorRenderer,
    "sidebar": TextualSidebarRenderer,
    "splitter": TextualSplitterRenderer,
    "notification_bar": TextualNotificationBarRenderer,
    "status_bar": TextualStatusBarRenderer,
    "status_zones": TextualStatusZonesRenderer,
    "table": TextualTableRenderer,
    "text_area": TextualTextAreaRenderer,
    "text_editor": TextualTextEditorRenderer,
    "tab_page": TextualTabPageRenderer,
    "tabs": TextualTabsRenderer,
    "toolbar": TextualToolBarRenderer,
    "tree": TextualTreeRenderer,
    "vertical": TextualVerticalRenderer,
}
