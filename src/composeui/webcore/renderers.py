"""The web backend's renderers by key, which `composeui.core.registry` looks up."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Callable, Final

from composeui.webcore._renderers.actions import (
    WebActionRenderer,
    WebMenuButtonRenderer,
    WebMenuRenderer,
    WebRibbonGroupRenderer,
    WebRibbonRenderer,
    WebRibbonTabRenderer,
    WebSeparatorRenderer,
    WebThemeMenuRenderer,
    WebToolBarRenderer,
)
from composeui.webcore._renderers.charts import (
    WebChartRenderer,
    WebColorLegendRenderer,
    WebHeatmapRenderer,
    WebPieChartRenderer,
)
from composeui.webcore._renderers.choices import (
    WebCheckListRenderer,
    WebComboBoxRenderer,
    WebMultiComboBoxRenderer,
    WebRadioGroupRenderer,
    WebTreeRenderer,
)
from composeui.webcore._renderers.containers import (
    WebExpanderRenderer,
    WebGridRenderer,
    WebHorizontalRenderer,
    WebListRenderer,
    WebPageRenderer,
    WebSplitterRenderer,
    WebTabPageRenderer,
    WebTabsRenderer,
    WebVerticalRenderer,
)
from composeui.webcore._renderers.content import (
    WebConsoleRenderer,
    WebImageRenderer,
    WebLabelRenderer,
    WebLogRenderer,
    WebMarkdownRenderer,
    WebMetricRenderer,
    WebNotificationBarRenderer,
    WebStatusBarRenderer,
    WebStatusZonesRenderer,
)
from composeui.webcore._renderers.controls import (
    WebButtonRenderer,
    WebCheckBoxRenderer,
    WebDialogButtonRenderer,
    WebDownloadRenderer,
    WebFloatRangeSliderRenderer,
    WebFloatSliderRenderer,
    WebProgressBarRenderer,
    WebRangeSliderRenderer,
    WebSliderRenderer,
    WebSwitchRenderer,
)
from composeui.webcore._renderers.dialogs import (
    WebBlankDialogRenderer,
    WebDialogRenderer,
    WebFormDialogRenderer,
)
from composeui.webcore._renderers.files import (
    WebFilePathInputRenderer,
    WebFileUploadRenderer,
    WebFolderPathInputRenderer,
    WebSavePathInputRenderer,
)
from composeui.webcore._renderers.forms import (
    WebFormLabelRenderer,
    WebFormRenderer,
    WebGroupFormRenderer,
)
from composeui.webcore._renderers.graphics import (
    WebDrawingRenderer,
    WebMapRenderer,
    WebMeshRenderer,
)
from composeui.webcore._renderers.inputs import (
    WebDateInputRenderer,
    WebDateRangeInputRenderer,
    WebFloatInputRenderer,
    WebInputRenderer,
    WebIntInputRenderer,
    WebPasswordInputRenderer,
    WebTextAreaRenderer,
    WebTextEditorRenderer,
)
from composeui.webcore._renderers.navigation import (
    WebBreadcrumbRenderer,
    WebLinkRenderer,
    WebMainRenderer,
    WebRouterRenderer,
    WebSidebarRenderer,
)
from composeui.webcore._renderers.tables import WebSourceTableRenderer, WebTableRenderer
from composeui.webcore._renderers.webwidget import WebWidgetRenderer

if TYPE_CHECKING:
    from composeui.core.renderer import Renderer

#: renderer keys of the web backend, looked up by `composeui.core.registry.create_renderer`
RENDERERS: Final[dict[str, Callable[[Any], Renderer[Any, Any]]]] = {
    "action": WebActionRenderer,
    "button": WebButtonRenderer,
    "download": WebDownloadRenderer,
    "dialog_button": WebDialogButtonRenderer,
    "chart": WebChartRenderer,
    "color_legend": WebColorLegendRenderer,
    "pie_chart": WebPieChartRenderer,
    "heatmap": WebHeatmapRenderer,
    "drawing": WebDrawingRenderer,
    "map": WebMapRenderer,
    "mesh": WebMeshRenderer,
    "checkbox": WebCheckBoxRenderer,
    "switch": WebSwitchRenderer,
    "check_list": WebCheckListRenderer,
    "combobox": WebComboBoxRenderer,
    "source_table": WebSourceTableRenderer,
    "date_input": WebDateInputRenderer,
    "date_range_input": WebDateRangeInputRenderer,
    "file_path_input": WebFilePathInputRenderer,
    "file_upload": WebFileUploadRenderer,
    "folder_path_input": WebFolderPathInputRenderer,
    "save_path_input": WebSavePathInputRenderer,
    "dialog": WebDialogRenderer,
    "expander": WebExpanderRenderer,
    "float_input": WebFloatInputRenderer,
    "int_input": WebIntInputRenderer,
    "form": WebFormRenderer,
    "content_dialog": WebFormDialogRenderer,
    "blank_dialog": WebBlankDialogRenderer,
    "form_dialog": WebFormDialogRenderer,
    "form_label": WebFormLabelRenderer,
    "grid": WebGridRenderer,
    "group_form": WebGroupFormRenderer,
    "horizontal": WebHorizontalRenderer,
    "input": WebInputRenderer,
    "password_input": WebPasswordInputRenderer,
    "label": WebLabelRenderer,
    "list": WebListRenderer,
    "log": WebLogRenderer,
    "main": WebMainRenderer,
    "image": WebImageRenderer,
    "markdown": WebMarkdownRenderer,
    "console": WebConsoleRenderer,
    "menu": WebMenuRenderer,
    "menu_button": WebMenuButtonRenderer,
    "theme_menu": WebThemeMenuRenderer,
    "metric": WebMetricRenderer,
    "multi_combobox": WebMultiComboBoxRenderer,
    "page": WebPageRenderer,
    "progress_bar": WebProgressBarRenderer,
    "slider": WebSliderRenderer,
    "float_range_slider": WebFloatRangeSliderRenderer,
    "float_slider": WebFloatSliderRenderer,
    "radio_group": WebRadioGroupRenderer,
    "range_slider": WebRangeSliderRenderer,
    "ribbon": WebRibbonRenderer,
    "ribbon_group": WebRibbonGroupRenderer,
    "ribbon_tab": WebRibbonTabRenderer,
    "router": WebRouterRenderer,
    "link": WebLinkRenderer,
    "breadcrumb": WebBreadcrumbRenderer,
    "separator": WebSeparatorRenderer,
    "sidebar": WebSidebarRenderer,
    "splitter": WebSplitterRenderer,
    "notification_bar": WebNotificationBarRenderer,
    "status_bar": WebStatusBarRenderer,
    "status_zones": WebStatusZonesRenderer,
    "table": WebTableRenderer,
    "text_area": WebTextAreaRenderer,
    "text_editor": WebTextEditorRenderer,
    "tab_page": WebTabPageRenderer,
    "tabs": WebTabsRenderer,
    "toolbar": WebToolBarRenderer,
    "tree": WebTreeRenderer,
    "vertical": WebVerticalRenderer,
    "web_widget": WebWidgetRenderer,
}
