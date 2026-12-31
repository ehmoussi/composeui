"""The section of the guide that explains each view of the widget catalog.

Plain data, without Sphinx, so that `tests/test_docs.py` reads it too.
"""

from __future__ import annotations

_FIELDS = "user-guide/forms.md#forms-and-their-fields"
_RANGE_SLIDER = "widgets/text-number-and-date-fields.md#range-slider"
_FORM_DIALOGS = "widgets/dialogs.md#form-dialogs"
_ROWS = "user-guide/laying-out-views.md#rows-columns-and-grids"
_FILE_MENU = "user-guide/main-view.md#the-file-menu-and-picking-a-file"

#: the page of `docs/` and its section, by view
_SECTIONS = {
    "ActionView": "widgets/menus-and-toolbars.md#menus",
    "SeparatorAction": "widgets/menus-and-toolbars.md#menus",
    "Menu": "widgets/menus-and-toolbars.md#menus",
    "ToolBar": "widgets/menus-and-toolbars.md#toolbars",
    "RibbonGroup": "widgets/menus-and-toolbars.md#ribbon",
    "RibbonTab": "widgets/menus-and-toolbars.md#ribbon",
    "Ribbon": "widgets/menus-and-toolbars.md#ribbon",
    "MenuButtonView": "widgets/menus-and-toolbars.md#a-button-with-a-menu",
    "PickFileAction": _FILE_MENU,
    "FileMenu": _FILE_MENU,
    "LanguageMenu": "user-guide/translation.md",
    "ThemeMenu": "user-guide/apps-look.md#let-the-user-pick-light-or-dark",
    "ChartView": "widgets/charts.md",
    "PieChartView": "widgets/pie-charts-and-heatmaps.md#pie-charts",
    "ColorLegendView": "widgets/color-scales.md#a-color-legend",
    "ColorScaleForm": "widgets/color-scales.md#let-the-user-choose-the-colors",
    "ColorScaleDialog": "widgets/color-scales.md#let-the-user-choose-the-colors",
    "HeatmapView": "widgets/pie-charts-and-heatmaps.md#heatmaps",
    "RadioGroupView": "user-guide/forms.md#choices-in-a-row-or-a-column",
    "ComboBoxView": _FIELDS,
    "CheckListView": "widgets/choices.md#choices-of-several-values",
    "MultiComboBoxView": "widgets/choices.md#choices-of-several-values",
    "TreeView": "widgets/basic-widgets.md#tree",
    "HorizontalView": _ROWS,
    "VerticalView": _ROWS,
    "SplitterView": "widgets/tabs-and-panes.md#resizable-panes",
    "ExpanderView": "widgets/basic-widgets.md#expander",
    "TabPage": "widgets/tabs-and-panes.md#tabs",
    "TabView": "widgets/tabs-and-panes.md#tabs",
    "GridView": _ROWS,
    "PageAction": "widgets/organizing-the-window.md#a-badge-on-a-pages-entry",
    "PageView": "widgets/organizing-the-window.md#pages",
    "ListView": "widgets/tabs-and-panes.md#a-list-of-views",
    "StatusBar": "user-guide/main-view.md#the-status-bar",
    "StatusZones": "user-guide/main-view.md#status-bar-zones",
    "NotificationBar": "user-guide/main-view.md#notifications",
    "LogView": "widgets/showing-results.md#log-message",
    "LabelView": "widgets/basic-widgets.md#label",
    "MarkdownView": "widgets/showing-results.md#markdown",
    "ImageView": "widgets/showing-results.md#image",
    "ConsoleView": "widgets/text-editor-and-console.md#console",
    "MetricView": "widgets/showing-results.md#metric",
    "SliderView": "widgets/text-number-and-date-fields.md#slider",
    "FloatSliderView": "widgets/text-number-and-date-fields.md#decimal-slider",
    "RangeSliderView": _RANGE_SLIDER,
    "FloatRangeSliderView": _RANGE_SLIDER,
    "CheckBoxView": _FIELDS,
    "SwitchView": "widgets/choices.md#switch",
    "ButtonView": "widgets/basic-widgets.md#buttons",
    "DownloadView": "widgets/download.md",
    "ProgressBarView": "widgets/basic-widgets.md#progress-bar",
    "DialogButtonView": "widgets/dialogs.md#buttons-and-checks-of-a-dialog",
    "DialogView": "widgets/dialogs.md",
    "OkCancelDialogView": "widgets/dialogs.md#content-dialogs",
    "TypedFormDialogView": _FORM_DIALOGS,
    "FormDialogView": _FORM_DIALOGS,
    "ContentDialogView": "widgets/dialogs.md#content-dialogs",
    "BlankDialogView": "widgets/dialogs.md#blank-dialog",
    "ProgressDialogView": "widgets/dialogs.md#progress-dialog",
    "SavePathInputView": "widgets/file-and-folder-paths.md#save-path-input",
    "FolderPathInputView": "widgets/file-and-folder-paths.md#folder-path-input",
    "FilePathInputView": "widgets/file-and-folder-paths.md#file-path-input",
    "FileUploadView": "widgets/file-upload.md",
    "FormView": _FIELDS,
    "GroupFormView": _FIELDS,
    "MapView": "widgets/maps.md",
    "DrawingView": "widgets/showing-results.md#drawing",
    "InputView": _FIELDS,
    "PasswordInputView": "widgets/text-number-and-date-fields.md#password",
    "TextAreaView": "widgets/text-number-and-date-fields.md#text-area",
    "TextEditorView": "widgets/text-editor-and-console.md#text-editor",
    "FloatInputView": _FIELDS,
    "IntInputView": "widgets/text-number-and-date-fields.md#integer-input",
    "ParsedInputView": "widgets/text-number-and-date-fields.md#text-read-by-the-app",
    "DateInputView": "widgets/text-number-and-date-fields.md#date-input",
    "DateRangeInputView": "widgets/text-number-and-date-fields.md#date-range",
    "MainView": "user-guide/main-view.md",
    "MeshView": "widgets/meshes.md",
    "Router": "widgets/organizing-the-window.md#pages",
    "SidebarView": "widgets/organizing-the-window.md#sidebar",
    "LinkView": "widgets/organizing-the-window.md#links-between-pages",
    "BreadcrumbView": "widgets/organizing-the-window.md#links-between-pages",
    "TableView": "widgets/tables.md",
    "RecordTableView": "widgets/tables.md#a-table-of-records",
    "SourceTableView": "widgets/large-tables.md",
}


def guide_section(view: str) -> str:
    """Give the page of `docs/` that explains `view`, with its section.

    A form row, such as `FormSliderView`, is explained with its field, `SliderView`.
    """
    section = _SECTIONS.get(view)
    return _SECTIONS[view.removeprefix("Form")] if section is None else section
