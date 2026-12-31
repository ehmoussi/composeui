# Widgets

These pages show how to use each widget:

- [Basic widgets](widgets/basic-widgets.md): labels, buttons, progress bars, expanders, and trees
- [Text, number, and date fields](widgets/text-number-and-date-fields.md):
  long texts, passwords, numbers, dates, and sliders
- [Choices](widgets/choices.md): switches, drop-down lists with a search, and several choices
- [Text editor and console](widgets/text-editor-and-console.md):
  the text of a file, and the output of a process
- [File and folder paths](widgets/file-and-folder-paths.md): the path of a file or a folder
- [File upload](widgets/file-upload.md): a file that the user gives to the app
- [Download](widgets/download.md): a file that the app gives to the user
- [Showing results](widgets/showing-results.md):
  metrics, log messages, Markdown, images, and drawings
- [Tables](widgets/tables.md): which table to choose, and rows to sort, filter, and edit
- [Widgets in table cells](widgets/table-cells.md): check boxes, paths, and links in the cells
- [Details and menus of a row](widgets/table-rows.md): a detail under a row, and a menu of actions
- [A large table](widgets/large-tables.md): rows read from a list, SQLite, or a dataframe
- [Color scales](widgets/color-scales.md): cells colored by their value, with a legend, a
  logarithm or bands, and a form where the user chooses the colors
- [Charts](widgets/charts.md): lines, dots, bars, and histograms
- [Chart axes and reference lines](widgets/chart-axes.md): bounds, dates, a second y axis, and
  reference lines
- [Chart zoom, toolbar, and clicks](widgets/chart-interactions.md): what the user does on a chart
- [Pie charts and heatmaps](widgets/pie-charts-and-heatmaps.md): the parts of a total, and a grid
  of values
- [Maps](widgets/maps.md): geographic points and areas on a map
- [Meshes](widgets/meshes.md): 3D meshes with their fields
- [Meshes from other libraries](widgets/meshes-from-other-libraries.md): a mesh of VTK, PyVista,
  MEDCoupling, meshlane, or mefikit
- [Organizing the window](widgets/organizing-the-window.md): pages, links between them, and a
  sidebar
- [Tabs, panes, and a list of views](widgets/tabs-and-panes.md): views that share a page
- [Menus and toolbars](widgets/menus-and-toolbars.md): menus, a button with a menu, toolbars, and a
  ribbon
- [Dialogs](widgets/dialogs.md): form, content, blank and progress dialogs, their width on the web,
  their buttons, and replacing a file

[Forms](user-guide/forms.md) lists every field of a form, and explains how to check them.
[Laying out views](user-guide/laying-out-views.md) shows how to place the widgets.

The catalog below lists each view that a backend renders, grouped by family. Each name links to its
[API reference](api/view.md), and "How to use it" to the section that explains the view, with
examples. Select a screenshot to see it at full size. A check mark (✓) means the backend supports
the view and a screenshot is pending. A dash (—) means the backend has no renderer for the view.
Textual shows window menu shortcuts in the footer. The
[widget gallery](examples-guide.md#widget-gallery) shows each view in an app, with the code that
makes it.

## Views

The key under each name identifies the view's renderer (its `_renderer_key`).

```{widget-catalog}
:kind: views
```

## Form rows

A form row is a field with its label, in a `FormView`. The form renders the row. The key
under each name identifies the field's renderer (its `_field_renderer_key`).

```{widget-catalog}
:kind: form-rows
```

```{toctree}
:hidden:

widgets/basic-widgets
widgets/text-number-and-date-fields
widgets/choices
widgets/text-editor-and-console
widgets/file-and-folder-paths
widgets/file-upload
widgets/download
widgets/showing-results
widgets/tables
widgets/table-cells
widgets/table-rows
widgets/large-tables
widgets/color-scales
widgets/charts
widgets/chart-axes
widgets/chart-interactions
widgets/pie-charts-and-heatmaps
widgets/maps
widgets/meshes
widgets/meshes-from-other-libraries
widgets/organizing-the-window
widgets/tabs-and-panes
widgets/menus-and-toolbars
widgets/dialogs
```
