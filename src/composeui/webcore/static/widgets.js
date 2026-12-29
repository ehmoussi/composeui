/* the widgets that a script of the app or of a package draws (see `WebWidgetRenderer`). The page
   loads this script once it shows the first one, then calls `sync` at each change of the page.

   A script is a module that exports `mount(element, view)`: it draws in `element`, and returns
   an object, or a promise of one, whose `update(view, changed)` shows the fields of `view` that
   the app changed, and whose `remove()` ends what it started. Both can be left out. `view` holds
   the view's fields, and `view.set(name, value)` changes one, a JS_TWO_WAY one only.
   `view.emit(name, value)` emits a signal of the view, a JS_EVENT one only, at each call.
   `view.is_dark` tells whether the page shows its dark theme. `view.views` holds an element for
   each view of ComposeUI that the view holds, by field: the script puts it where it wants.

   The element that the script draws in stays as long as the view's own does. The hidden ones
   beside it hold the fields' values: an answer swaps those that changed.

   The script of a table's cell (see `WebCell`) exports `mount(element, cell)`, whose `cell` holds
   the cell's `value` and `text`, and `is_dark`. The cell's text shows until the script draws, and
   again if it fails.
   In a column that isn't editable, a new value or another theme makes a new drawing: there is no
   `update`. In an editable one, `cell.set(value)` changes the value, `cell.is_editable` tells
   whether the user can, and the drawing stays on its record: `update(cell, changed)` shows what
   the app changed. Without an `update`, that makes a new drawing.

   A web renderer of a package writes its own HTML, and names the files that it needs
   (`WebFiles`): the page only runs them, once, and shows a message in the place of the HTML when
   its scripts don't load. */
(function () {
  /**
   * @typedef {{update?: (view: WidgetView, changed: Set<string>) => unknown,
   *   remove?: () => void}} Drawn what `mount` returns
   * @typedef {Record<string, unknown> & {is_enabled: boolean, is_dark: boolean,
   *   views: Record<string, HTMLElement>, is_invalid?: boolean, set: (name: string, value: unknown) => void,
   *   emit: (name: string, value?: unknown) => void}} WidgetView
   * @typedef {{root: HTMLElement, element: HTMLElement, view: WidgetView, drawn: Drawn,
   *   state: "loading" | "shown" | "failed" | "removed",
   *   parts: Map<string, Element>, changed: Set<string>, store: HTMLElement | null,
   *   marks: Map<HTMLElement, Comment>}} Widget
   *   `loading`: until `mount` is over; `parts`: the hidden elements read, by field;
   *   `changed`: the fields that `update` has yet to show; `store`: holds the views that the
   *   script shows nowhere; `marks`: where to put back each of those that it took out of the page
   * @typedef {{value: unknown, text: string, is_dark: boolean, is_editable: boolean,
   *   set: (value: unknown) => void}} CellView
   * @typedef {{update?: (cell: CellView, changed: Set<string>) => unknown,
   *   remove?: () => void}} DrawnCell what a cell's `mount` returns
   * @typedef {{element: HTMLElement, place: HTMLElement | null, drawn: DrawnCell, key: string,
   *   view: CellView, className: string, changed: Set<string>,
   *   state: "loading" | "shown" | "failed" | "removed"}} Cell
   *   `loading`: until `mount` is over; `place`: what the script draws in, once loaded;
   *   `className`: the element's, without the drawing; `changed`: what the drawing has yet to
   *   show, in an editable column
   * @typedef {{mount: (element: HTMLElement, cell: CellView) => unknown}} CellModule
   */
  /** @type {Map<HTMLElement, Widget>} by the element that the script draws in */
  var widgets = new Map();
  /** @type {Map<HTMLElement, Cell>} by the element that holds the cell's text */
  var cells = new Map();
  /** @type {Map<string, Promise<CellModule>>} by address: one import for a column's cells */
  var cellModules = new Map();
  /** @type {Map<string, Promise<void>>} by address */
  var stylesheets = new Map();
  var darkPreference = window.matchMedia("(prefers-color-scheme: dark)");
  /* the theme picked in the Theme menu, else the browser's (`applyTheme` of `page.js`) */
  /** @returns {boolean} */
  function isPageDark() {
    var theme = document.documentElement.dataset.theme;
    return theme === undefined ? darkPreference.matches : theme === "composeui-dark";
  }
  var isDark = isPageDark();
  var FILES = "/_composeui/widget-files/";
  /* a page's markup names the files to run: only those that the app's code gave */
  /** @param {string} url @returns {string} */
  function checkedUrl(url) {
    if (!new URL(url, location.origin).href.startsWith(location.origin + FILES)) {
      throw new Error(url + " isn't a file of a widget");
    }
    return url;
  }
  /* the pauses before a file that didn't load is asked again: a short cut of the network
     doesn't take the widget away until the page is loaded again */
  var RETRY_PAUSES_MS = [500, 1000, 2000];
  /** @type {Map<string, number>} how many times each file didn't load, by address */
  var loadFailures = new Map();
  /** @type {WeakSet<object>} the errors that a script itself threw as it ran */
  var ownErrors = new WeakSet();
  /* a `TypeError` can be the script's own, which must not run again: a module that ran gives the
     same error each time, and a file that didn't come a new one */
  /** @param {string} address @returns {Promise<any>} */
  function importScript(address) {
    return import(address).catch(function (error) {
      return import(address).catch(function (again) {
        if (again === error && error instanceof Object) ownErrors.add(error);
        throw error;
      });
    });
  }
  /**
   * @template T
   * @param {string} url @param {(address: string) => Promise<T>} load @param {number} [failures]
   * @returns {Promise<T>}
   */
  function loadRetrying(url, load, failures) {
    var count = failures || 0;
    /* a module whose import failed stays failed at its address: another one asks again, also for
       a widget that shows later */
    var failed = loadFailures.get(url) || 0;
    var address = failed === 0 ? url : url + "?retry=" + failed;
    return load(address).catch(function (error) {
      /* `import` gives a `TypeError` for a file that didn't come: another error is the
         script's own, which comes again */
      if (!(error instanceof TypeError) || ownErrors.has(error)) throw error;
      loadFailures.set(url, failed + 1);
      if (count === RETRY_PAUSES_MS.length) throw error;
      return new Promise(function (resolve) {
        window.setTimeout(resolve, RETRY_PAUSES_MS[count]);
      }).then(function () { return loadRetrying(url, load, count + 1); });
    });
  }
  /** @param {string} url @returns {Promise<void>} once loaded, or once it failed */
  function loadStylesheet(url) {
    var loading = stylesheets.get(url);
    if (loading === undefined) {
      loading = loadRetrying(url, linkStylesheet).catch(function () {
        stylesheets.delete(url);  // the browser's console says it: the next widget asks again
      });
      stylesheets.set(url, loading);
    }
    return loading;
  }
  /** @param {string} address @returns {Promise<void>} */
  function linkStylesheet(address) {
    return new Promise(function (resolve, reject) {
      var link = document.createElement("link");
      link.rel = "stylesheet";
      link.href = address;
      link.onload = function () { resolve(); };
      link.onerror = function () {
        link.remove();
        reject(new TypeError(address + " didn't load"));
      };
      document.head.append(link);
    });
  }
  /** @type {Map<string, "loading" | "loaded">} by the files that a renderer names together */
  var pageFiles = new Map();
  /** @type {WeakSet<HTMLElement>} the elements whose files didn't load, or are refused */
  var withoutFiles = new WeakSet();
  /** @type {WeakSet<HTMLElement>} the elements shown since their files loaded */
  var withFiles = new WeakSet();
  function syncPageFiles() {
    document.querySelectorAll("[data-page-files]").forEach(function (found) {
      var element = /** @type {HTMLElement} */ (found);
      var files = /** @type {string} */ (element.dataset.pageFiles);
      if (files === "") withoutFiles.add(element);  // the app doesn't agree to what they need
      if (withoutFiles.has(element)) {
        showMessage(element);
      } else if (!pageFiles.has(files)) {
        loadPageFiles(files);
      } else if (pageFiles.get(files) === "loaded" && !withFiles.has(element)) {
        withFiles.add(element);
        loadStylesheets(JSON.parse(files));  // one that didn't load is asked again
      }
    });
  }
  /** @param {{stylesheets: string[]}} named @returns {Promise<unknown>} */
  function loadStylesheets(named) {
    return Promise.all(named.stylesheets.map(checkedUrl).map(loadStylesheet));
  }
  /** @param {string} files */
  function loadPageFiles(files) {
    pageFiles.set(files, "loading");
    /** @type {{scripts: string[], stylesheets: string[]}} */
    var named = JSON.parse(files);
    Promise.resolve().then(function () {
      return loadStylesheets(named);
    }).then(function () {
      /* before the scripts: they draw in the elements as they load, and can measure them */
      elementsOf(files).forEach(hideMessage);
      /* one after the other: a script can use what the one before defines */
      return named.scripts.map(checkedUrl).reduce(function (before, url) {
        return before.then(function () {
          return loadRetrying(url, importScript);
        });
      }, /** @type {Promise<unknown>} */ (Promise.resolve()));
    }).then(function () {
      pageFiles.set(files, "loaded");
      elementsOf(files).forEach(function (element) { withFiles.add(element); });
    }, function (error) {
      console.error("The files " + files + " failed:", error);
      pageFiles.delete(files);  // the next element that needs them asks again
      elementsOf(files).forEach(function (element) {
        withoutFiles.add(element);
        showMessage(element);
      });
    });
  }
  /** @param {string} files @returns {HTMLElement[]} */
  function elementsOf(files) {
    return Array.from(document.querySelectorAll("[data-page-files]")).map(function (element) {
      return /** @type {HTMLElement} */ (element);
    }).filter(function (element) { return element.dataset.pageFiles === files; });
  }
  /* rather than HTML that nothing draws or listens to. Again at each change of the page: an
     answer can have swapped a part of the element */
  /** @param {HTMLElement} element */
  function showMessage(element) {
    Array.from(element.children).forEach(function (child) {
      if (child.matches("[data-files-alert], [hidden]")) return;
      child.setAttribute("hidden", "");
      child.setAttribute("data-hidden-without-files", "");
    });
    if (element.querySelector(":scope > [data-files-alert]") !== null) return;
    var alert = document.createElement("div");
    alert.role = "alert";
    alert.className = "alert alert-error alert-soft";
    alert.dataset.filesAlert = "";
    alert.textContent = /** @type {string} */ (element.dataset.pageFilesMessage);
    element.append(alert);
  }
  /** @param {HTMLElement} element */
  function hideMessage(element) {
    if (!withoutFiles.delete(element)) return;
    element.querySelectorAll(":scope > [data-files-alert]").forEach(function (alert) {
      alert.remove();
    });
    element.querySelectorAll(":scope > [data-hidden-without-files]").forEach(function (child) {
      child.removeAttribute("hidden");
      child.removeAttribute("data-hidden-without-files");
    });
  }
  /** @param {Widget} widget @param {string} name @param {unknown} value */
  function take(widget, name, value) {
    if (JSON.stringify(value) === JSON.stringify(widget.view[name])) return;
    widget.view[name] = value;
    widget.changed.add(name);
  }
  /* reads the hidden elements that an answer swapped since */
  /** @param {Widget} widget */
  function read(widget) {
    widget.root.querySelectorAll(":scope > [data-field]").forEach(function (part) {
      var data = /** @type {HTMLElement} */ (part).dataset;
      var name = /** @type {string} */ (data.field);
      var last = /** @type {HTMLElement | undefined} */ (widget.parts.get(name));
      if (last === part) return;
      widget.parts.set(name, part);
      /* a value that the page set after this answer's request left stays in the field
         (`typedTexts` of `page.js`) */
      if (part instanceof HTMLInputElement) take(widget, name, JSON.parse(part.value));
      else if (last === undefined || last.dataset.value !== data.value) {
        widget.view[name] = JSON.parse(/** @type {string} */ (data.value));
        widget.changed.add(name);
      }
    });
    var state = /** @type {HTMLElement} */ (widget.root.querySelector(":scope > [data-enabled]"));
    if (widget.parts.get("") === state) return;
    widget.parts.set("", state);
    widget.root.hidden = state.dataset.hidden === "true";
    widget.root.title = state.dataset.title || "";
    take(widget, "is_enabled", state.dataset.enabled === "true");
    if (state.dataset.invalid === undefined) return;
    /* a form row: the root stays, so its label or its help can come and go beside it */
    take(widget, "is_invalid", state.dataset.invalid === "true");
    widget.root.setAttribute("aria-describedby", state.dataset.descriptions || "");
    if (state.dataset.label) widget.root.setAttribute("aria-labelledby", state.dataset.label);
    else widget.root.removeAttribute("aria-labelledby");
  }
  /** @param {Widget} widget @param {unknown} error */
  function fail(widget, error) {
    console.error("The widget " + widget.element.dataset.script + " failed:", error);
    if (widget.state === "removed") storeViews(widget);  // as after a late `mount`
    if (widget.state === "removed" || widget.state === "failed") return;
    widget.state = "failed";
    end(widget);
    storeViews(widget);
    /* also those that the script hid, such as in its other tabs */
    Object.values(widget.view.views).forEach(function (place) { place.hidden = false; });
    if (widget.store !== null) widget.store.hidden = false;  // the user goes on with them
    /* rather than a widget that no longer shows the app's values */
    widget.element.replaceChildren();
    widget.element.setAttribute("aria-busy", "false");
    /** @type {HTMLElement} */ (widget.root.querySelector(":scope > [role=alert]")).hidden = false;
  }
  /** @param {Widget | Cell} widget */
  function end(widget) {
    try {
      if (widget.drawn.remove) widget.drawn.remove();
    } catch (error) {
      console.error("The widget " + widget.element.dataset.script + " failed to end:", error);
    }
  }
  /* the views of the widget, in the order of the fields. Also one that the script put elsewhere in
     the page: the next answer can bring another of the same id */
  /** @param {Widget} widget */
  function storeViews(widget) {
    widget.marks.clear();
    if (widget.store !== null) widget.store.append(...Object.values(widget.view.views));
  }
  /* an answer changes a view by its id, so each view stays in the page: one in an element that the
     script took out, such as the card of a closed tab, waits in the store. A mark keeps its
     place, and it goes back once the element does */
  function keepViews() {
    widgets.forEach(function (widget) {
      if (widget.store === null || widget.state === "failed" || !widget.root.isConnected) return;
      var store = widget.store;
      Object.values(widget.view.views).forEach(function (place) {
        var mark = widget.marks.get(place);
        if (!document.contains(place)) {  // an answer finds nothing in a shadow root either
          mark = document.createComment(" a view ");
          widget.marks.set(place, mark);
          place.replaceWith(mark);
          store.append(place);
        } else if (mark !== undefined && document.contains(mark) && place.parentNode === store) {
          /* not one that the script put elsewhere meanwhile */
          mark.replaceWith(place);
          widget.marks.delete(place);
        }
      });
    });
  }
  /* once, after `mount`: not for a view in a card that the script keeps out of the page, which has
     a mark or no place in the store yet. A shadow root is connected, but isn't in the document */
  /** @param {Widget} widget */
  function warnOfViewsLeft(widget) {
    Object.entries(widget.view.views).forEach(function (entry) {
      /* a mark can remain where the script put the view first */
      if (document.contains(entry[1]) && entry[1].parentNode !== widget.store) return;
      var at = widget.marks.get(entry[1]) || entry[1];
      var isInShadow = at.isConnected && !document.contains(at);
      if (at.parentNode !== widget.store && !isInShadow) return;
      console.warn("The widget " + widget.element.dataset.script + " doesn't show view.views."
        + entry[0] + ": it stays hidden until the script puts it in the page, outside a shadow root");
    });
  }
  /* the place of a view that the app hides is hidden too: a stylesheet can hide what the script
     drew around it. Not with `hidden`, which the script can use, such as for its tabs. The place
     can be outside the widget's root, hidden with it */
  /** @param {Element} drawn @returns {boolean} */
  function isShown(drawn) {
    if (drawn.hasAttribute("hidden")) return false;
    return drawn.getAttribute("data-cui") !== "row" || Array.from(drawn.children).some(isShown);
  }
  /** @param {Widget} widget */
  function hidePlaces(widget) {
    Object.values(widget.view.views).forEach(function (place) {
      var isHidden = widget.root.hidden === true || !Array.from(place.children).some(isShown);
      place.toggleAttribute("data-cui-view-hidden", isHidden);
    });
  }
  /** @param {Widget} widget */
  function update(widget) {
    if (widget.state !== "shown" || widget.changed.size === 0) return;
    var changed = widget.changed;
    widget.changed = new Set();
    if (!widget.drawn.update) return;
    try {
      Promise.resolve(widget.drawn.update(widget.view, changed)).catch(function (error) {
        fail(widget, error);
      });
    } catch (error) {
      fail(widget, error);
    }
  }
  /** @param {Widget} widget @param {string} name @param {unknown} value */
  function set(widget, name, value) {
    var field = widget.parts.get(name);
    if (!(field instanceof HTMLInputElement)) {
      throw new Error(name + " isn't a JS_TWO_WAY field of the view");
    }
    var text = JSON.stringify(value);
    if (text === undefined) throw new Error("the value of " + name + " isn't JSON");
    if (widget.state === "failed" || widget.state === "removed") return;
    if (text === JSON.stringify(widget.view[name])) return;
    if (field.disabled) {
      /* the server would refuse it: the widget goes back to the view's value */
      widget.changed.add(name);
      queueMicrotask(function () { update(widget); });
      return;
    }
    widget.view[name] = JSON.parse(text);
    field.value = text;
    window.ComposeUI.dispatch(field, "input");
  }
  /* a post of its own for each, also for the same value again: a click isn't a value to keep */
  /** @param {Widget} widget @param {string} name @param {unknown} value */
  function emit(widget, name, value) {
    /** @type {string[]} */
    var events = JSON.parse(widget.element.dataset.events || "[]");
    if (events.indexOf(name) < 0) throw new Error(name + " isn't a JS_EVENT signal of the view");
    /** @type {Record<string, string>} */
    var values = {event: "emit", signal: name};
    if (value !== undefined) {
      values.value = JSON.stringify(value);
      if (values.value === undefined) throw new Error("the value of " + name + " isn't JSON");
    }
    if (widget.state === "failed" || widget.state === "removed") return;
    var state = /** @type {HTMLElement} */ (widget.parts.get(""));
    if (state.dataset.takesEvents !== "true") return;  // the server would refuse it
    htmx.ajax("post", "/_composeui/widget/" + widget.root.id,
      {source: widget.root, values: values, swap: "none"}).catch(function () {});  // htmx says it
  }
  /** @param {HTMLElement} element @returns {Widget} */
  function start(element) {
    var root = /** @type {HTMLElement} */ (element.parentElement);
    /** @type {HTMLElement | null} */
    var store = root.querySelector(":scope > [data-cui-views]");
    /** @type {Record<string, HTMLElement>} */
    var views = {};
    Array.from(store === null ? [] : store.children).forEach(function (child) {
      var place = /** @type {HTMLElement} */ (child);
      views[/** @type {string} */ (place.dataset.cuiView)] = place;
    });
    /** @type {Widget} */
    var widget = {
      root: root, element: element, drawn: {}, store: store, marks: new Map(),
      state: "loading", parts: new Map(), changed: new Set(),
      view: {
        is_enabled: true, is_dark: isDark, views: Object.freeze(views),
        set: function (name, value) { set(widget, name, value); },
        emit: function (name, value) { emit(widget, name, value); }
      }
    };
    if (element.dataset.script === undefined) {
      /* the app doesn't agree to what the script needs: the server's message shows */
      widget.state = "failed";
      return widget;
    }
    /** @type {string[]} */
    var styles = JSON.parse(/** @type {string} */ (element.dataset.stylesheets));
    Promise.resolve().then(function () {
      return Promise.all(styles.map(checkedUrl).map(loadStylesheet));
    }).then(function () {
      var url = checkedUrl(/** @type {string} */ (element.dataset.script));
      return loadRetrying(url, importScript);
    }).then(function (module) {
      if (widget.state === "removed") return {};
      /* `mount` draws them all: `update` gets those that change from now on */
      widget.changed.clear();
      return module.mount(element, widget.view);
    }).then(function (/** @type {Drawn | undefined} */ drawn) {
      widget.drawn = drawn || {};
      if (widget.state === "removed") {
        end(widget);
        storeViews(widget);  // those that `mount` put elsewhere in the page since
        return;
      }
      widget.state = "shown";
      element.setAttribute("aria-busy", "false");
      warnOfViewsLeft(widget);
      update(widget);
    }).catch(function (error) { fail(widget, error); });
    return widget;
  }
  /** @param {HTMLElement} element @returns {Promise<CellModule>} */
  function loadCellModule(element) {
    var url = checkedUrl(/** @type {string} */ (element.dataset.script));
    var loading = cellModules.get(url);
    if (loading === undefined) {
      /** @type {string[]} */
      var styles = JSON.parse(/** @type {string} */ (element.dataset.stylesheets));
      loading = Promise.all(styles.map(checkedUrl).map(loadStylesheet)).then(function () {
        return loadRetrying(url, importScript);
      });
      cellModules.set(url, loading);
      loading.catch(function () { cellModules.delete(url); });  // the next cells ask again
    }
    return loading;
  }
  /** @param {HTMLElement} element @returns {HTMLInputElement | null} the field of a cell that
      its script edits: it holds the value and posts it */
  function cellField(element) {
    var id = element.dataset.setField;
    return id === undefined ? null
      : /** @type {HTMLInputElement | null} */ (document.getElementById(id));
  }
  /** @param {HTMLElement} element @returns {string} the cell's value, in JSON */
  function cellValue(element) {
    var field = cellField(element);
    return field === null ? /** @type {string} */ (element.dataset.value) : field.value;
  }
  /** @param {HTMLElement} element @returns {Cell} */
  function startCell(element) {
    var field = cellField(element);
    /** @type {Cell} */
    var cell = {
      element: element, place: null, drawn: {}, state: "loading", key: cellKey(element),
      className: element.className, changed: new Set(),
      view: {
        value: JSON.parse(cellValue(element)),
        text: /** @type {string} */ (element.textContent), is_dark: isDark,
        is_editable: field !== null && !field.disabled,
        set: function (value) { setCell(cell, value); }
      }
    };
    Promise.resolve().then(function () {
      return loadCellModule(element);
    }).then(function (module) {
      if (cell.state === "removed") return {};
      cell.place = document.createElement("div");
      showPlace(cell);
      cell.changed.clear();
      return module.mount(cell.place, cell.view);
    }).then(function (drawn) {
      cell.drawn = /** @type {DrawnCell | undefined} */ (drawn) || {};
      if (cell.state === "removed") {
        end(cell);
        return;
      }
      cell.state = "shown";
      updateCell(cell);
    }).catch(function (error) { failCell(cell, error); });
    return cell;
  }
  /** @param {Cell} cell @param {unknown} error */
  function failCell(cell, error) {
    console.error("The cell " + cell.element.dataset.script + " failed:", error);
    if (cell.state === "removed" || cell.state === "failed") return;
    end(cell);
    cell.state = "failed";
    showText(cell);
    /* no script takes them any more: the clicks and the keys are the row's again */
    var own = cell.element.closest("[data-own-events]");
    if (own !== null) own.removeAttribute("data-own-events");
  }
  /** @param {Cell} cell */
  function showText(cell) {
    cell.element.className = cell.className;
    cell.element.textContent = cell.view.text;
  }
  /** @param {Cell} cell */
  function updateCell(cell) {
    if (cell.state !== "shown" || cell.changed.size === 0) return;
    var changed = cell.changed;
    cell.changed = new Set();
    if (!cell.drawn.update) {
      drawAgain(cell);
      return;
    }
    try {
      Promise.resolve(cell.drawn.update(cell.view, changed)).catch(function (error) {
        failCell(cell, error);
      });
    } catch (error) {
      failCell(cell, error);
    }
  }
  /** @param {Cell} cell */
  function drawAgain(cell) {
    removeCell(cell);
    showText(cell);
    cells.set(cell.element, startCell(cell.element));
  }
  /** @param {Cell} cell @param {unknown} value */
  function setCell(cell, value) {
    if (cell.element.dataset.setField === undefined) throw new Error("the column isn't editable");
    var text = JSON.stringify(value);
    if (text === undefined) throw new Error("the value of the cell isn't JSON");
    if (cell.state === "failed" || cell.state === "removed") return;
    var field = cellField(cell.element);
    if (field === null || text === JSON.stringify(cell.view.value)) return;
    if (field.disabled) {
      /* the server would refuse it: the cell goes back to the record's value */
      cell.changed.add("value");
      queueMicrotask(function () { updateCell(cell); });
      return;
    }
    cell.view.value = JSON.parse(text);
    field.value = text;
    window.ComposeUI.dispatch(field, "input");
  }
  /** @param {HTMLElement} element @returns {string} what tells the drawing to keep for the cell:
      its record in an editable column, else what the script draws it from */
  function cellKey(element) {
    var data = element.dataset;
    if (data.setField !== undefined) return JSON.stringify([data.script, data.setField]);
    return JSON.stringify([data.script, data.value, element.textContent]);
  }
  /* the cell that an answer drew again takes the drawing of the one before */
  /** @param {Cell} cell @param {HTMLElement} element */
  function moveCell(cell, element) {
    cell.element = element;
    cells.set(element, cell);
    var field = cellField(element);
    if (field !== null) {
      var view = cell.view;
      view.text = /** @type {string} */ (element.textContent);
      /* the user's own value, also one that this answer doesn't know yet, is there already:
         the field keeps it (`typedTexts` of `page.js`) */
      if (JSON.stringify(JSON.parse(field.value)) !== JSON.stringify(view.value)) {
        view.value = JSON.parse(field.value);
        cell.changed.add("value");
      }
      if (view.is_editable === field.disabled) {
        view.is_editable = !field.disabled;
        cell.changed.add("is_editable");
      }
    }
    showPlace(cell);
    updateCell(cell);
  }
  /** @param {Cell} cell */
  function showPlace(cell) {
    if (cell.place === null) return;
    cell.element.className = "";  // its text's: a drawing isn't cut at the width of a text
    cell.element.replaceChildren(cell.place);
  }
  /* what has the focus in a cell loses it as the drawing goes to its new cell */
  /** @type {HTMLElement | null} */
  var focused = null;
  document.addEventListener("htmx:oobBeforeSwap", function (event) {
    var active = document.activeElement;
    if (event.defaultPrevented || !(active instanceof HTMLElement)) return;
    if (active.closest("[data-web-cell]") !== null && event.detail.target.contains(active)) {
      focused = active;
    }
  });
  /* a click on a row draws the table again: a cell that shows the same thing keeps its drawing,
     so that the table doesn't blink */
  function syncCells() {
    /** @type {Map<string, Cell[]>} */
    var left = new Map();
    cells.forEach(function (cell, element) {
      if (element.isConnected) return;
      cells.delete(element);
      if (cell.state === "failed") return;
      var same = left.get(cell.key);
      if (same === undefined) left.set(cell.key, [cell]);
      else same.push(cell);
    });
    document.querySelectorAll("[data-web-cell]").forEach(function (found) {
      var element = /** @type {HTMLElement} */ (found);
      if (cells.has(element)) return;
      var kept = left.size === 0 ? undefined : (left.get(cellKey(element)) || []).pop();
      if (kept === undefined) {
        cells.set(element, startCell(element));
        return;
      }
      moveCell(kept, element);
    });
    if (focused !== null && focused.isConnected && document.activeElement === document.body) {
      focused.focus({preventScroll: true});
    }
    focused = null;
    left.forEach(function (same) {
      same.forEach(removeCell);
    });
  }
  /** @param {Cell} cell */
  function removeCell(cell) {
    cell.state = "removed";
    end(cell);
    cell.drawn = {};
  }
  /* the page went from light to dark, or back */
  function followTheme() {
    if (isPageDark() === isDark) return;
    isDark = !isDark;
    widgets.forEach(function (widget) {
      take(widget, "is_dark", isDark);
      update(widget);
    });
    cells.forEach(function (cell) {
      cell.view.is_dark = isDark;
      /* one whose script still loads draws in the new theme */
      if (cell.state === "failed" || cell.place === null) return;
      if (cellField(cell.element) === null) {
        drawAgain(cell);
        return;
      }
      cell.changed.add("is_dark");
      updateCell(cell);
    });
  }
  darkPreference.addEventListener("change", followTheme);
  function sync() {
    syncPageFiles();
    syncCells();
    widgets.forEach(function (widget, element) {
      if (element.isConnected) return;
      widgets.delete(element);
      var wasShown = widget.state === "shown";
      widget.state = "removed";
      if (wasShown) end(widget);
      storeViews(widget);
    });
    document.querySelectorAll("[data-web-widget]").forEach(function (found) {
      var element = /** @type {HTMLElement} */ (found);
      if (!widgets.has(element)) widgets.set(element, start(element));
    });
    widgets.forEach(function (widget) {
      read(widget);
      update(widget);
    });
    widgets.forEach(hidePlaces);  // once each widget, also one in another, has read its state
  }
  /* why the server refused a value: only its script's author can act on it */
  document.addEventListener("htmx:responseError", function (event) {
    var detail = /** @type {CustomEvent<{elt: Element, xhr: XMLHttpRequest}>} */ (event).detail;
    /* the widget that emitted, the field, or the copy of it that posted (`postTypedCopy` of
       `page.js`) */
    var id = /** @type {HTMLElement} */ (detail.elt).dataset.typedCopy || detail.elt.id;
    var field = document.getElementById(id);
    if (field === null) return;
    var isEmitted = field.querySelector(":scope > [data-web-widget]") !== null;
    if (isEmitted || field.matches("[data-web-widget] ~ [data-field], [data-own-events] > *")) {
      console.error(detail.xhr.responseText);
    }
  });
  window.ComposeUI.widgets = {sync: sync, followTheme: followTheme, keepViews: keepViews};
})();
