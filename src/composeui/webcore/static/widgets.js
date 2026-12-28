/* the widgets that a script of the app or of a package draws (see `WebWidgetRenderer`). The page
   loads this script once it shows the first one, then calls `sync` at each change of the page.

   A script is a module that exports `mount(element, view)`: it draws in `element`, and returns
   an object, or a promise of one, whose `update(view, changed)` shows the fields of `view` that
   the app changed, and whose `remove()` ends what it started. Both can be left out. `view` holds
   the view's fields, and `view.set(name, value)` changes one, a JS_TWO_WAY one only.

   The element that the script draws in stays as long as the view's own does. The hidden ones
   beside it hold the fields' values: an answer swaps those that changed. */
(function () {
  /**
   * @typedef {{update?: (view: WidgetView, changed: Set<string>) => unknown,
   *   remove?: () => void}} Drawn what `mount` returns
   * @typedef {Record<string, unknown> & {is_enabled: boolean, is_invalid?: boolean,
   *   set: (name: string, value: unknown) => void}} WidgetView
   * @typedef {{root: HTMLElement, element: HTMLElement, view: WidgetView, drawn: Drawn,
   *   state: "loading" | "shown" | "failed" | "removed",
   *   parts: Map<string, Element>, changed: Set<string>}} Widget
   *   `loading`: until `mount` is over; `parts`: the hidden elements read, by field;
   *   `changed`: the fields that `update` has yet to show
   */
  /** @type {Map<HTMLElement, Widget>} by the element that the script draws in */
  var widgets = new Map();
  /** @type {Map<string, Promise<void>>} by address */
  var stylesheets = new Map();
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
  /**
   * @template T
   * @param {string} url @param {(address: string) => Promise<T>} load @param {number} [failures]
   * @returns {Promise<T>}
   */
  function loadRetrying(url, load, failures) {
    var count = failures || 0;
    // a module whose import failed stays failed at its address: another one asks again
    var address = count === 0 ? url : url + "?retry=" + count;
    return load(address).catch(function (error) {
      /* `import` gives a `TypeError` for a file that didn't come: another error is the
         script's own, which comes again */
      if (count === RETRY_PAUSES_MS.length || !(error instanceof TypeError)) throw error;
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
    if (widget.state === "removed" || widget.state === "failed") return;
    widget.state = "failed";
    end(widget);
    /* rather than a widget that no longer shows the app's values */
    widget.element.replaceChildren();
    widget.element.setAttribute("aria-busy", "false");
    /** @type {HTMLElement} */ (widget.root.querySelector(":scope > [role=alert]")).hidden = false;
  }
  /** @param {Widget} widget */
  function end(widget) {
    try {
      if (widget.drawn.remove) widget.drawn.remove();
    } catch (error) {
      console.error("The widget " + widget.element.dataset.script + " failed to end:", error);
    }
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
  /** @param {HTMLElement} element @returns {Widget} */
  function start(element) {
    /** @type {Widget} */
    var widget = {
      root: /** @type {HTMLElement} */ (element.parentElement), element: element, drawn: {},
      state: "loading", parts: new Map(), changed: new Set(),
      view: {is_enabled: true, set: function (name, value) { set(widget, name, value); }}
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
      return loadRetrying(url, function (address) { return import(address); });
    }).then(function (module) {
      if (widget.state === "removed") return {};
      /* `mount` draws them all: `update` gets those that change from now on */
      widget.changed.clear();
      return module.mount(element, widget.view);
    }).then(function (/** @type {Drawn | undefined} */ drawn) {
      widget.drawn = drawn || {};
      if (widget.state === "removed") {
        end(widget);
        return;
      }
      widget.state = "shown";
      element.setAttribute("aria-busy", "false");
      update(widget);
    }).catch(function (error) { fail(widget, error); });
    return widget;
  }
  function sync() {
    widgets.forEach(function (widget, element) {
      if (element.isConnected) return;
      widgets.delete(element);
      var wasShown = widget.state === "shown";
      widget.state = "removed";
      if (wasShown) end(widget);
    });
    document.querySelectorAll("[data-web-widget]").forEach(function (found) {
      var element = /** @type {HTMLElement} */ (found);
      if (!widgets.has(element)) widgets.set(element, start(element));
    });
    widgets.forEach(function (widget) {
      read(widget);
      update(widget);
    });
  }
  /* why the server refused a value: only its script's author can act on it */
  document.addEventListener("htmx:responseError", function (event) {
    var detail = /** @type {CustomEvent<{elt: Element, xhr: XMLHttpRequest}>} */ (event).detail;
    /* the field, or the copy of it that posted (`postTypedCopy` of `page.js`) */
    var id = /** @type {HTMLElement} */ (detail.elt).dataset.typedCopy || detail.elt.id;
    var field = document.getElementById(id);
    if (field !== null && field.matches("[data-web-widget] ~ [data-field]")) {
      console.error(detail.xhr.responseText);
    }
  });
  window.ComposeUI.widgets = {sync: sync};
})();
