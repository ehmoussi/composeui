---
name: renderers
description: "Use before adding, changing or reviewing a ComposeUI view or how a backend draws it: code in src/composeui/core/_views/, core/view.py, core/registry.py, qtcore/, textualcore/ or webcore/, the page's scripts and css/, a new widget or a new backend. Holds where each renderer and helper goes, the renderer contract, and the rules of Qt (signals, `&` in titles), Textual and the web (HTML, requests, scripts)."
---

# Renderers

A view is an `attrs` class of `composeui.core`. In each backend, a renderer binds it to a toolkit
widget. These rules cover both. Read first the part of the technical guide that explains the code
that you change:

- [Views and renderers](../../../docs/technical-guide/architecture.md#views-and-renderers): what
  each module holds, and what happens when a field changes.
- [The registry](../../../docs/technical-guide/architecture.md#the-registry): how a view gets its
  renderer, a package's or an app's own one included.
- [Add a widget](../../../docs/technical-guide/extending.md#add-a-widget) and
  [Add a backend](../../../docs/technical-guide/extending.md#add-a-backend): the steps, with the
  tests and the documentation. Follow them in order.
- [Design of the web backend](../../../docs/technical-guide/web-backend.md), then the page after it
  that covers the subject, such as [sessions](../../../docs/technical-guide/web-sessions.md) or
  [the page's scripts](../../../docs/technical-guide/web-scripts.md).
- [Styles of the web backend](../../../docs/technical-guide/development.md#styles-of-the-web-backend)
  before you change `css/` or a class in `webcore`. Then run `make css`, and commit the built file.

## Where the code goes

- **A family has a module in each place:** `core/_views/`, and each backend's `_renderers/`. Add a
  module for a new family, and split one that starts to mix two, whatever its length.
- **`core/view.py` only exports, and a backend's `renderers.py` only maps keys.** A family
  module imports another family's module directly, never `renderers.py`, and a module of `_views/`
  never imports `core/view.py`. Else the imports make a cycle (`tests/test_code_rules.py`).
- **A backend takes an internal name of the core from `core/backend.py`,** which holds those that
  the three use. `INTERNAL_NAMES_LEFT` (`tests/test_code_rules.py`) lists the others: add a name
  there only for a rule that two backends share.
- **A base treats none of its families apart.** `core/_views/base.py` names no concrete view, and a
  backend's base (`qtrenderer.py`, `textualrenderer.py`, `webrenderer.py`) imports no module of
  `_renderers/` at run time (`tests/test_code_rules.py`). To treat one view or renderer apart, add a
  method with a default to the base, as `_check_again` and `_keep_model` do in `View`, and
  `is_drawn_apart` and `shows` in `WebRenderer`.
- **`core/_views/main.py` holds `MainView` and the state code,** which may name any view. A module
  that it imports can't name `MainView` in a field: only `base.py` gets it, from `main.py`.
- **`forms.py` owns `_widget_of`** and the form-row widget cache, on Qt and Textual. On Qt,
  `containers.py` owns the layout and dialog-parent helpers. On Textual, `actions.py` owns
  `_ComposeUIApp`, its action dispatch and key bindings.
- **On Qt, `maprenderer.py` stays lazy:** `_renderers/graphics.py` loads it only when a map is
  rendered, not with the backend.

## Every view and renderer

- **Implement `render`, `refresh_attribute` and `_refresh_dispatcher`,** with one handler per view
  attribute that the renderer cares about. A missing handler raises
  `MissingRefreshAttributeFunctionError`, except for a field that a subclass adds without a
  `_renderer_key` of its own, which holds data (`_added_fields` in `core/_views/base.py`). So a view
  of ComposeUI that adds fields to another sets `_renderer_key` again
  (`tests/test_renderer_registry.py`).
- **A backend can leave a view out.** Without a renderer for its key, it doesn't show the view.
- **A view's signals report the user's changes only.** A renderer shows a value set by code without
  the widget reporting it:
  - `refresh_attribute` blocks the widget's signals on Qt, and the messages that its class and its
    bases define on Textual. Not for `is_enabled` and `is_visible` on Textual, nor on Qt for the
    widget that the user is in: a field that the user must leave reports the end of the edit.
  - What a child widget reports meanwhile doesn't reach the methods given to `_connect` on Qt: use
    `connect_slot` for a signal that code changes too, such as `matches_changed` or `resized`. On
    Textual, only a renderer outside ComposeUI blocks its children's messages: in ours, block the
    child in the handler, or remember the text set, as `ComposeTextArea.set_text` does. A composeui
    `Signal` is never blocked.
- **Set the view from the user's change in one of three blocks,** which give back a value that the
  view refuses: `stop_refresh()`, `taking_text()` for a text being typed, whose edit `finish_edit`
  ends, or `giving_back()` when the widget must show the new value. They raise a `GivenBackError`.
  The caller of the handler drops it: catch it only to finish the handler's own work.
- **Emit the view's value, not the user's:** the field's converter may have changed it.
- **Write what a user's change does once,** in `core/_userchanges.py`, when two backends do the same
  with it. `take_value` sets and reports the value of most fields.

## Qt

- **Import Qt from `qtpy`,** never from `PySide6` or `PyQt*`.
- **Give a button, a check box, a menu, an action, a tab or a group box its text through
  `plain_title`** (`qtcore/widgets/qplaintext.py`). Else Qt takes the `&` of "R&D" for the mark of a
  shortcut's letter, and shows "RD". A label (`plain_label`), a tooltip (`plain_tool_tip`) and an
  accessible name need no `plain_title`. A label of a pyqtgraph plot (a title, an axis' title or
  unit, a legend's name) takes its text through `plain_html`: it always reads HTML.
- **Connect a widget's signal to the renderer's own methods with `_connect`,** and to a view's
  signal with `_relay`:

  ```python
  self._connect(widget.toggled, self._update_checked)
  self._relay(self._view.toggled, widget.toggled)
  ```

  Both build a `QtSlot` (`qtcore/qtslot.py`), a `QObject` child of the widget, that PySide connects
  as a Qt slot. PySide searches its whole table of other connections, such as to a lambda, each time
  a sender is deleted: keep those for a widget that a page has few of, such as a table.
- **Pass all the methods of one signal to one `_connect`,** in order, as each `QtSlot` takes time to
  make:
  `self._connect(field.editingFinished, self._finish, self._view.editing_finished.call_callbacks)`.
  A widget's own slots, methods of a `QObject`, need no `QtSlot`.
- **Give a widget built or moved after its window shows its place for Tab,** with
  `put_in_tab_order` (`qtcore/taborder.py`). Qt puts it after all the other fields of the window.
  Mark the end of a widget that holds others with `end_tab_order` once it is built. The `first` of
  `put_in_tab_order` is a button or a `tab_anchor`, never a scroll area. Never read the order with
  `nextInFocusChain`: with PySide, the app can crash.

## Web

Load the `web-security` skill too when a browser reaches what you change.

- **Build HTML with `Html(template).format(...)`** (`webcore/markup.py`), which escapes every value,
  never with an f-string. `Html` is a `Markup` that reads each template once:
  `Markup(template).format` reads it again at each call.
- **A request that acts finds its widget with `WebSession._acting`,** which refuses one that the
  page doesn't let act (disabled or hidden). A request that only reads uses `_widget`. No other code
  looks up `renderers` by id (`tests/test_code_rules.py`).
- **Never call `json.loads`:** use `read_json` (`core/_json.py`).
- **Put a script's feature in the file of its domain** in `webcore/static/`: `page.js`, `tables.js`,
  `charts.js`, `maps.js`, `scenes.js`, `meshes.js` or `widgets.js`. They are classic scripts with
  JSDoc types, each one closure that shares only `window.ComposeUI`.
- **`make js-check` must pass.** Type what you add with a JSDoc cast, not with a runtime check that
  changes what the code does.
