# API reference

This reference is built from the docstrings of the code. `composeui.core` holds the views,
the signals, and the application. It imports no backend. The backend modules hold the
application classes that `composeui.core.application.run` starts. The package `composeui`
holds the public names of the modules of `composeui.core` that apps use too: `composeui.FormView` is
`composeui.core.view.FormView` (see
[One import for the whole API](../user-guide/core-concepts.md#one-import-for-the-whole-api)).
The [architecture](../technical-guide/architecture.md) explains how the parts fit together.

```{toctree}
:caption: composeui.core

view
signal
application
client
theme
webstyle
webwidget
qtstyle
model
sqlitemodel
dataframesource
dashboard
study
jobs
shared
services
reactivity
reload
autosave
translation
translationcheck
renderer
registry
chartimage
histogram
colorscale
geojson
hexagons
```

```{toctree}
:caption: Backends

backends
```

```{toctree}
:caption: Tests of a widget

testing
```
