"""The section of the guide that explains each view of the widget catalog.

Plain data, without Sphinx, so that `tests/test_docs.py` reads it too.
"""

from __future__ import annotations

_FIELDS = "user-guide/forms.md#forms-and-their-fields"
_RANGE_SLIDER = "widgets/text-number-and-date-fields.md#range-slider"
_FORM_DIALOGS = "widgets/organizing-the-window.md#form-dialogs"
_ROWS = "user-guide/laying-out-views.md#rows-columns-and-grids"
_FILE_MENU = "user-guide/main-view.md#the-file-menu-and-picking-a-file"

#: the page of `docs/` and its section, by view
_SECTIONS = {
    "ActionView": "widgets/organizing-the-window.md#menus",
    "SeparatorAction": "widgets/organizing-the-window.md#menus",
    "Menu": "widgets/organizing-the-window.md#menus",
    "ToolBar": "widgets/organizing-the-window.md#toolbars",
    "RibbonGroup": "widgets/organizing-the-window.md#ribbon",
    "RibbonTab": "widgets/organizing-the-window.md#ribbon",
    "Ribbon": "widgets/organizing-the-window.md#ribbon",
    "MenuButtonView": "widgets/organizing-the-window.md#a-button-with-a-menu",
    "PickFileAction": _FILE_MENU,
    "FileMenu": _FILE_MENU,
    "LanguageMenu": "user-guide/translation.md",
    "ThemeMenu": "user-guide/running-the-app.md#let-the-user-pick-light-or-dark",
    "ChartView": "widgets/charts.md",
    "PieChartView": "widgets/charts.md#pie-charts",
    "ColorLegendView": "widgets/tables.md#a-color-legend",
    "HeatmapView": "widgets/charts.md#heatmaps",
    "RadioGroupView": "user-guide/forms.md#choices-in-a-row-or-a-column",
    "ComboBoxView": _FIELDS,
    "CheckListView": "widgets/choices.md#choices-of-several-values",
    "MultiComboBoxView": "widgets/choices.md#choices-of-several-values",
    "TreeView": "widgets/basic-widgets.md#tree",
    "HorizontalView": _ROWS,
    "VerticalView": _ROWS,
    "SplitterView": "widgets/organizing-the-window.md#resizable-panes",
    "ExpanderView": "widgets/basic-widgets.md#expander",
    "TabPage": "widgets/organizing-the-window.md#tabs",
    "TabView": "widgets/organizing-the-window.md#tabs",
    "GridView": _ROWS,
    "PageAction": "widgets/organizing-the-window.md#a-badge-on-a-pages-entry",
    "PageView": "widgets/organizing-the-window.md#pages",
    "ListView": "widgets/organizing-the-window.md#a-list-of-views",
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
    "DialogButtonView": "widgets/organizing-the-window.md#buttons-and-checks-of-a-dialog",
    "DialogView": "widgets/organizing-the-window.md#dialogs",
    "OkCancelDialogView": "widgets/organizing-the-window.md#content-dialogs",
    "TypedFormDialogView": _FORM_DIALOGS,
    "FormDialogView": _FORM_DIALOGS,
    "ContentDialogView": "widgets/organizing-the-window.md#content-dialogs",
    "SavePathInputView": "widgets/file-and-folder-paths.md#save-path-input",
    "FolderPathInputView": "widgets/file-and-folder-paths.md#folder-path-input",
    "FilePathInputView": "widgets/file-and-folder-paths.md#file-path-input",
    "FileUploadView": "widgets/file-upload.md",
    "FormView": _FIELDS,
    "GroupFormView": _FIELDS,
    "MapView": "widgets/maps.md",
    "DrawingView": "widgets/showing-results.md#drawing",
    "InputView": _FIELDS,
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
    "SourceTableView": "widgets/tables.md#a-large-table",
}


def guide_section(view: str) -> str:
    """Give the page of `docs/` that explains `view`, with its section.

    A form row, such as `FormSliderView`, is explained with its field, `SliderView`.
    """
    section = _SECTIONS.get(view)
    return _SECTIONS[view.removeprefix("Form")] if section is None else section
