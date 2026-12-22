# Widgets

These pages show how to use each widget:

- [Basic widgets](widgets/basic-widgets.md): labels, buttons, progress bars, expanders, and trees
- [Text, number, and date fields](widgets/text-number-and-date-fields.md):
  long texts, numbers, dates, and sliders
- [Choices](widgets/choices.md): switches, drop-down lists with a search, and several choices
- [Text editor and console](widgets/text-editor-and-console.md):
  the text of a file, and the output of a process
- [File and folder paths](widgets/file-and-folder-paths.md): the path of a file or a folder
- [File upload](widgets/file-upload.md): a file that the user gives to the app
- [Download](widgets/download.md): a file that the app gives to the user
- [Showing results](widgets/showing-results.md):
  metrics, log messages, Markdown, images, and drawings
- [Tables](widgets/tables.md): rows to sort, filter, and edit, small or large
- [Charts](widgets/charts.md): lines, dots, bars, pie charts, and heatmaps
- [Maps](widgets/maps.md): geographic points on a map
- [Meshes](widgets/meshes.md): 3D meshes with their fields
- [Organizing the window](widgets/organizing-the-window.md): pages, tabs, panes, menus, toolbars, a
  sidebar, and dialogs

[Forms](user-guide/forms.md) lists every field of a form, and explains how to check them.
[Laying out views](user-guide/laying-out-views.md) shows how to place the widgets.

The catalog below lists each view that a backend renders, grouped by family. Each name links to its
[API reference](api/view.md), and "How to use it" to the section that explains the view, with
examples. Select a screenshot to see it at full size. A check mark (✓) means the backend supports
the view and a screenshot is pending. A dash (—) means the backend has no renderer for the view.
Textual shows window menu shortcuts in the footer.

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
widgets/charts
widgets/maps
widgets/meshes
widgets/organizing-the-window
```
