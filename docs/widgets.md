# Widget catalog

This catalog lists each view that a backend renders, grouped by family.
Each name links to its [API reference](api/view.md). The
[user guide](user-guide/widgets.md) shows how to use them. Select a screenshot to see it at
full size. A check mark (✓) means the backend supports the view and a screenshot is pending.
A dash (—) means the backend has no renderer for the view.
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
