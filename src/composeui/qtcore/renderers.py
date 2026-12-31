"""The Qt backend's renderers by key, which `composeui.core.registry` looks up."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from composeui.qtcore._renderers.actions import (
    QtActionRenderer,
    QtMenuButtonRenderer,
    QtMenuRenderer,
    QtRibbonGroupRenderer,
    QtRibbonRenderer,
    QtRibbonTabRenderer,
    QtSeparatorRenderer,
    QtThemeMenuRenderer,
    QtToolBarRenderer,
)
from composeui.qtcore._renderers.charts import (
    QtChartRenderer,
    QtColorLegendRenderer,
    QtHeatmapRenderer,
    QtPieChartRenderer,
)
from composeui.qtcore._renderers.choices import (
    QtCheckListRenderer,
    QtComboBoxRenderer,
    QtMultiComboBoxRenderer,
    QtRadioGroupRenderer,
    QtTreeRenderer,
)
from composeui.qtcore._renderers.containers import (
    QtExpanderRenderer,
    QtGridRenderer,
    QtHorizontalRenderer,
    QtListRenderer,
    QtPageRenderer,
    QtSplitterRenderer,
    QtTabPageRenderer,
    QtTabsRenderer,
    QtVerticalRenderer,
)
from composeui.qtcore._renderers.content import (
    QtConsoleRenderer,
    QtImageRenderer,
    QtLabelRenderer,
    QtLogRenderer,
    QtMarkdownRenderer,
    QtMetricRenderer,
    QtNotificationBarRenderer,
    QtStatusBarRenderer,
    QtStatusZonesRenderer,
)
from composeui.qtcore._renderers.controls import (
    QtButtonRenderer,
    QtCheckBoxRenderer,
    QtDialogButtonRenderer,
    QtDownloadRenderer,
    QtFloatRangeSliderRenderer,
    QtFloatSliderRenderer,
    QtProgressBarRenderer,
    QtRangeSliderRenderer,
    QtSliderRenderer,
    QtSwitchRenderer,
)
from composeui.qtcore._renderers.dialogs import (
    QtBlankDialogRenderer,
    QtDialogRenderer,
    QtFormDialogRenderer,
)
from composeui.qtcore._renderers.files import (
    QtFilePathInputRenderer,
    QtFileUploadRenderer,
    QtFolderPathInputRenderer,
    QtSavePathInputRenderer,
)
from composeui.qtcore._renderers.forms import (
    QtFormLabelRenderer,
    QtFormRenderer,
    QtGroupFormRenderer,
)
from composeui.qtcore._renderers.graphics import (
    QtDrawingRenderer,
    _map_renderer,
    _mesh_renderer,
)
from composeui.qtcore._renderers.inputs import (
    QtDateInputRenderer,
    QtDateRangeInputRenderer,
    QtFloatInputRenderer,
    QtInputRenderer,
    QtIntInputRenderer,
    QtPasswordInputRenderer,
    QtTextAreaRenderer,
    QtTextEditorRenderer,
)
from composeui.qtcore._renderers.navigation import (
    QtBreadcrumbRenderer,
    QtLinkRenderer,
    QtMainRenderer,
    QtRouterRenderer,
    QtSidebarRenderer,
)
from composeui.qtcore._renderers.tables import QtSourceTableRenderer, QtTableRenderer

if TYPE_CHECKING:
    from collections.abc import Callable

    from composeui.core.renderer import Renderer


#: renderer keys of the Qt backend, looked up by `composeui.core.registry.create_renderer`
RENDERERS: dict[str, Callable[[Any], Renderer[Any, Any]]] = {
    "action": QtActionRenderer,
    "button": QtButtonRenderer,
    "download": QtDownloadRenderer,
    "dialog_button": QtDialogButtonRenderer,
    "chart": QtChartRenderer,
    "color_legend": QtColorLegendRenderer,
    "pie_chart": QtPieChartRenderer,
    "heatmap": QtHeatmapRenderer,
    "drawing": QtDrawingRenderer,
    "map": _map_renderer,
    "mesh": _mesh_renderer,
    "checkbox": QtCheckBoxRenderer,
    "switch": QtSwitchRenderer,
    "check_list": QtCheckListRenderer,
    "combobox": QtComboBoxRenderer,
    "source_table": QtSourceTableRenderer,
    "date_input": QtDateInputRenderer,
    "date_range_input": QtDateRangeInputRenderer,
    "file_path_input": QtFilePathInputRenderer,
    "file_upload": QtFileUploadRenderer,
    "folder_path_input": QtFolderPathInputRenderer,
    "save_path_input": QtSavePathInputRenderer,
    "dialog": QtDialogRenderer,
    "expander": QtExpanderRenderer,
    "float_input": QtFloatInputRenderer,
    "int_input": QtIntInputRenderer,
    "form": QtFormRenderer,
    "content_dialog": QtFormDialogRenderer,
    "blank_dialog": QtBlankDialogRenderer,
    "form_dialog": QtFormDialogRenderer,
    "form_label": QtFormLabelRenderer,
    "grid": QtGridRenderer,
    "group_form": QtGroupFormRenderer,
    "horizontal": QtHorizontalRenderer,
    "input": QtInputRenderer,
    "password_input": QtPasswordInputRenderer,
    "label": QtLabelRenderer,
    "list": QtListRenderer,
    "log": QtLogRenderer,
    "main": QtMainRenderer,
    "image": QtImageRenderer,
    "markdown": QtMarkdownRenderer,
    "console": QtConsoleRenderer,
    "menu": QtMenuRenderer,
    "menu_button": QtMenuButtonRenderer,
    "theme_menu": QtThemeMenuRenderer,
    "metric": QtMetricRenderer,
    "multi_combobox": QtMultiComboBoxRenderer,
    "notification_bar": QtNotificationBarRenderer,
    "page": QtPageRenderer,
    "progress_bar": QtProgressBarRenderer,
    "slider": QtSliderRenderer,
    "float_range_slider": QtFloatRangeSliderRenderer,
    "float_slider": QtFloatSliderRenderer,
    "radio_group": QtRadioGroupRenderer,
    "range_slider": QtRangeSliderRenderer,
    "ribbon": QtRibbonRenderer,
    "ribbon_group": QtRibbonGroupRenderer,
    "ribbon_tab": QtRibbonTabRenderer,
    "router": QtRouterRenderer,
    "link": QtLinkRenderer,
    "breadcrumb": QtBreadcrumbRenderer,
    "separator": QtSeparatorRenderer,
    "sidebar": QtSidebarRenderer,
    "splitter": QtSplitterRenderer,
    "status_bar": QtStatusBarRenderer,
    "status_zones": QtStatusZonesRenderer,
    "table": QtTableRenderer,
    "text_area": QtTextAreaRenderer,
    "text_editor": QtTextEditorRenderer,
    "tab_page": QtTabPageRenderer,
    "tabs": QtTabsRenderer,
    "toolbar": QtToolBarRenderer,
    "tree": QtTreeRenderer,
    "vertical": QtVerticalRenderer,
}
