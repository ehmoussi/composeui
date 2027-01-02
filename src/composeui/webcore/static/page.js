/* The page's script (see `page.py`), run in its <head> before the body is parsed.
   Its <script> element carries the addresses of the libraries and of the scripts of the
   charts, the maps and the meshes, which carry their content's hash. `tables.js` runs
   after it. */
(function () {
  var PAGE_SCRIPT = /** @type {HTMLScriptElement} */ (document.currentScript);
  /* the browser's time zone, kept in a cookie that the server builds a session with
     (`webcore/timezone.py`), empty when the browser knows none. At each load: the user can
     travel. `SameSite=Lax`, so that a link from another site finds it. */
  document.cookie = "cui-time-zone=" + (Intl.DateTimeFormat().resolvedOptions().timeZone || "") +
    "; Max-Age=34560000; Path=/; SameSite=Lax";
  /* the page that only asks for it loads the app, and runs nothing else of this script. That
     page again after a reload: the browser refuses the cookie, or the server doesn't get it. It
     then goes on without, rather than reload without end. */
  var withoutTimeZone = PAGE_SCRIPT.dataset.withoutTimeZone;
  if (withoutTimeZone !== undefined) {
    var load = /** @type {PerformanceNavigationTiming | undefined} */ (
      performance.getEntriesByType("navigation")[0]);
    if (load !== undefined && load.type !== "reload") location.reload();
    else location.replace(withoutTimeZone);
    return;
  }
  /* the event that a request gets once its answer shows, or once it failed (`showAnswers`) */
  var ANSWER_SHOWN = "composeui:answer-shown";
  /* the document's event for each part that an answer swaps out of band, before the swap of any
     of them: `preventDefault` refuses the part. And its event once they are all swapped, in
     the same task */
  /** @type {"composeui:before-part"} */
  var BEFORE_PART = "composeui:before-part";
  var PARTS_SWAPPED = "composeui:parts-swapped";
  /* htmx evaluates no code of the markup (`hx-on`, `js:` values, trigger filters), also in a
     page whose policy allows `eval` for an app's own script (`PageNeeds.eval`): a text shown as
     HTML by mistake would run it */
  /** @param {string[]} parts a function's parameters, then its code */
  function NoCode(...parts) {
    console.error("The page runs no code of its markup: " + parts[parts.length - 1]);
    return function () {};
  }
  /** As `NoCode`, for the code whose result htmx waits for, such as a `js:` value.
      @param {string[]} parts */
  function NoCodeLater(...parts) {
    NoCode(...parts);
    return function () { return Promise.resolve(); };
  }
  htmx.registerExtension("composeui", {
    /** @param {{initSecurity: Function}} api */
    init: function (api) { api.initSecurity(null, NoCode, NoCodeLater); },
  });
  /* what the page's other scripts share: `dispatch`, `fetch`, `saveFile`, `ANSWER_SHOWN`,
     `BEFORE_PART`, `onceReleased` and `loadScenes` from here, then `charts`, `maps`, `scenes`,
     `meshes` and `widgets`, which their scripts add once loaded */
  window.ComposeUI = {dispatch: dispatch, fetch: fetchOwn, saveFile: saveFile,
    ANSWER_SHOWN: ANSWER_SHOWN, BEFORE_PART: BEFORE_PART, onceReleased: onceReleased,
    loadScenes: loadScenes};
  /* the most bytes of files that the page sends together: no limit without the attribute,
     on a server of one user (`upload_limit`) */
  function maxUpload() {
    var limit = document.body.dataset.maxUpload;
    return limit === undefined ? Infinity : Number(limit);
  }
  /* a file that the page made itself, such as a chart's image, downloaded as `name` */
  /** @param {Blob} blob @param {string} name */
  function saveFile(blob, name) {
    var url = URL.createObjectURL(blob);
    var link = document.createElement("a");
    link.href = url;
    link.download = name;
    document.body.appendChild(link);
    link.click();
    link.remove();
    // once the browser has the file
    setTimeout(function () { URL.revokeObjectURL(url); }, 1000);
  }
  /* a library the page loads only once it needs it. A request that fails is forgotten, so a
     later change of the page asks again, a few times: not at each change of a page offline. */
  var MAX_LIBRARY_FAILURES = 5;
  /** @typedef {{isLoading: boolean, failures: number}} Loader */
  /** @returns {Loader} */
  function newLoader() {
    return {isLoading: false, failures: 0};
  }
  /**
   * @param {Loader} loader @param {string} url @param {(() => void) | null} onload
   * @param {string} [type] @param {() => void} [onfailure]
   */
  function loadLibrary(loader, url, onload, type, onfailure) {
    if (loader.isLoading || loader.failures >= MAX_LIBRARY_FAILURES) return;
    loader.isLoading = true;
    var script = document.createElement("script");
    if (type) script.type = type;
    // a module whose import failed stays failed at its address: another one asks again
    script.src = loader.failures === 0
      ? url
      : url + (url.indexOf("?") < 0 ? "?" : "&") + "retry=" + loader.failures;
    if (onload) script.onload = onload;
    script.onerror = function () {
      script.remove();
      loader.isLoading = false;
      loader.failures += 1;
      if (onfailure) onfailure();
    };
    document.head.appendChild(script);
  }
  /* charts (`charts.js`, uPlot), maps (`maps.js`, deck.gl) and meshes (`meshes.js`,
     over `scenes.js`, which draws with three.js): the page loads the library, then its scripts,
     only once it shows the first, from a swap too. One after the other: a failed one loads again
     on a later change of the page, not as the next arrives. Once all are there, each
     change of the page goes to the script, before any check that one is shown: it destroys those
     swapped out. */
  var uPlotLoader = newLoader();
  var chartsLoader = newLoader();
  function syncCharts() {
    var charts = window.ComposeUI.charts;
    if (charts !== undefined && typeof uPlot !== "undefined") {
      charts.sync();
    } else if (document.querySelector("[data-chart]") !== null) {
      if (typeof uPlot === "undefined") {
        loadLibrary(uPlotLoader, /** @type {string} */ (PAGE_SCRIPT.dataset.uplot), syncCharts);
      } else {
        loadLibrary(chartsLoader, /** @type {string} */ (PAGE_SCRIPT.dataset.charts), syncCharts);
      }
    }
  }
  var deckLoader = newLoader();
  var mapsLoader = newLoader();
  function syncMaps() {
    var maps = window.ComposeUI.maps;
    if (maps !== undefined && typeof deck !== "undefined") {
      maps.sync();
    } else if (document.querySelector("[data-map]") !== null) {
      if (typeof deck === "undefined") {
        loadLibrary(deckLoader, /** @type {string} */ (PAGE_SCRIPT.dataset.deckgl), syncMaps);
      } else {
        loadLibrary(mapsLoader, /** @type {string} */ (PAGE_SCRIPT.dataset.maps), syncMaps);
      }
    }
  }
  var threeLoader = newLoader();
  var scenesLoader = newLoader();
  /** @type {Promise<Scenes> | null} the load under way or done; null before, and once it failed */
  var scenesLoad = null;
  /* the 3D scenes (`scenes.js`), for `meshes.js` and for the script of a package: one load for
     all that ask. A failed one is refused to them, and the next call asks again */
  /** @returns {Promise<Scenes>} */
  function loadScenes() {
    if (scenesLoad === null) {
      scenesLoad = loadPart(
        threeLoader, PAGE_SCRIPT.dataset.three, function () { return typeof THREE !== "undefined"; }
      ).then(function () {
        return loadPart(scenesLoader, PAGE_SCRIPT.dataset.scenes, function () {
          return window.ComposeUI.scenes !== undefined;
        });
      }).then(function () {
        return /** @type {Scenes} */ (window.ComposeUI.scenes);
      });
      scenesLoad.catch(function () { scenesLoad = null; });
    }
    return scenesLoad;
  }
  /* a script of the scenes, unless the page has what it defines: a load before, whose other
     script failed, left it. One that arrives without defining it, such as a cut file, failed */
  /** @param {Loader} loader @param {string | undefined} url @param {() => boolean} isThere
      @returns {Promise<void>} */
  function loadPart(loader, url, isThere) {
    return new Promise(function (resolve, reject) {
      function fail() { reject(new Error("The page could not load its 3D scenes")); }
      if (isThere()) resolve();
      else if (loader.failures >= MAX_LIBRARY_FAILURES) fail();
      else loadLibrary(loader, /** @type {string} */ (url), function () {
        if (isThere()) resolve();
        else {
          loader.isLoading = false;
          loader.failures += 1;
          fail();
        }
      }, undefined, fail);
    });
  }
  var meshesLoader = newLoader();
  function syncMeshes() {
    var meshes = window.ComposeUI.meshes;
    if (meshes !== undefined) {
      meshes.sync();
    } else if (document.querySelector("[data-mesh]") !== null) {
      if (window.ComposeUI.scenes === undefined) {
        // one that fails is asked again at a later change of the page
        loadScenes().then(syncMeshes, function () {});
      } else {
        loadLibrary(meshesLoader, /** @type {string} */ (PAGE_SCRIPT.dataset.meshes), syncMeshes);
      }
    }
  }
  /* the app's own widgets (`widgets.js`), which import their scripts themselves */
  var widgetsLoader = newLoader();
  function syncWidgets() {
    var widgets = window.ComposeUI.widgets;
    if (widgets !== undefined) {
      widgets.sync();
    } else if (document.querySelector("[data-web-widget], [data-web-cell], [data-page-files]") !== null) {
      loadLibrary(widgetsLoader, /** @type {string} */ (PAGE_SCRIPT.dataset.widgets), syncWidgets);
    }
  }
  /* the theme picked in the header's Theme menu: Light or Dark win over the browser's
     light/dark preference and are remembered by this browser; System forgets the choice
     and follows the browser again. Applied here, before the body renders, so a reload
     never flashes the other theme first. */
  var THEMES = ["composeui", "composeui-dark"];
  /** @returns {string} */
  function storedTheme() {
    /** @type {string | null} */
    var theme = null;
    try {
      theme = localStorage.getItem("composeui-theme");
    } catch (error) {}  // storage blocked: follow the browser's preference
    return theme !== null && THEMES.indexOf(theme) >= 0 ? theme : "system";
  }
  /** @param {string} choice */
  function applyTheme(choice) {
    if (choice === "system") delete document.documentElement.dataset.theme;
    else document.documentElement.dataset.theme = choice;
    document.querySelectorAll("[data-theme-option]").forEach(function (element) {
      var option = /** @type {HTMLElement} */ (element);
      option.setAttribute("aria-pressed", String(option.dataset.themeOption === choice));
    });
    // uPlot can't recolor a chart: drawn again
    if (window.ComposeUI.charts !== undefined) window.ComposeUI.charts.redraw();
    if (window.ComposeUI.meshes !== undefined) window.ComposeUI.meshes.repaint();
    if (window.ComposeUI.scenes !== undefined) window.ComposeUI.scenes.followTheme();
    if (window.ComposeUI.widgets !== undefined) window.ComposeUI.widgets.followTheme();
  }
  /** @param {string} choice */
  function setTheme(choice) {
    try {
      if (choice === "system") localStorage.removeItem("composeui-theme");
      else localStorage.setItem("composeui-theme", choice);
    } catch (error) {}
    applyTheme(choice);
  }
  applyTheme(storedTheme());
  document.addEventListener("DOMContentLoaded", function () {
    applyTheme(storedTheme());  // again, now that the menu exists: marks the current choice
  });
  /* a link of the app (`link_attributes`): a plain click shows its page in this tab, through
     the link's htmx post (`cui-follow`), which htmx would else start on any click. A click
     with a key held is the browser's, as a middle click, which fires no click: a new tab or
     window at the link's address. */
  document.addEventListener("click", function (event) {
    var link = /** @type {Element} */ (event.target).closest("a[data-cui-link]");
    if (link === null || event.button !== 0 || event.ctrlKey || event.metaKey ||
        event.shiftKey || event.altKey) {
      return;
    }
    event.preventDefault();
    htmx.trigger(link, "cui-follow");
  });
  /* a key held down repeats, about 30 times a second, and each post leaves at once. So a key that
     acts, such as Enter on a button, acts once, as a Qt button does. In a text of several lines,
     Enter still breaks each line, and in a text's search it still goes to each match. A key that
     changes a value (an arrow on tabs, radio buttons, a splitter's border, a map, or in Firefox a
     closed drop-down list) posts its first change. It posts the last one at its release, or as
     the window loses the focus or the user presses the mouse or another key: so before the click
     that follows. */
  var ACTING_KEYS = ["Enter", "Escape", "F2", "F10", "ContextMenu"];
  var REPEATED_ENTER = "textarea,[data-editor-search],[data-console-search]";
  var isKeyHeld = false;
  /** @type {(() => void) | null} */
  var heldPost = null;
  window.addEventListener("keydown", function (event) {
    if (!event.repeat) release();
    isKeyHeld = event.repeat;
    /* by the physical key where the layout types no Latin letter, as the browser does */
    var letter = event.key > "\u007f" ? event.code.slice(-1) : event.key;
    var isCopy = (event.ctrlKey || event.metaKey) && letter.toLowerCase() === "c";
    if (!event.repeat || event.isComposing) return;
    if (!isCopy && !ACTING_KEYS.includes(event.key)) return;
    if (event.key === "Enter" &&
        /** @type {Element} */ (event.target).matches(REPEATED_ENTER)) return;
    event.preventDefault();
    event.stopImmediatePropagation();
  }, true);
  function release() {
    isKeyHeld = false;
    var post = heldPost;
    heldPost = null;
    if (post !== null) post();
  }
  window.addEventListener("keyup", release, true);
  window.addEventListener("blur", release);
  window.addEventListener("pointerdown", release, true);
  /** Post now, or in place of the last post of the key held, at its release.
      @param {() => void} post */
  function onceReleased(post) {
    heldPost = null;
    if (isKeyHeld) heldPost = post;
    else post();
  }
  document.addEventListener("change", function (event) {
    var choice = /** @type {Element} */ (event.target);
    if (!isKeyHeld || !choice.matches('select,input[type="radio"]')) return;
    event.stopImmediatePropagation();
    onceReleased(function () { choice.dispatchEvent(new Event("change", {bubbles: true})); });
  }, true);
  /* A press of the mouse lasts about 0.1 s. When an answer draws the button, the check box or
     the row pressed again meanwhile, the browser sends no click, as the element pressed is
     gone: the one in its place gets the click, or the second one of a double click. In a
     table or a tree, whose ids are places, only while the place holds the same row
     (`data-version`) or node (its path). A press on a check box's text is one on its box. A
     touch needs none of this: the browser looks for its target at the
     release. */
  /** @type {{element: Element, id: string, holds: string} | null} */
  var pressed = null;
  var BOX = 'input[type="checkbox"]';
  /** Get what tells whether the place of an element still holds the same row or node.
      @param {Element} element */
  function heldBy(element) {
    var body = /** @type {HTMLElement | null} */ (element.closest("tbody"));
    var path = JSON.parse(element.getAttribute("hx-vals") || "{}").path;
    return JSON.stringify([body && body.dataset.version, path]);
  }
  /** Get the element that has the id `id`, or the only check box in it: a box's field has it.
      @param {string} id @param {boolean} isBox */
  function placedAt(id, isBox) {
    var element = document.getElementById(id);
    if (element === null || !isBox || element.matches(BOX)) return element;
    var boxes = element.querySelectorAll(BOX);
    return boxes.length === 1 ? /** @type {HTMLElement} */ (boxes[0]) : null;
  }
  window.addEventListener("mousedown", function (event) {
    pressed = null;
    var element = /** @type {Element} */ (event.target).closest(
      "button[id],tr[id],label:has(" + BOX + ")," + BOX
    );
    if (event.button !== 0 || element === null) return;
    if (element.matches("label")) element = /** @type {Element} */ (element.querySelector(BOX));
    var id = element.closest("[id]")?.id;
    if (id !== undefined) pressed = {element: element, id: id, holds: heldBy(element)};
  }, true);
  window.addEventListener("click", function () { pressed = null; }, true);
  window.addEventListener("mouseup", function (event) {
    var press = pressed;
    if (press === null || event.button !== 0) return;
    var kept = press;
    /* after the browser's own click, if it sends one */
    setTimeout(function () {
      if (pressed !== kept) return;
      pressed = null;
      if (kept.element.isConnected) return;
      var element = placedAt(kept.id, kept.element.matches(BOX));
      var target = document.elementFromPoint(event.clientX, event.clientY);
      if (element === null || element.matches(":disabled") ||
          heldBy(element) !== kept.holds ||
          target === null || !(element.closest("label") || element).contains(target)) return;
      var given = {
        bubbles: true, cancelable: true, detail: event.detail, clientX: event.clientX,
        clientY: event.clientY, ctrlKey: event.ctrlKey, shiftKey: event.shiftKey,
        metaKey: event.metaKey
      };
      target.dispatchEvent(new MouseEvent("click", given));
      if (event.detail === 2) target.dispatchEvent(new MouseEvent("dblclick", given));
    }, 0);
  }, true);
  /* menu shortcuts: Alt+Shift+<key> clicks the item marked with that key. Matched on the
     letter typed, as the page shows it: on an AZERTY keyboard, A is where QWERTY has Q. On the
     physical key (`code`) when no letter from A to Z is typed: a digit's key with Shift, a Cyrillic
     layout, or the Option key on macOS. An action hidden, or in a hidden part, leaves its key
     to the one shown; an item of a closed menu is shown. A file's input is always hidden:
     its label, around it, tells whether the action is. */
  document.addEventListener("keydown", function (event) {
    if (!event.altKey || !event.shiftKey || event.ctrlKey || event.metaKey) return;
    var code = /^[a-z]$/i.test(event.key) ? "Key" + event.key.toUpperCase() : event.code;
    var item = /** @type {HTMLElement | null} */ (
      document.querySelector(
        '[data-shortcut="' + code + '"]:not([hidden] *, [hidden]:not([type="file"]))'
      )
    );
    if (item === null) return;
    event.preventDefault();
    if (!event.repeat) item.click();
  });
  /* keeps each form field's aria-invalid in step with its log: while typing, only the log
     is swapped, never the field. The field is invalid while its log shows an error, or
     a check of its form fails on its row (`data-form-error`). Watches the DOM, so it
     runs after every htmx swap. Reads the fields once: a search of the page for each log
     took 60 ms per swap in a form of 990 fields. */
  function syncInvalidFields() {
    /** @type {Map<string, Element>} */
    var described = new Map();
    document.querySelectorAll("[aria-describedby]").forEach(function (field) {
      (field.getAttribute("aria-describedby") || "").split(/\s+/).forEach(function (id) {
        if (!described.has(id)) described.set(id, field);
      });
    });
    document.querySelectorAll("[data-log]").forEach(function (element) {
      var log = /** @type {HTMLElement} */ (element);
      var field = described.get(log.id);
      if (field === undefined) return;
      var ownError = log.dataset.log === "error" && !log.hidden;
      if (ownError || "formError" in log.dataset) field.setAttribute("aria-invalid", "true");
      else field.removeAttribute("aria-invalid");
    });
  }
  /* opens each dialog the server shows: one swapped in arrives closed, and the browser
     opens a modal `<dialog>` only from a script. Each element opens once: a button closes
     its dialog before the server's answer swaps it closed too. htmx processes it first:
     this runs as the page loads too, maybe before htmx would, and Escape must post its
     `cancel` however soon it comes. */
  function openDialogs() {
    document.querySelectorAll("dialog[data-dialog]:not([hidden]):not([data-opened])").forEach(
      function (element) {
        var dialog = /** @type {HTMLDialogElement} */ (element);
        dialog.dataset.opened = "";
        htmx.process(dialog);
        dialog.showModal();
        placeConnection();
      },
    );
  }
  /* fetches each file the app gives (`#cui-downloads`), once per ticket: the server names a
     ticket in each answer until it's fetched, as an answer can be lost. The link's `download`
     keeps the page if the file is gone: the browser shows a failed download instead.
     A URL's link (`data-open`) opens in a new tab, which redirects to it. The tab starts
     blank, without `opener`: the URL's page can't reach this one. A browser may refuse a
     tab that no click opened, as after a job: the link then shows, for the user to click. */
  /** @type {Set<string | undefined>} */
  var startedDownloads = new Set();
  /** @type {Set<string | undefined>} */
  var refusedTabs = new Set();
  function startDownloads() {
    var marker = document.getElementById("cui-downloads");
    if (!marker || askingTabs) return;
    marker.querySelectorAll("a[data-ticket]").forEach(function (element) {
      var link = /** @type {HTMLAnchorElement} */ (element);
      var ticket = link.dataset.ticket;
      if (!startedDownloads.has(ticket)) {
        startedDownloads.add(ticket);
        if (!("open" in link.dataset)) {
          link.click();
          return;
        }
        var tab = window.open("", "_blank");
        if (tab) {
          tab.opener = null;
          tab.location.href = link.href;
        } else {
          refusedTabs.add(ticket);
        }
      }
      link.hidden = !refusedTabs.has(ticket);
    });
    // a file's link shows nothing: the toast shows only a refused tab's link
    marker.hidden = !marker.querySelector("a[data-open]:not([hidden])");
  }
  /* the browser's notifications of `MainView.notify_system` (see `WebNotificationBarRenderer`):
     a system message whose number is new to the page goes to the system while the tab isn't
     the one in front, also once the bar no longer shows it (an information times out before
     a tab behind polls again), and a new count of asks asks the permission. Both counts
     start at the page's load: a reload shows and asks nothing again. The page reports the
     permission at its load and after an ask: a change in the browser's settings, at the
     next load. */
  /** @type {number | null} */
  var sentSystem = null;
  var seenAsks = 0;
  function notificationBar() {
    return /** @type {HTMLElement | null} */ (
      document.querySelector('[data-cui="notification_bar"]')
    );
  }
  function notificationPermission() {
    if (!("Notification" in window) || !window.isSecureContext) return "unavailable";
    return Notification.permission === "default" ? "ask" : Notification.permission;
  }
  function reportPermission() {
    var bar = notificationBar();
    var permission = notificationPermission();
    if (bar === null || bar.dataset.permission === permission) return;
    bar.dataset.permission = permission; // not twice before the server's answer swaps it
    htmx.ajax("post", "/_composeui/widget/" + bar.id, {
      source: bar,
      swap: "none",
      values: {event: "permission", value: permission},
    });
  }
  function syncNotifications() {
    var bar = notificationBar();
    if (bar === null) return;
    var system = Number(bar.dataset.system);
    var asks = Number(bar.dataset.asks);
    if (sentSystem === null) {
      sentSystem = system;
      seenAsks = asks;
      reportPermission();
      return;
    }
    if (system > sentSystem) {
      sentSystem = system;
      var inFront = document.visibilityState === "visible" && document.hasFocus();
      if (!inFront && notificationPermission() === "granted") {
        try {
          var shown = new Notification(bar.dataset.title || document.title, {
            body: bar.dataset.body || "",
          });
          shown.addEventListener("click", function () {
            window.focus();
            shown.close();
          });
        } catch (error) {
          /* Chrome on Android makes them only from a service worker: the bar shows it */
        }
      }
    }
    if (asks > seenAsks) {
      seenAsks = asks;
      // a browser asks only shortly after a click: this is the answer to the click's post
      if (notificationPermission() === "ask") Notification.requestPermission().then(reportPermission);
    }
  }
  document.addEventListener("click", function (event) {
    var link = /** @type {HTMLElement} */ (event.target).closest("#cui-downloads a[data-open]");
    if (!link) return;
    refusedTabs.delete(/** @type {HTMLAnchorElement} */ (link).dataset.ticket);
    startDownloads(); // the link opens its tab, then leaves
  });

  /* Each request goes through an `XMLHttpRequest`, which htmx takes for its `fetch`
     (`ctx.fetch`, see `showAnswers`): `fetch` doesn't tell how much of a file has left. A post
     leaves at once: htmx sends one request at a time per element, and would drop the third of
     three quick clicks, while the server handles the page's posts in the order they leave
     (`order.py`). htmx keeps the requests that wait on the element that sends, so each post goes
     from an element of its own, unless its element has an `hx-sync`. First, so that the other
     listeners find `ctx.element` and `ctx.xhr`, also those on the element. */
  /* The page's stream (`#cui-push`) isn't one of the page's requests: it goes with `fetch`, which
     alone gives an answer that doesn't end, and none of the listeners below sees it. */
  ["config:request", "before:request", "before:response", "after:request", "finally:request"]
    .forEach(function (name) {
      window.addEventListener("htmx:" + name, function (event) {
        var ctx = /** @type {CustomEvent} */ (event).detail.ctx;
        /* not the event's target, which is the document once the element left the page */
        if (ctx.sourceElement.id !== "cui-push") return;
        event.stopImmediatePropagation();
        if (name === "config:request") nameSession(ctx.request.headers);
        /* htmx has nothing to show of it: `hx-sse` reads the stream, and the page's own asks say
           better what a refusal or a proxy's page does */
        if (name === "before:response") event.preventDefault();
      }, true);
    });
  document.addEventListener("htmx:config:request", function (event) {
    var ctx = event.detail.ctx;
    /* htmx can put another one in `sourceElement`, once a swap took it away */
    ctx.element = /** @type {HTMLElement} */ (ctx.sourceElement);
    ctx.xhr = new XMLHttpRequest();
    /* htmx leaves this to `fetch`'s `same-origin` mode, which an `XMLHttpRequest` lacks */
    if (new URL(ctx.request.action, document.baseURI).origin !== location.origin) {
      console.error("The page sends its requests to its own server only: " + ctx.request.action);
      event.preventDefault();
      return;
    }
    if (ctx.request.method === "POST" && !ctx.element.hasAttribute("hx-sync")) {
      ctx.sourceElement = document.createElement("span");
    }
  }, true);
  /* A post from an element around fields, such as a dialog's or a chart's, sends its own values
     alone. htmx adds all the named fields in it: the texts typed in a dialog that the user
     closes, a password included, and each box of a long table. */
  document.addEventListener("htmx:config:request", function (event) {
    var ctx = event.detail.ctx;
    if (ctx.request.method !== "POST" || ctx.request.form) return;
    if (ctx.element.matches("input, select, textarea, button, [hx-include]")) return;
    var body = /** @type {FormData} */ (ctx.request.body);
    /* a new one: each `delete` reads all the fields, which is slow with thousands of them */
    var own = new FormData();
    Object.keys(Object.assign({}, ctx.vals, ctx.values)).forEach(function (name) {
      body.getAll(name).forEach(function (value) { own.append(name, value); });
    });
    ctx.request.body = own;
  });
  /* At each swap, htmx puts an element after <body> for a moment, which is then no longer the
     last child: Chromium computes again the style of each field of the page, for the rules with
     a `:last-child`. With this one there for good, <body> never is. */
  var pageEnd = document.createElement("div");
  document.addEventListener("DOMContentLoaded", function () {
    pageEnd.hidden = true;
    document.body.after(pageEnd);
  });
  /* what the markup can't say itself: the page's policy (`headers.py`) runs no inline
     handler, and no code htmx would evaluate (`hx-on`, `js:` values, trigger filters: see
     `NoCode`). The values a request posts beside its element's own: */
  document.addEventListener("htmx:config:request", function (event) {
    var ctx = event.detail.ctx;
    var element = /** @type {HTMLInputElement & HTMLDetailsElement} */ (ctx.element);
    var values = /** @type {FormData} */ (ctx.request.body);
    var triggering = /** @type {Event} */ (ctx.sourceEvent);
    if ("postEvent" in element.dataset) {
      values.set("event", triggering.type === "typed" ? "input" : triggering.type);
    }
    if (element.dataset.lostPost !== undefined) values.set("lost", element.dataset.lostPost);
    if ("postPicked" in element.dataset) {
      values.set("picked", /** @type {HTMLInputElement} */ (triggering.target).value);
    }
    if ("postOpen" in element.dataset) values.set("open", String(element.open));
    if ("sidebarToggle" in element.dataset) {
      var sidebar = /** @type {HTMLElement} */ (
        document.getElementById(/** @type {string} */ (element.getAttribute("aria-controls")))
      );
      values.set("expanded", String(!sidebar.hasAttribute("data-retracted")));
    }
    /* files over a limit stay here: the server would refuse their body, which shows the
       user nothing. The first one's name alone goes, with their count, and the status bar
       says why (see `widget_file`). A choice goes whole, or not at all. */
    if (element.type === "file" && /\/file$/.test(element.getAttribute("hx-post") || "")) {
      var files = Array.from(/** @type {FileList} */ (element.files));
      var size = files.reduce(function (total, file) { return total + file.size; }, 0);
      /* a drop area's folder may give no file, pass a limit as it is read, or give more files
         than the area takes (see `dropFiles` below) */
      var folder = element.dataset.droppedFolder;
      var stopped = element.dataset.droppedRefusal;
      delete element.dataset.droppedFolder;
      delete element.dataset.droppedRefusal;
      var refusal = stopped !== undefined ? stopped
        : files.length === 0 && folder !== undefined ? "no_file"
        : files.length > 1 && !element.multiple ? "one_file"
        : files.length > Number(document.body.dataset.maxUploadFiles) ? "too_many"
        : size > maxUpload() ? "too_large" : null;
      var first = files.length > 0 ? /** @type {File} */ (files[0]).name : folder;
      if (first !== undefined && refusal !== null) {
        values.delete("file");
        values.set(refusal, first);
        values.set("count", String(Math.max(files.length, 1)));
      }
    }
    /* and so does a study over Open's limit (see `state_upload`) */
    var study = "maxStudy" in element.dataset && element.files !== null ? element.files[0] : null;
    if (study && study.size > Number(element.dataset.maxStudy)) {
      values.delete("file");
      values.set("too_large", study.name);
    }
  });
  /* as the file leaves, not once it's answered: another one can be chosen meanwhile */
  document.addEventListener("htmx:before:request", function (event) {
    var element = /** @type {HTMLInputElement} */ (event.detail.ctx.element);
    if ("clearAfterPost" in element.dataset) element.value = "";
  });
  /* the button of a file's field, or of a file's cell, takes no click while its file goes: a
     small file chosen then would arrive before a large one, which would replace it. A file
     upload says so beside it too. Marked, not `disabled`: a disabled button would lose the
     focus. The answer swaps in the file's name; a refused file brings none, and the text goes
     back. Another answer can draw the field or the text again meanwhile: marked again too. */
  /** @type {Set<{to: string, text: string | null}>} the place that each file goes to, and the
      text beside its button */
  var uploads = new Set();
  /** @param {Element} input */
  function fileGoesTo(input) {
    return input.getAttribute("hx-post") + " " + input.getAttribute("hx-vals");
  }
  /** Call `act` with each file input in `part` whose button opens the picker (an action has no
      such button: its files wait for each other, by `hx-sync`).
      @param {Element | Document} part
      @param {(input: HTMLElement, button: Element, name: Element | null) => void} act */
  function eachPicker(part, act) {
    part.querySelectorAll('[data-file-browse] ~ input[type="file"]').forEach(function (found) {
      var input = /** @type {HTMLElement} */ (found);
      var parent = /** @type {HTMLElement} */ (input.parentElement);
      act(input, /** @type {Element} */ (parent.querySelector("[data-file-browse]")),
        "uploadingText" in input.dataset ? parent.querySelector("[aria-live]") : null);
    });
  }
  /** @param {Element | Document} part */
  function markUploads(part) {
    if (uploads.size === 0) return;
    eachPicker(part, function (input, button, name) {
      uploads.forEach(function (upload) {
        if (upload.to !== fileGoesTo(input)) return;
        button.setAttribute("aria-disabled", "true");
        button.classList.add("btn-disabled");
        var text = /** @type {string} */ (input.dataset.uploadingText);
        if (name === null || name.textContent === text) return;
        upload.text = name.textContent;
        name.textContent = text;
      });
    });
  }
  document.addEventListener("htmx:before:request", function (event) {
    var input = event.detail.ctx.element;
    if (!input.matches('[data-file-browse] ~ input[type="file"]')) return;
    var upload = {to: fileGoesTo(input), text: null};
    uploads.add(upload);
    markUploads(/** @type {HTMLElement} */ (input.parentElement));
    event.detail.ctx.xhr.addEventListener(ANSWER_SHOWN, function () { endUpload(upload); });
  });
  document.addEventListener("htmx:after:process", function (event) {
    /* from around what came, which can be the text beside the button alone */
    var part = /** @type {Element} */ (event.target);
    markUploads(part.parentElement || part);
  });
  /** @param {{to: string, text: string | null}} upload */
  function endUpload(upload) {
    uploads.delete(upload);
    eachPicker(document, function (input, button, name) {
      if (upload.to !== fileGoesTo(input)) return;
      button.removeAttribute("aria-disabled");
      button.classList.remove("btn-disabled");
      if (name !== null && name.textContent === input.dataset.uploadingText) {
        name.textContent = upload.text;
      }
    });
  }
  /* the server handles the page's posts in the order they leave (see `webcore/order.py`): a
     field's value, sent as it loses the focus, may else come after the click on the button
     that took it. Each request carries the page's id, by which the server numbers its answer,
     and each post its number, set as it leaves. None replaces another one under way
     (`hx-sync` "replace"): the server would wait for one that never came, or take what its
     answer holds as shown. */
  var PAGE_ID = Array.from(crypto.getRandomValues(new Uint8Array(16)), function (byte) {
    return ("0" + byte.toString(16)).slice(-2);
  }).join("");
  var postNumber = 0;
  document.addEventListener("htmx:before:request", function (event) {
    var ctx = event.detail.ctx;
    ctx.request.headers["X-ComposeUI-Page"] = PAGE_ID;
    if (ctx.request.method !== "POST") return;
    keepTypedPost(ctx.element, ctx.xhr);
    postTypedTexts(ctx.element);
    postNumber += 1;
    ctx.xhr.composeuiPost = postNumber;
    ctx.request.headers["X-ComposeUI-Post"] = String(postNumber);
  });
  /* The text fields that the user types in (`data-typed-text`). A field posts its text on a
     `typed` event, a pause after the last key, or at once (`data-live-text`: a text, number or
     parsed field, whose text is one short line), and one post at a time: a post waiting for an
     answer isn't followed by one per key, but by one with the last text. As the user leaves
     the field or presses Enter, and before any other post, such as a click's, the text goes at
     once, also while an older one waits for its answer: a copy of the field posts it, which
     stays in the page when an answer replaces the field. So the server, which handles the
     posts in their order, always has the text typed before the click.
     A slider's handle (`data-moved-pause`) posts in the same way, its value as its text: after
     a pause of its own, or on release. */
  var TYPING_PAUSE_MS = 300;
  /* An answer to a field's post is slow above this time, its swap included: the callback or the
     page is heavy, or the network slow. The next keys then wait for the pause, rather than make
     the app work, and the page freeze, at each of them. */
  var SLOW_ANSWER_MS = 100;
  /** @param {XMLHttpRequest} request @returns {boolean} whether the server may not have got it:
      no answer, or a proxy's error, such as 502 or 504. 500 is an error of the app's code. A
      404 is the proxy's without the app's mark (`NOT_FOUND_HEADER`) */
  function isUnanswered(request) {
    return request.status === 0 || request.status > 500
      || request.status === 404 && request.getResponseHeader("X-ComposeUI-Not-Found") === null;
  }
  /** @typedef {{sent: string, known: string, posts: XMLHttpRequest[], hasFailed: boolean,
   *   finishPost: XMLHttpRequest | null,
   *   isSlow: boolean, isEdited: boolean, typedAt: number, edit: number, isComposing: boolean,
   *   timer: number | undefined}} TypedText `sent`: the last text posted, or that the server
   *   showed; `known`: the last one that the server took or showed; `posts`: those whose answer
   *   doesn't show yet; `hasFailed`: the last one got no answer;
   *   `finishPost`: the first post that told the end of the edit, if the last one did;
   *   `isSlow`: the last answer to a new text took more than `SLOW_ANSWER_MS`;
   *   `isEdited`: typed in since the last `change` posted;
   *   `edit`: the number of its last edit, among those of every field;
   *   `isComposing`: the last key didn't end a character, such as an accented or a Chinese
   *   one, or on a phone a word */
  /** @type {Map<string, TypedText>} by the field's id, which a swap keeps */
  var typedTexts = new Map();
  var editNumber = 0;
  /** @param {string} id @returns {HTMLInputElement | null} */
  function typedField(id) {
    return /** @type {HTMLInputElement | null} */ (document.getElementById(id));
  }
  document.addEventListener("input", function (event) {
    var field = /** @type {HTMLInputElement} */ (event.target);
    if (!("typedText" in field.dataset)) return;
    /* outside a form, a field refusing its value: the server marks it again once left */
    var refused = field.closest("[data-refused]");
    if (refused !== null) {
      refused.removeAttribute("data-refused");
      refused.removeAttribute("aria-invalid"); /* a date range's */
      field.removeAttribute("aria-invalid");
    }
    var text = typedTexts.get(field.id);
    if (text === undefined) {
      text = {sent: field.defaultValue, known: field.defaultValue, posts: [], hasFailed: false,
        finishPost: null, isSlow: false, isEdited: false, typedAt: 0, edit: 0, isComposing: false,
        timer: undefined};
      typedTexts.set(field.id, text);
    }
    /* the server's text, which the page doesn't have, is no longer the field's */
    if ("entered" in field.dataset) forgetEntered(field);
    text.typedAt = performance.now();
    editNumber += 1;
    text.edit = editNumber;
    text.isEdited = true;
    text.isComposing = /** @type {InputEvent} */ (event).isComposing;
    postAfterPause(field.id, text);
  });
  /* A password's field: the server never sends its text. The field comes empty, marked
     `data-entered` while the server has one (see `WebPasswordInputRenderer`). */
  /** @param {HTMLInputElement} field */
  function forgetEntered(field) {
    delete field.dataset.entered;
    field.placeholder = field.dataset.placeholder || "";
  }
  /* whether a swap has a button's state to keep, even with no text typed */
  var hasShownPassword = false;
  /** @param {HTMLInputElement} field @param {boolean} isShown */
  function showPassword(field, isShown) {
    var button = /** @type {HTMLElement} */ (
      /** @type {HTMLElement} */ (field.parentElement).querySelector("[data-show-password]")
    );
    var text = (isShown ? button.dataset.hideText : button.dataset.showText) || "";
    field.type = isShown ? "text" : "password";
    /* the browser can keep a text field's text on disk, unless "off", which it ignores for a
       password (see `WebPasswordInputRenderer`) */
    field.autocomplete = isShown ? "off" : "new-password";
    button.title = text;
    button.setAttribute("aria-label", text);
    button.querySelectorAll("span").forEach(function (icon, index) {
      icon.hidden = isShown !== (index === 1);
    });
  }
  document.addEventListener("click", function (event) {
    var button = /** @type {Element} */ (event.target).closest("[data-show-password]");
    if (button === null) return;
    var field = /** @type {HTMLInputElement} */ (
      /** @type {HTMLElement} */ (button.parentElement).querySelector("input")
    );
    var start = field.selectionStart;
    var end = field.selectionEnd;
    showPassword(field, field.type === "password");
    hasShownPassword = true;
    if (document.activeElement === field) {
      /* The browser puts the caret at the start as it lays out the field of another type: the
         user would type before their text. So the layout comes first. */
      field.getBoundingClientRect();
      field.setSelectionRange(start, end);
    }
  });
  /* the field keeps the focus and its caret: a click on its button doesn't end the edit */
  document.addEventListener("mousedown", function (event) {
    var pressed = /** @type {Element} */ (event.target);
    if (pressed.closest("[data-show-password]") !== null) event.preventDefault();
  });
  /* `next` replaces `field`: it takes the text typed, which the answer doesn't have. As its
     value only: its attribute would show the text in the page's markup. */
  /** @param {HTMLInputElement} next @param {HTMLInputElement} field */
  function keepPassword(next, field) {
    if ("entered" in field.dataset) return;
    next.value = field.value;
    forgetEntered(next);
  }
  /* after the last `input` of the characters composed */
  document.addEventListener("compositionend", function (event) {
    var id = /** @type {Element} */ (event.target).id;
    var text = typedTexts.get(id);
    if (text === undefined) return;
    text.isComposing = false;
    postAfterPause(id, text);
  });
  /** @param {string} id @param {TypedText} text */
  function postAfterPause(id, text) {
    clearTimeout(text.timer);
    var typed = typedField(id);
    if (typed === null) return;
    var isLive = "liveText" in typed.dataset && !text.isSlow && !text.isComposing;
    var pause = Number(typed.dataset.movedPause || TYPING_PAUSE_MS);
    text.timer = window.setTimeout(function () {
      var field = typedField(id);
      /* the page left, and shown again since, has another text */
      if (field === null || typedTexts.get(id) !== text) return;
      if (text.posts.length > 0 || field.value === text.sent) return;
      htmx.trigger(field, "typed");
    }, isLive ? 0 : Math.max(text.typedAt + pause - performance.now(), 0));
  }
  /* The fields swapped in with a text to post: htmx takes their `typed` event only once
     it processed them. An answer can swap a thousand elements: look at these fields only. */
  /** @type {Set<string>} */
  var fieldsToSettle = new Set();
  document.addEventListener("htmx:after:process", function (event) {
    fieldsToSettle.forEach(function (id) {
      var field = typedField(id);
      if (field !== null && !(/** @type {Element} */ (event.target).contains(field))) return;
      fieldsToSettle.delete(id);
      var text = typedTexts.get(id);
      if (text !== undefined) postAfterPause(id, text);
    });
  });
  /* The user is done with the field. The browser's `change` alone doesn't tell it: a field
     swapped in as the user types has no change of its own, and a swap that takes away the
     field typed in sends one. */
  /** @param {Event} event */
  function finishEdit(event) {
    var field = /** @type {HTMLInputElement} */ (event.target);
    /* the user goes to another window, with the field still the page's focused one. A number
       or a date half typed would show as the value: its edit goes on once they are back. */
    var isAway = !document.hasFocus() && document.activeElement === field;
    if (!isAway || !("finishedText" in field.dataset)) finishFieldEdit(field);
  }
  /* back in the window: a field that lost the focus meanwhile, to a dialog that a job opened
     for example, had no event for it */
  window.addEventListener("focus", function () {
    typedTexts.forEach(function (_text, id) {
      var field = typedField(id);
      /* one hidden meanwhile takes no more posts */
      var isShown = field !== null && field.getClientRects().length > 0;
      if (field !== null && isShown && field !== document.activeElement) finishFieldEdit(field);
    });
  });
  /** @param {HTMLInputElement} field */
  function finishFieldEdit(field) {
    var text = typedTexts.get(field.id);
    if (text === undefined || isSwapping) return;
    if ("search" in field.dataset) {
      /* the server does nothing at the end of its edit: only a text that it may not have goes,
         also at a second Enter after a post without an answer */
      postTypedText([field.id, text]);
      return;
    }
    if (!text.isEdited) return;
    text.isEdited = false;
    if (field.dataset.finishedText === "decimal" && field.value.includes(",")) {
      /* a comma counts as a point, which the field shows: here, as an answer can be lost */
      var start = field.selectionStart;
      var end = field.selectionEnd;
      field.value = field.value.replace(/,/g, ".");
      if (document.activeElement === field) field.setSelectionRange(start, end); /* Enter */
    }
    if ("movedPause" in field.dataset) {
      /* released, or moved by a key, which can repeat: no pause, but still a post at a time */
      text.typedAt = -Infinity;
      postAfterPause(field.id, text);
      return;
    }
    postTypedCopy(field, "change");
  }
  document.addEventListener("change", finishEdit);
  document.addEventListener("focusout", finishEdit);
  document.addEventListener("search", finishEdit); /* a table's search, emptied by its button */
  document.addEventListener("keydown", function (event) {
    var isLine = /** @type {Element} */ (event.target).tagName === "INPUT";
    if (event.key === "Enter" && isLine && !event.isComposing) finishEdit(event);
  });
  /* In the order of their edits, as a callback of one can read another: a script can change
     several at once (`widgets.js`). So a field's own post, `next`, takes only those edited
     before it: the others go after it. */
  /** @param {HTMLElement} [next] the element whose post leaves after them, if a request does */
  function postTypedTexts(next) {
    var own = next && typedTexts.get(next.dataset.typedCopy || next.id);
    var texts = Array.from(typedTexts).filter(function (entry) {
      return own === undefined || entry[1].edit < own.edit;
    }).sort(function (one, other) { return one[1].edit - other[1].edit; });
    texts.forEach(postTypedText);
  }
  /** @param {[string, TypedText]} entry */
  function postTypedText(entry) {
    var id = entry[0];
    var text = entry[1];
    var field = typedField(id);
    if (field === null) typedTexts.delete(id); /* its page or its dialog was left */
    else if (field.value !== text.sent) postTypedCopy(field, "typed");
    /* the server may have finished the edit, only its answer lost: it finishes it once */
    else if (text.hasFailed && text.finishPost !== null) {
      postTypedCopy(field, "change", text.finishPost.composeuiPost);
    } else if (text.hasFailed) postTypedCopy(field, "typed");
  }
  /** @param {HTMLInputElement} field @param {string} type
      @param {number} [lost] the number of the post without an answer that this one repeats */
  function postTypedCopy(field, type, lost) {
    var copy = document.createElement("input");
    /* the markup shows the value of a hidden type, not a password's */
    copy.type = "textVersion" in field.dataset ? "password" : "hidden";
    copy.hidden = true;
    /* without a name, no text goes: the user typed none over the server's */
    if (!("entered" in field.dataset)) copy.name = field.name;
    copy.value = field.value;
    ["hx-post", "hx-vals", "hx-swap", "data-post-event"].forEach(function (name) {
      var value = field.getAttribute(name);
      if (value !== null) copy.setAttribute(name, value);
    });
    var track = field.closest(".cui-range-track");
    if (track !== null) {
      /* both ends, as the handle's own post includes them */
      /** @type {Record<string, string>} */
      var ends = {};
      track.querySelectorAll("input").forEach(function (end) { ends[end.name] = end.value; });
      copy.setAttribute("hx-vals", JSON.stringify(ends));
    }
    copy.setAttribute("hx-trigger", type);
    copy.dataset.typedCopy = field.id;
    if (lost !== undefined) copy.dataset.lostPost = String(lost);
    document.body.append(copy);
    htmx.process(copy);
    htmx.trigger(copy, type);
  }
  /** @param {HTMLElement} element @param {XMLHttpRequest} post */
  function keepTypedPost(element, post) {
    var id = element.dataset.typedCopy || element.id;
    var text = typedTexts.get(id);
    if (text === undefined) return;
    post.composeuiTyped = true;
    var kept = text;
    var sent = /** @type {HTMLInputElement} */ (element).value;
    var isNew = sent !== text.sent;
    var postedAt = performance.now();
    clearTimeout(text.timer);
    text.sent = sent;
    text.hasFailed = false;
    if (element.getAttribute("hx-trigger") !== "change") text.finishPost = null;
    else if (!("lostPost" in element.dataset)) text.finishPost = post;
    text.posts.push(post);
    post.addEventListener(ANSWER_SHOWN, function () {
      if ("typedCopy" in element.dataset) element.remove();
      kept.posts = kept.posts.filter(function (other) { return other !== post; });
      /* a `change` with a text that the app has makes it do little: it tells nothing */
      if (isNew) kept.isSlow = performance.now() - postedAt > SLOW_ANSWER_MS;
      /* not sent again by itself, without end, but before the next post */
      if (!isUnanswered(post)) kept.known = sent;
      else if (kept.sent === sent) kept.hasFailed = true;
      postAfterPause(id, kept);
    });
  }
  /* An answer that brings a field again, as the app changed its text or a view around it,
     knows only the text posted before its own request: the field keeps the text typed or
     posted since, which the server gets next. A field that takes no more typing shows the
     app's text. */
  var isSwapping = false;
  document.addEventListener("htmx:before:swap", function (event) {
    var ctx = event.detail.ctx;
    /* an error, whose text is no fragment */
    if (ctx.response !== undefined && ctx.response.status >= 400) {
      event.preventDefault();
      return;
    }
    /* before the page's observer, which opens the dialogs and draws the charts swapped in */
    queueMicrotask(function () {
      isSwapping = false;
      document.dispatchEvent(new CustomEvent(PARTS_SWAPPED));
    });
    var tasks = /** @type {HtmxSwapTask[]} */ (event.detail.tasks);
    addLostDialogs(ctx.text || "", tasks);
    var taken = tasks.filter(function (task) {
      removeScripts(task.fragment);
      if (task.type === "main") return true;
      /* the place of an `<hx-partial>`, which the page lacks */
      return task.target !== null && document.dispatchEvent(new CustomEvent(BEFORE_PART, {
        cancelable: true,
        detail: {fragment: task.fragment, target: task.target, xhr: ctx.xhr || null},
      }));
    });
    tasks.length = 0;  /* htmx swaps those left in it */
    taken.forEach(function (task) { tasks.push(task); });
  });
  /** None is the server's: see `NoCode`. htmx can insert what a `<template>` holds.
      @param {DocumentFragment} fragment */
  function removeScripts(fragment) {
    fragment.querySelectorAll("script").forEach(function (script) { script.remove(); });
    fragment.querySelectorAll("template").forEach(function (template) {
      removeScripts(template.content);
    });
  }
  /** An answer that changes a dialog that the page never got, with an answer lost, adds it: htmx
      drops a part whose target isn't in the page.
      @param {string} text @param {HtmxSwapTask[]} tasks */
  function addLostDialogs(text, tasks) {
    var isLost = Array.from(text.matchAll(/<dialog\b[^>]*?\sid="([^"]+)"/g)).some(function (found) {
      return document.getElementById(found[1] || "") === null;
    });
    if (!isLost) return;  /* most answers: a long one isn't read twice */
    var answer = document.createElement("template");
    answer.innerHTML = text;
    Array.from(answer.content.children).forEach(function (part) {
      if (!part.matches('dialog[hx-swap-oob="true"]')) return;
      if (document.getElementById(part.id) !== null) return;
      part.removeAttribute("hx-swap-oob");
      var fragment = document.createDocumentFragment();
      fragment.append(part);
      tasks.push({type: "main", fragment: fragment, swapSpec: {style: "beforeend"},
        target: /** @type {Element} */ (document.getElementById("app"))});
    });
  }
  /* The cell that the user presses, whose events are its script's (`data-own-events`): a swap would
     end their gesture, such as a drag, as it takes the cell away. The page refuses what holds the
     cell until the release, then asks for it. */
  /** @type {Element | null} */
  var heldCell = null;
  var refusedForCell = false;
  /** @param {Event} [event] */
  function releaseCell(event) {
    /* another finger's */
    if (event instanceof PointerEvent && !event.isPrimary) return;
    heldCell = null;
    if (refusedForCell) showPoller(asker("load"));
    refusedForCell = false;
  }
  window.addEventListener("pointerdown", function (event) {
    if (event.isPrimary) heldCell = /** @type {Element} */ (event.target).closest("[data-own-events]");
  }, true);
  window.addEventListener("pointerup", releaseCell, true);
  window.addEventListener("pointercancel", releaseCell, true);
  window.addEventListener("blur", releaseCell);
  window.addEventListener("pointermove", function (event) {
    if (heldCell !== null && event.buttons === 0) releaseCell(event); /* released out of the window */
  }, true);
  /* before the other listeners: a part refused changes nothing (`askingPolls`) */
  document.addEventListener(BEFORE_PART, function (event) {
    var swapped = event.detail.xhr;
    if (swapped === null || answerNumber(swapped) === 0) return;
    var target = event.detail.target;
    var changed = askingPolls.get(swapped);
    var isHeld = heldCell !== null && target.contains(heldCell);
    if (isHeld || (changed !== undefined && Array.from(changed).some(function (other) {
      return target.contains(document.getElementById(other));
    }))) {
      event.preventDefault();
      refusedForCell = refusedForCell || isHeld;
      lostAnswers.add(answerNumber(swapped));  /* the next poll brings it, as it then is */
    }
  });
  document.addEventListener(BEFORE_PART, function (event) {
    if (event.defaultPrevented) return;  /* refused, as above: the text typed stays as it is */
    isSwapping = true;
    var swapped = event.detail.xhr;
    var known = swapped === null ? 0 : swapped.composeuiPost || 0;
    if (typedTexts.size === 0 && !hasShownPassword) return;
    /** @type {HTMLInputElement[]} */
    var kept = [];
    event.detail.fragment.querySelectorAll("[data-typed-text]").forEach(function (element) {
      var next = /** @type {HTMLInputElement} */ (element);
      var id = next.id;
      var field = typedField(id);
      var text = typedTexts.get(id);
      var version = next.dataset.textVersion; /* a password's */
      /* the app set no other password since */
      var isSamePassword = field !== null && version !== undefined &&
        version === field.dataset.textVersion;
      /* a disabled one hides: its button is disabled too, and couldn't */
      if (field !== null && isSamePassword) {
        showPassword(next, field.type === "text" && !next.disabled);
      }
      if (text === undefined) return;
      if (field === null) {
        /* a page left and shown again: the server's text, not one typed */
        typedTexts.delete(id);
        return;
      }
      /* one whose post failed stays too, while the server has the text before it */
      var isLost = text.hasFailed &&
        (version === undefined ? next.value === text.known : isSamePassword);
      text.known = next.value;
      var isKnown = field.value === text.sent && !isLost &&
        text.posts.every(function (post) { return (post.composeuiPost || 0) <= known; });
      if (next.disabled || next.readOnly) {
        /* the server's text, not one typed. A password stays only if the server has it: the
           answer doesn't say which one it has. */
        if (isSamePassword && isKnown) {
          keepPassword(next, field);
          text.isEdited = false; /* the server refuses the end of its edit, as of any field's */
        } else typedTexts.delete(id);
        return;
      }
      if (isKnown) {
        if (isSamePassword) keepPassword(next, field);
        /* as the browser reads it: a decimal slider's "3.0" is "3" there */
        text.sent = next.value;
      } else {
        if (version === undefined) next.defaultValue = field.value;
        else {
          showPassword(next, field.type === "text");
          keepPassword(next, field);
        }
        showClearButton(next);
        fieldsToSettle.add(id);
        kept.push(next);
      }
    });
    /* once each has its value: a range slider's handle stops on the other */
    kept.forEach(showMove);
  });
  /* each request names the session that served the page (`SESSION_TAG_HEADER`): a tab left
     open on a page of an ended session (e.g. before the server restarted) shares its cookie
     with a newer tab, and the server answers it with a reload rather than a newer session's
     views. */
  /** @param {Record<string, string>} headers */
  function nameSession(headers) {
    var tag = document.body.dataset.session;
    if (tag) headers["X-ComposeUI-Session"] = tag;
    var tab = document.body.dataset.sessionTab;
    if (tab) headers["X-ComposeUI-Tab"] = tab;
  }
  document.addEventListener("htmx:config:request", function (event) {
    nameSession(event.detail.ctx.request.headers);
  });
  /* With a session per tab (`TAB_HEADER`), the page's address names its tab's session
     (`?tab=`). Another tab at a copy of the address, such as a duplicated tab, or an
     address pasted or bookmarked, would share it: as it loads, a page asks the other tabs,
     and moves to a new session, at its page's address without the session's id, if one
     shows the session. A reload asks nobody: the page it replaces is gone. A tab that
     doesn't answer, such as one that the browser froze in the background, leaves the two
     sharing the session, as without a session per tab.
     The copy's load was served by the session first: it opened its address's page, took
     the fragments that the session kept for the next answer, maybe the log out the app
     asked for. The tab that answers reloads, to show the session as it now is, unless a
     Save may still answer (`saving`), which a reload would drop. The copy fetches no file
     of the session (`startDownloads`) until no tab answered in `TAB_ANSWER_MS`: the files
     are the other tab's, whose reload fetches them. */
  var TAB_ANSWER_MS = 300;
  /* the page waits for the other tabs' answer, its files held */
  var askingTabs = false;
  document.addEventListener("DOMContentLoaded", function () {
    var tab = document.body.dataset.sessionTab;
    if (!tab || typeof BroadcastChannel === "undefined") return;
    var channel = new BroadcastChannel("composeui-tabs");
    var moving = false;
    channel.addEventListener("message", function (event) {
      var message = /** @type {{kind: string, tab: string, page: string}} */ (event.data);
      if (moving || message.tab !== tab) return;
      if (message.kind === "ask" && message.page !== PAGE_ID) {
        channel.postMessage({kind: "shown", tab: tab, page: message.page});
        if (saving === null) {
          moving = true;
          location.reload();
        }
      } else if (message.kind === "shown" && message.page === PAGE_ID) {
        moving = true;
        // the page's own query stays: it says what the page shows
        var address = new URL(location.href);
        address.searchParams.delete("tab");
        location.replace(address.href);
      }
    });
    askingTabs = true;
    channel.postMessage({kind: "ask", tab: tab, page: PAGE_ID});
    setTimeout(function () {
      if (moving) return;
      askingTabs = false;
      startDownloads();
    }, TAB_ANSWER_MS);
  });
  /* each request also names the version of ComposeUI that served the page
     (`VERSION_HEADER`): after an upgrade, an address that the server no longer serves
     answers a page of an older version with a reload (`webcore/stale.py`), never a page of
     this one, which can't reload in a loop. htmx reloads at `HX-Refresh` itself; the
     scripts' own requests go through `fetchOwn`. */
  document.addEventListener("htmx:config:request", function (event) {
    var version = document.body.dataset.version;
    if (version) event.detail.ctx.request.headers["X-ComposeUI-Version"] = version;
  });
  /* A Save that the user starts wins over a reload of an out-of-date page. Pressing Save
     takes the focus from a field, whose post can answer `HX-Refresh` (an ended session, an
     older version) before Save's form leaves: the reload would drop Save without a word.
     The server answers Save with its file, or with a page that says the study wasn't saved.
     Only a reload that says the page is out of date (`STALE_HEADER`) is ignored: the page's
     next request gets one again. Another one, such as a study loaded, is given once. The
     press ends with the form's submit, or without it when released off the button. A
     submitted one ends once Save's answer came, which no event says of a download: its
     answer sets a cookie (`SAVED_COOKIE`) that each answer after it looks for, and a timer
     until it came. Another press or key ends it too. The file carries none of the changes
     that Save's own `triggered` made, such as the page shown: the server keeps them, and the
     page asks for them once the answer came, so after the action. */
  /** @type {"pressed" | "submitted" | null} */
  var saving = null;
  /* how often the page looks for Save's answer */
  var SAVE_CHECK_MS = 200;
  /* the number of the post of the Save submitted last */
  var savePost = 0;
  /** @type {number | undefined} the timer looking for its answer, until it came */
  var saveTimer;
  /* closes the dialog that says that the study is being saved */
  var endSave = function () {};
  /* once Save's answer came: end a submitted Save, drop the cookie that says so, and ask
     for what its action changed */
  function checkSaveAnswered() {
    if (saveTimer === undefined) return;
    var name = "cui-saved-" + PAGE_ID;
    if (document.cookie.split("; ").indexOf(name + "=" + savePost) < 0) return;
    document.cookie = name + "=; Max-Age=0; Path=/; SameSite=Strict";
    window.clearInterval(saveTimer);
    saveTimer = undefined;
    endSave();
    if (saving === "submitted") saving = null;
    showPoller(POLLER_AT_ONCE);
  }
  document.addEventListener("pointerdown", function (event) {
    var target = /** @type {Element} */ (event.target);
    saving = target.closest('[form="cui-save"]') !== null ? "pressed" : null;
  }, true);
  document.addEventListener("pointerup", function (event) {
    var target = /** @type {Element} */ (event.target);
    if (saving === "pressed" && target.closest('[form="cui-save"]') === null) saving = null;
  }, true);
  document.addEventListener("pointercancel", function () {
    if (saving === "pressed") saving = null;
  }, true);
  document.addEventListener("keydown", function () {
    if (saving === "submitted") saving = null;  // Alt+Shift+S submits again, after it
  }, true);
  /* The answer that ends the session, such as Exit's, sends the page to the next one. The
     network can lose it, so the server sends the page there again at each later request, and
     marks these answers (`LEFT_HEADER`). A page already on its way ignores them: each one would
     ask for the next page again. So would the first answer, when it comes after a marked one:
     its request left before the page did. No event says that the user stopped the next page, or
     that it was a download: after a while, the user's next action asks for it again, but not
     the page's own requests, such as a poll. Unless the network lost the answer to a request
     sent since: the page then leaves as after the first one. */
  var LEAVING_MS = 10000;
  /** @type {{address: string, at: number} | null} where the page goes, and since when */
  var leaving = null;
  /** @type {WeakMap<XMLHttpRequest, number>} */
  var requestsSentAt = new WeakMap();
  /** @param {XMLHttpRequest} request @param {boolean} isPost
      @returns {boolean} whether the page goes where the answer to `request` sends it */
  function leaves(request, isPost) {
    var address = request.getResponseHeader("HX-Redirect") || "";
    var isAgain = request.getResponseHeader("X-ComposeUI-Left") === "true";
    var now = performance.now();
    if (leaving !== null) {
      var isOnItsWay = now - leaving.at < LEAVING_MS;
      var isSame = address === leaving.address
        && (requestsSentAt.get(request) || 0) < leaving.at;
      if (isAgain && !isPost || isOnItsWay && (isAgain || isSame)) return false;
    }
    leaving = {address: address, at: now};
    return true;
  }
  /** Follow the next marked answer, if the page still shows as it sends a `request` that fails.
      @param {XMLHttpRequest} request */
  function leavesAfterFailure(request) {
    var sentAt = requestsSentAt.get(request) || 0;
    if (leaving !== null && sentAt - leaving.at >= LEAVING_MS) leaving = null;
  }
  document.addEventListener("htmx:before:response", function (event) {
    var ctx = event.detail.ctx;
    var xhr = ctx.xhr;
    var isPost = ctx.request.method === "POST";
    checkSaveAnswered();
    if (ctx.isDropped) {
      event.preventDefault();
      return;
    }
    if (xhr.getResponseHeader("HX-Redirect") !== null) {
      /* no swap replaces it, and it asks no more: `askLater` shows another one */
      if (ctx.element.id === "cui-jobs") ctx.element.removeAttribute("hx-get");
      if (!leaves(xhr, isPost)) event.preventDefault();
      return;
    }
    if (xhr.getResponseHeader("HX-Refresh") !== "true") return;
    if (saving !== null && xhr.getResponseHeader("X-ComposeUI-Stale") === "true") {
      event.preventDefault();
      return;
    }
    keepReloadReason(xhr.getResponseHeader("X-ComposeUI-Reloaded"), isPost);
  });
  document.addEventListener("htmx:before:request", function (event) {
    requestsSentAt.set(event.detail.ctx.xhr, performance.now());
  });
  /* A reload that says why (`X-ComposeUI-Reloaded`, `webcore/stale.py`) is kept for the
     page that comes back in this tab, which says so: `sessionStorage` is the tab's. The
     server did nothing of a post that it answered this way: its action was lost. Of two
     reloads before the page goes, "ended" wins, as it says the most, and a lost action
     stays lost. A reload kept until the next page of the tab, if this one never comes. */
  var RELOADED_KEY = "cui-reloaded";
  /** @typedef {{reason: string, actionLost: boolean}} Reloaded */
  /** @returns {Reloaded | null} */
  function keptReload() {
    return /** @type {Reloaded | null} */ (
      JSON.parse(sessionStorage.getItem(RELOADED_KEY) || "null"));
  }
  /** @param {string | null} reason @param {boolean} isPost */
  function keepReloadReason(reason, isPost) {
    if (!reason) return;
    try {
      var kept = keptReload();
      /** @type {Reloaded} */
      var reloaded = {
        reason: kept !== null && kept.reason === "ended" ? kept.reason : reason,
        actionLost: isPost || (kept !== null && kept.actionLost),
      };
      sessionStorage.setItem(RELOADED_KEY, JSON.stringify(reloaded));
    } catch (error) {
      // storage refused: the page reloads without a word, as it would without it
    }
  }
  /* the reloaded page shows the server's notice (`reloaded_notice`) once, for the reason
     kept: when an action was lost, an alert dialog, which the user can't miss and a screen
     reader announces, else a toast in a corner. It runs after `openDialogs`: the dialog then
     goes above an app's dialog open on the page, which leaves the rest of the page inert. */
  function showReloaded() {
    var template = /** @type {HTMLTemplateElement | null} */ (
      document.getElementById("cui-reloaded"));
    if (template === null) return;  // e.g. a notice page: the next page says it
    /** @type {Reloaded | null} */
    var reloaded = null;
    try {
      reloaded = keptReload();
      sessionStorage.removeItem(RELOADED_KEY);
    } catch (error) {
      return;
    }
    if (reloaded === null) return;
    var reason = reloaded.reason;
    var shown = template.content.querySelector(reloaded.actionLost ? "dialog" : "div");
    var element = /** @type {HTMLElement} */ (/** @type {HTMLElement} */ (shown).cloneNode(true));
    var isKnown = false;
    element.querySelectorAll("[data-reason]").forEach(function (heading) {
      if (/** @type {HTMLElement} */ (heading).dataset.reason === reason) isKnown = true;
      else heading.remove();
    });
    if (!isKnown) return;  // a reason of another version, which this page has no heading for
    document.body.appendChild(element);
    if (!(element instanceof HTMLDialogElement)) {
      /** @type {HTMLElement} */ (element.querySelector("[data-close-reloaded]"))
        .addEventListener("click", function () { element.remove(); });
      return;
    }
    var dialog = element;
    /* Escape closes it alone. Left to the browser, it would close an app's dialog opened
       with it too: dialogs opened without the user's gesture close together, and the app's
       posts its cancel. Before any other listener of the page, which would act on it. Only
       while it has the focus: an app's dialog opened above it later takes its own Escape.
       Another close request, such as Android's back gesture, still closes them together. */
    /** @param {KeyboardEvent} event */
    function closeOnEscape(event) {
      if (event.key !== "Escape" || !dialog.contains(document.activeElement)) return;
      event.preventDefault();
      event.stopImmediatePropagation();
      dialog.close();
    }
    window.addEventListener("keydown", closeOnEscape, true);
    dialog.addEventListener("close", function () {
      window.removeEventListener("keydown", closeOnEscape, true);
      dialog.remove();
    });
    /** @type {HTMLElement} */ (dialog.querySelector("[data-close-reloaded]"))
      .addEventListener("click", function () { dialog.close(); });
    dialog.showModal();
  }
  /**
   * Fetch one of the app's own addresses, naming the page's version; reload the page as
   * htmx does when the answer asks for it.
   * @param {string} url @param {AbortSignal} [signal] cancels it
   * @returns {Promise<Response>}
   */
  function fetchOwn(url, signal) {
    /** @type {Record<string, string>} */
    var headers = {};
    var version = document.body.dataset.version;
    if (version) headers["X-ComposeUI-Version"] = version;
    var tab = document.body.dataset.sessionTab;
    if (tab) headers["X-ComposeUI-Tab"] = tab;
    return fetch(url, {
      credentials: "same-origin", headers: headers, signal: signal
    }).then(function (response) {
      checkSaveAnswered();
      if (response.headers.get("HX-Refresh") === "true") {
        if (saving === null || response.headers.get("X-ComposeUI-Stale") !== "true") {
          keepReloadReason(response.headers.get("X-ComposeUI-Reloaded"), false);
          location.reload();
        }
        throw new Error("Reloading");
      }
      return response;
    });
  }
  /* Answers can arrive in another order than the server made them, which numbers those of
     each page from 1 (`ANSWER_HEADER`). Shown as they come, an earlier one would put older
     rows over newer ones, or a console's lines in another order. So one that comes too early
     waits for those before it, while a request under way may bring them: `ANSWER_WAIT_MS` at
     most, counted again from the last part received of an earlier answer that still comes.
     htmx takes the request of an answer that waits as still under way. */
  var ANSWER_WAIT_MS = 5000;
  /* A small change that comes too early shows at once, and again in its turn, over the earlier
     answers: a click doesn't wait for the thousands of rows of the click before it. Only parts
     that each replace a whole one, which twice leaves as once: not lines added to a console.
     Nor a field, which the user can edit between the two. Larger ones cost too much twice. */
  var EARLY_LENGTH = 20000;
  var NOT_EARLY = "input, select, textarea, dialog, [hx-trigger^=load]";
  /* The wait ends with a time of its own: the answers that came while the page was busy, such as
     with a large swap, are read first. */
  var LAST_WAIT_MS = 200;
  var lastWait = {number: 0, end: 0}; /* that time, for the answer that it is the end of */
  var nextAnswer = 1;
  /** @type {Map<number, {request: XMLHttpRequest, show: () => Promise<void>, since: number,
   *   isShown: boolean}>}
   *   the answers that wait, by number: when each came, and whether it showed early */
  var earlyAnswers = new Map();
  var isOverEarly = false; /* an answer shown in its turn may cover one shown early */
  /** @type {Map<XMLHttpRequest, number>} the requests under way, and when each last brought a
      part of its answer */
  var requestsUnderWay = new Map();
  var answerTimer = 0;
  /** An answer's number; 0 for one that shows as it comes, such as a reload.
      @param {XMLHttpRequest} request */
  function answerNumber(request) {
    return Number(request.getResponseHeader("X-ComposeUI-Answer"));
  }
  /** When an answer stops waiting for those before it: `-Infinity` once none can come.
      @param {number} number @param {number} since */
  function waitEnd(number, since) {
    var last = -Infinity;
    if (number <= nextAnswer) return last;
    requestsUnderWay.forEach(function (heardAt, request) {
      var isAnswered = request.readyState >= XMLHttpRequest.HEADERS_RECEIVED;
      var other = isAnswered ? answerNumber(request) : 0;
      if (isAnswered && (other < nextAnswer || other > number)) return;
      last = Math.max(last, since, isAnswered ? heardAt : since);
    });
    return last + ANSWER_WAIT_MS;
  }
  /** Show the answers whose turn it is, each once the one before shows: in the same task, as
      htmx waits for nothing else between the two.
      @param {boolean} [isLast] whether the end of the wait had its time (`LAST_WAIT_MS`) */
  async function showAnswers(isLast) {
    clearTimeout(answerTimer);
    if (earlyAnswers.size === 0) return;
    var number = Math.min.apply(null, Array.from(earlyAnswers.keys()));
    var answer = earlyAnswers.get(number);
    if (answer === undefined) return;
    var now = performance.now();
    var left = waitEnd(number, answer.since) - now;
    if (left > (isLast ? 1 : -Infinity)) { /* a timer can be early by less than 1 ms */
      var isNearEnd = left <= LAST_WAIT_MS;
      if (!isNearEnd) lastWait.number = 0;
      else if (lastWait.number !== number) lastWait = {number: number, end: now + LAST_WAIT_MS};
      answerTimer = window.setTimeout(function () { showAnswers(isNearEnd); },
        isNearEnd ? Math.max(lastWait.end - now, left, 0) : left - LAST_WAIT_MS);
      if (isOverEarly) showEarly(number);
      isOverEarly = false;
      return;
    }
    earlyAnswers.delete(number);
    var isMissingOne = nextAnswer < number;
    for (var missing = nextAnswer; missing < number; missing += 1) lostAnswers.add(missing);
    nextAnswer = number + 1;
    isOverEarly = true;
    var brought = namedLost.get(answer.request) || [];
    brought.forEach(function (lost) { lostAnswers.delete(lost); });
    try {
      await answer.show();
    } finally {
      if (isMissingOne) showPoller(asker("load"));
      await showAnswers();
    }
  }
  /** Show an answer that waits, if it is small, then the later ones shown already over it.
      @param {number} number */
  function showEarly(number) {
    Array.from(earlyAnswers.keys()).sort(function (a, b) { return a - b; }).forEach(
      function (other) {
        var answer = earlyAnswers.get(other);
        if (answer === undefined || other < number) return;
        if (other > number && !answer.isShown) return;
        var body = earlyBody(answer.request);
        if (body === "") return;
        answer.isShown = true;
        htmx.swap({text: body, swap: "none", target: document.body,
          sourceElement: document.body, xhr: answer.request});
      }
    );
  }
  /** Whether a map comes without one of its parts, such as its points' places, which an earlier
      answer may bring: shown before its turn, it would not show them. @param {Element} fragment */
  function lacksMapPart(fragment) {
    var map = /** @type {HTMLElement | null} */ (fragment.querySelector("[data-map]"));
    if (map === null) return false;
    var spec = /** @type {MapSpec} */ (JSON.parse(/** @type {string} */ (map.dataset.map)));
    return Object.entries(spec.parts).some(function (part) {
      if (fragment.querySelector('[data-map-part="' + part[0] + '"]') !== null) return false;
      var shown = document.getElementById(fragment.id + "-" + part[0]);
      return shown === null || Number(shown.dataset.number) !== part[1];
    });
  }
  /** Whether a figure comes with a change of a chart's points, or without them, that the page
      can't start from: an earlier answer may bring what it lacks. @param {Element} part */
  function lacksChartPoints(part) {
    var points = /** @type {HTMLElement | null} */ (part.querySelector("[data-chart-points]"));
    if (points === null || points.dataset.from === undefined) return false;
    var shown = document.getElementById(points.id);
    // its own number: shown already, by this answer
    return shown === null || (shown.dataset.number !== points.dataset.from &&
      shown.dataset.number !== points.dataset.number);
  }
  /** What an answer can show before its turn; "" for nothing.
      @param {XMLHttpRequest} request */
  function earlyBody(request) {
    if (request.responseText.length > EARLY_LENGTH || newAddress(request) !== "") return "";
    var answer = document.createElement("template");
    answer.innerHTML = request.responseText;
    /* the jobs' poller, which comes with the answer that starts or stops a job, waits its turn */
    var poller = answer.content.querySelector("#cui-jobs");
    if (poller !== null) poller.remove();
    var isWhole = Array.from(answer.content.children).every(function (part) {
      return part.getAttribute("hx-swap-oob") === "true" && part.hasAttribute("data-cui") &&
        document.getElementById(part.id) !== null && !lacksMapPart(part);
    });
    if (Array.from(answer.content.children).some(lacksChartPoints)) return "";
    return isWhole && answer.content.querySelector(NOT_EARLY) === null ? answer.innerHTML : "";
  }
  /** The address that an answer gives the page; "" for none.
      @param {XMLHttpRequest} request */
  function newAddress(request) {
    return request.getResponseHeader("HX-Push-Url") ||
      request.getResponseHeader("HX-Replace-Url") || "";
  }
  var ADDRESS_RETRY_MS = 1000;
  var addressTimer = 0;
  /** Put in the address what the page's views now show (`address_views`), in the same entry of
      the history. A browser refuses too many changes in a short time, as Safari does past 100
      in 30 s: the last one goes in later, unless the page moves to another address first.
      @param {string} address "" for the same one */
  function showAddress(address) {
    if (address === "") return;
    clearTimeout(addressTimer);
    try {
      history.replaceState(history.state, "", address);
    } catch (error) {
      addressTimer = window.setTimeout(function () { showAddress(address); }, ADDRESS_RETRY_MS);
    }
  }
  /* The answers that the page went on without: lost with the network, or too late to show in
     their order. The page asks at once for what they brought: each request names them, and the
     server sends again the widgets, as they now are (`AnswerOrder`). */
  /** @type {Set<number>} their numbers, until an answer brings what they did */
  var lostAnswers = new Set();
  /** @type {WeakMap<XMLHttpRequest, number[]>} those that each request named */
  var namedLost = new WeakMap();
  /* A swap may have replaced the element since its request left (e.g. a row clicked before the
     answer to a click on another row): htmx would then show nothing of the answer. Its parts
     find their place from the page; the one that the element asked for itself, such as the
     status bar, by its id. */
  document.addEventListener("htmx:before:response", function (event) {
    var ctx = event.detail.ctx;
    if (event.defaultPrevented || ctx.target.isConnected || ctx.xhr.status !== 200) return;
    if (ctx.request.method === "GET") ctx.selectOOB = "#" + ctx.target.id;
    ctx.swap = "none";
    ctx.target = document.body;
    ctx.sourceElement = document.body;
  });
  /* htmx is done with an answer */
  document.addEventListener("htmx:finally:request", function (event) {
    event.detail.ctx.onShown?.();
  });
  /** What htmx reads of an answer. Its text is there already: htmx shows it in the task that
      brought it, so that no click or other answer comes between.
      @param {XMLHttpRequest} request @returns {Response} */
  function responseOf(request) {
    var headers = new Headers();
    request.getAllResponseHeaders().trim().split("\r\n").forEach(function (line) {
      var at = line.indexOf(":");
      if (at > 0) headers.append(line.slice(0, at), line.slice(at + 1).trim());
    });
    /* a `Response` takes none above 599, which a proxy can send: htmx would wait for it for good */
    var status = Math.min(request.status, 599);
    var response = new Response(null, {status: status, headers: headers});
    response.text = function () { return Promise.resolve(request.responseText); };
    return response;
  }
  document.addEventListener("htmx:before:request", function (event) {
    var ctx = event.detail.ctx;
    var request = ctx.xhr;
    var element = ctx.element;
    var headers = ctx.request.headers;
    var sentAt = nextAnswer;
    /* one that a choice dropped (`askingPolls`) can be ahead of its turn (`showEarly`): named
       only once its turn is over */
    var lost = Array.from(lostAnswers).filter(function (number) { return number < sentAt; });
    namedLost.set(request, lost);
    if (nextAnswer > 1) headers["X-ComposeUI-Shown"] = String(nextAnswer - 1);
    if (lost.length > 0) headers["X-ComposeUI-Lost"] = lost.join(",");
    function note() { requestsUnderWay.set(request, performance.now()); }
    note();
    request.addEventListener("readystatechange", function () {
      if (request.readyState === XMLHttpRequest.HEADERS_RECEIVED) note();
    });
    request.addEventListener("progress", note);
    /* what waits for an answer waits until it shows (`ANSWER_SHOWN`), not until it comes */
    function tellShown() { request.dispatchEvent(new Event(ANSWER_SHOWN)); }
    /** @param {(response: Response) => void} give gives htmx the answer, in its turn */
    async function take(give) {
      requestsUnderWay.delete(request);
      /** @returns {Promise<void>} over once htmx is done with the answer */
      function show() {
        if (!ctx.isDropped && newAddress(request) !== "") clearTimeout(addressTimer);
        return new Promise(function (resolve) {
          ctx.onShown = function () {
            if (!ctx.isDropped) showAddress(request.getResponseHeader("X-ComposeUI-Address") || "");
            tellShown();
            resolve();
          };
          give(responseOf(request));
        });
      }
      var number = answerNumber(request);
      if (number > 0 && number < sentAt && sentAt <= nextAnswer) {
        /* below those that the page had as the request left: the session forgot the page, which
           many others followed, and numbers its answers from 1 again */
        nextAnswer = 1;
      }
      if (number === 0) {
        await show();
      } else if (number < nextAnswer) {
        /* named as lost: the server sends again what it brought. htmx frees the element for its
           next request, and shows nothing */
        ctx.isDropped = true;
        await show();
      } else if (request.getResponseHeader("HX-Redirect") !== null) {
        /* the page leaves at once, whatever is on its way. In its turn, the answer counts as
           shown: named as lost, it would send the page there again */
        earlyAnswers.set(number,
          {request: request, show: function () { return Promise.resolve(); },
            since: performance.now(), isShown: true});
        await show();
      } else {
        earlyAnswers.set(number,
          {request: request, show: show, since: performance.now(), isShown: false});
      }
      await showAnswers();
      var waiting = earlyAnswers.get(number);
      if (waiting !== undefined && !waiting.isShown) showEarly(number);
    }
    ctx.fetch = function (url, options) {
      return new Promise(function (resolve, reject) {
        request.open(options.method, url);
        Object.entries(options.headers).forEach(function (header) {
          request.setRequestHeader(header[0], header[1]);
        });
        options.signal.addEventListener("abort", function () {
          /* one that waits its turn to show is no longer there to stop: it would be emptied */
          if (request.readyState !== XMLHttpRequest.DONE) request.abort();
        });
        request.onload = function () { take(resolve); };
        request.onerror = function () { reject(new TypeError("No answer from " + url)); };
        request.onabort = function () { reject(new DOMException("Stopped", "AbortError")); };
        request.send(/** @type {XMLHttpRequestBodyInit | null} */ (options.body));
      });
    };
    // one that failed no longer holds the others
    request.addEventListener("loadend", function () {
      requestsUnderWay.delete(request);
      if (request.status === 0) tellShown();
      /* the network or a proxy failed: the server may have handled the request, which the number
         of the next answer tells. The poller asks again by itself */
      var hasFailed = isUnanswered(request) || request.status === 500;
      if (hasFailed) leavesAfterFailure(request);
      if (hasFailed && element.id !== "cui-jobs") askLater();
      if (!isUnanswered(request)) noteAnswer(request.composeuiPost || 0);
      else if (request.composeuiPost !== undefined) keepUnsurePost(request);
      showAnswers();
    });
  });
  /* The posts that got no answer: the page can't tell whether the server handled them. The next
     poll names them. The server says which never came, and refuses them from then on
     (`PostOrder.refuse_missed`). It sends their widgets as they are, since the browser had
     already changed them: a dialog that its button closed opens again, a box goes back. None is
     sent again by itself: a deletion could then run long after the click, unseen. A typed text
     goes again before the next post (`postTypedTexts`). */
  var MAX_NAMED_POSTS = 64;  /* in one poll: the server reads no more (`_MAX_HOLES`) */
  /** @type {Map<number, string>} by number, the widget to show as the server has it: "" for none */
  var unsurePosts = new Map();
  /** @type {Set<string>} those of them that the user stopped, such as Open's upload */
  var canceledPosts = new Set();
  /** @type {Map<XMLHttpRequest, string>} the posts under way, with their widgets' ids */
  var postsUnderWay = new Map();
  /** @type {Map<XMLHttpRequest, Set<string>>} the polls that named posts, until their answer
      shows, each with the widgets that the user changed since the server could draw them: its
      answer would show the choice before */
  var askingPolls = new Map();
  /** @param {string} path @returns {string} the id of the widget that a request's path names */
  function widgetOf(path) {
    var widget = /^\/_composeui\/widget\/([\w-]+)/.exec(path);
    return widget === null ? "" : widget[1] || "";
  }
  /** @param {XMLHttpRequest} request */
  function keepUnsurePost(request) {
    if (request.composeuiCanceled) {
      /* the user stopped it: nothing to tell, but the later posts must not wait for it */
      canceledPosts.add(String(request.composeuiPost));
      unsurePosts.set(/** @type {number} */ (request.composeuiPost), "");
      return;
    }
    tellSoon();
    if (request.composeuiTyped) return;
    var widget = postsUnderWay.get(request) || "";
    var shown = document.getElementById(widget);
    /* a dialog still open, its own or a field's list of files: swapping it would take the focus,
       and a name typed there */
    if (shown !== null && (shown.matches("dialog[open]")
      || shown.querySelector("dialog[open]") !== null)) widget = "";
    unsurePosts.set(/** @type {number} */ (request.composeuiPost), widget);
  }
  document.addEventListener("htmx:before:request", function (event) {
    var ctx = event.detail.ctx;
    var request = ctx.xhr;
    if (request.composeuiPost !== undefined) {
      var widget = widgetOf(ctx.request.action);
      postsUnderWay.set(request, widget);
      askingPolls.forEach(function (changed) { changed.add(widget); });
      request.addEventListener("loadend", function () { postsUnderWay.delete(request); });
    }
    if (ctx.element.id !== "cui-jobs" || unsurePosts.size === 0) return;
    var named = Array.from(unsurePosts).slice(0, MAX_NAMED_POSTS);
    askingPolls.set(request, new Set(postsUnderWay.values()));
    ctx.request.headers["X-ComposeUI-Failed"] = named.map(function (post) {
      return post[0] + (post[1] === "" ? "" : "=" + post[1]);
    }).join(",");
    request.addEventListener(ANSWER_SHOWN, function () {
      askingPolls.delete(request);
      /* another answer, such as an error of a proxy: the next poll names them again */
      var missed = request.getResponseHeader("X-ComposeUI-Missed");
      if (missed === null) return;
      named.forEach(function (post) { unsurePosts.delete(post[0]); });
      if (lostAnswers.size > 0) askLater();
      var isLost = missed.split(",").some(function (post) {
        return post !== "" && !canceledPosts.delete(post);
      });
      if (isLost) showConnection("missed");
    });
  });
  /* The toast that says so (`connection_notice`). A page that the user leaves fails its requests
     too, and the network can fail for a moment: the first message waits a little. */
  var NO_ANSWER_MS = 1000;
  /** @type {number | undefined} */
  var noAnswerTimer;
  /** @type {{toast: Element, message: string, post: number} | null} the toast shown, and the
      last post as it showed */
  var connection = null;
  /* A page that nobody acts on says so too, such as one that shows a job: its own asks failed this
     many times in a row, about 8 s (`POLL_RETRY_MS`). A change of network or a quick restart of the
     server is most often shorter. */
  var MAX_FAILED_ASKS = 5;
  var failedAsks = 0;
  /** whether the user closed the toast since the last answer: they know of this cut */
  var isCutKnown = false;
  function noteFailedAsk() {
    failedAsks += 1;
    if (failedAsks >= MAX_FAILED_ASKS) tellOutOfDate();
  }
  /* an ask that waits this long says so too: a network that stops without a word fails no request
     for minutes. A callback that holds the session for as long looks the same, and what the page
     shows can be out of date then too. */
  var SILENT_ASK_MS = 30000;
  /** @param {XMLHttpRequest} request an ask of the page's own, about to leave */
  function watchAsk(request) {
    /** @type {number | undefined} */
    var timer;
    function wait() {
      window.clearTimeout(timer);
      timer = window.setTimeout(tellOutOfDate, SILENT_ASK_MS);
    }
    wait();
    /* a large answer on its way is no silence */
    request.addEventListener("progress", wait);
    request.addEventListener("loadend", function () { window.clearTimeout(timer); });
  }
  function tellOutOfDate() {
    /* a toast shown, or about to (`tellSoon`), says more: an action can be lost */
    var isToldOfPost = connection !== null || noAnswerTimer !== undefined;
    if (!isToldOfPost && !isCutKnown) showConnection("not-up-to-date");
  }
  function tellSoon() {
    if (noAnswerTimer !== undefined) return;
    noAnswerTimer = window.setTimeout(function () {
      noAnswerTimer = undefined;
      showConnection("no-answer");
    }, NO_ANSWER_MS);
  }
  function hideConnection() {
    window.clearTimeout(noAnswerTimer);
    noAnswerTimer = undefined;
    closeConnection();
  }
  function closeConnection() {
    if (connection !== null) connection.toast.remove();
    connection = null;
  }
  /** @param {string} message */
  function showConnection(message) {
    var kept = document.querySelector("#cui-connection > div");
    if (kept === null) return;
    hideConnection();
    var toast = /** @type {Element} */ (kept.cloneNode(true));
    toast.querySelectorAll("[data-notice]").forEach(function (text) {
      if (/** @type {HTMLElement} */ (text).dataset.notice !== message) text.remove();
    });
    /** @type {Element} */ (toast.querySelector("[data-close-connection]"))
      .addEventListener("click", function () {
        isCutKnown = message !== "missed";
        closeConnection();
      });
    connection = {toast: toast, message: message, post: postNumber};
    placeConnection();
  }
  /* puts the toast in the dialog on top, if any: the rest of the page is inert. Its backdrop
     covers the window's corner, under the pointer or not. Again at each dialog that opens or
     closes. */
  function placeConnection() {
    if (connection === null) return;
    var top = document.elementFromPoint(0, 0);
    var holder = top === null ? null : top.closest("dialog:modal");
    if (holder === null) holder = document.body;
    if (connection.toast.parentNode !== holder) holder.append(connection.toast);
  }
  /** An answer came: the server is back. Once it handled a later post, the user went on.
      @param {number} post its number; 0 for none */
  function noteAnswer(post) {
    failedAsks = 0;
    isCutKnown = false;
    if (connection === null || connection.message !== "missed" || post > connection.post) {
      hideConnection();
    }
  }
  /* Save and Save As submit a form, which carries no header: its fields carry the same */
  document.addEventListener("submit", function (event) {
    var form = /** @type {HTMLFormElement} */ (event.target);
    if (form.id !== "cui-save") return;
    saving = "submitted";
    postTypedTexts(); /* this post doesn't go through htmx */
    postNumber += 1;
    savePost = postNumber;
    window.clearInterval(saveTimer);
    saveTimer = window.setInterval(checkSaveAnswered, SAVE_CHECK_MS);
    endSave();
    endSave = showFileProgress("saving", "");
    var fields = /** @type {HTMLFormControlsCollection & {page: HTMLInputElement,
      post: HTMLInputElement}} */ (form.elements);
    fields.page.value = PAGE_ID;
    fields.post.value = String(postNumber);
  });
  /* The page's own dialog during a long Open or Save (`file_progress`): the server's answer comes
     once the work is over. As on Qt and Textual, it shows once the work has taken a moment, and
     keeps the user from changing a study that another one replaces. */
  var FILE_WAIT_MS = 300;
  /** Show the dialog soon, until the function that it returns is called.
      @param {"opening" | "saving"} kind @param {string} name the file's
      @param {XMLHttpRequest} [upload] what Cancel stops, while the file leaves
      @returns {() => void} */
  function showFileProgress(kind, name, upload) {
    /** @type {HTMLDialogElement | null} */
    var dialog = null;
    var isSent = upload === undefined;
    var part = 0;
    function draw() {
      if (dialog === null) return;
      var bar = /** @type {HTMLProgressElement} */ (dialog.querySelector("progress"));
      if (isSent) bar.removeAttribute("value");
      else bar.value = part;
      var stop = /** @type {HTMLButtonElement} */ (dialog.querySelector("[data-stop]"));
      stop.disabled = isSent;
      stop.hidden = upload === undefined;
    }
    function cancel() {
      if (kind === "saving") {
        end();
      } else if (!isSent && upload !== undefined) {
        upload.composeuiCanceled = true;
        upload.abort();
      }
    }
    var timer = window.setTimeout(function () {
      var kept = /** @type {HTMLElement} */ (document.getElementById("cui-file-progress"));
      var template = /** @type {Element} */ (kept.querySelector("dialog"));
      dialog = /** @type {HTMLDialogElement} */ (template.cloneNode(true));
      var text = /** @type {string} */ (kept.dataset[kind]).replace("{name}", function () {
        return name;
      });
      dialog.setAttribute("aria-label", text);
      document.body.append(dialog);
      dialog.addEventListener("cancel", cancel);
      dialog.querySelectorAll("button").forEach(function (button) {
        button.addEventListener("click", cancel);
      });
      /* the browser tells nothing of a Save that it stopped, whose answer never comes: only the
         user can then leave the dialog. Closed too soon, it loses nothing: the later posts wait
         for Save's */
      /** @type {HTMLElement} */ (dialog.querySelector("[data-leave]")).hidden = kind !== "saving";
      draw();
      dialog.showModal();
      /** @type {Element} */ (dialog.querySelector("p")).textContent = text;
      placeConnection();
    }, FILE_WAIT_MS);
    if (upload !== undefined) {
      upload.upload.addEventListener("progress", function (event) {
        part = event.lengthComputable ? event.loaded / event.total : 0;
        draw();
      });
      /* all sent: the server opens it now, which nothing stops */
      upload.upload.addEventListener("load", function () {
        isSent = true;
        draw();
      });
    }
    function end() {
      window.clearTimeout(timer);
      if (dialog === null) return;
      dialog.close(); /* gives the focus back, which its removal alone would not */
      dialog.remove();
      dialog = null;
      placeConnection();
    }
    return end;
  }
  /* The study that Open sent and that the server asks about, e.g. to discard the changes: the
     answer to its question opens it. */
  /** @type {{name: string, question: string} | null} */
  var askedStudy = null;
  document.addEventListener("htmx:before:request", function (event) {
    var ctx = event.detail.ctx;
    var request = ctx.xhr;
    if (ctx.request.method !== "POST") return;
    var values = /** @type {FormData | URLSearchParams} */ (ctx.request.body);
    var path = ctx.request.action;
    var isUpload = path === "/_composeui/state";
    var name = "";
    if (isUpload) {
      var file = values.get("file");
      if (!(file instanceof File)) return; /* its name alone, over the limit */
      name = file.name;
    } else if (askedStudy !== null && widgetOf(path) === askedStudy.question) {
      name = askedStudy.name;
      askedStudy = null; /* answered: New asks its own question in the same dialog */
      if (values.get("event") !== "accept") return; /* opens nothing */
    } else {
      return;
    }
    var end = showFileProgress("opening", name, isUpload ? request : undefined);
    /* before the answer shows, which can open a question */
    request.addEventListener("readystatechange", function () {
      if (request.readyState === XMLHttpRequest.DONE) end();
    });
    request.addEventListener(ANSWER_SHOWN, function () {
      var question = document.querySelector("dialog[data-guards-study]:not([hidden])");
      askedStudy = question === null ? null : {name: name, question: question.id};
    });
  });
  /* the triggers htmx would filter: Enter, Escape, and `activate` (a click, or Enter, not
     from a field, a button or a cell that a script edits, which take their own) for a table's rows. Captured, so they
     come before the keydown's own handlers, as htmx's filters did. */
  document.addEventListener("keydown", function (event) {
    var target = /** @type {Element} */ (event.target);
    if (event.key === "Enter") dispatch(target, "enter-key");
    else if (event.key === "Escape") dispatch(target, "escape-key");
    if (event.key === "Enter" &&
        target.closest("input,select,button,[data-own-events]") === null) {
      dispatch(target, "activate");  // then `tables.js` activates a table's row
    }
  }, true);
  /** @param {EventTarget} target @param {string} type @param {object} [detail] */
  function dispatch(target, type, detail) {
    target.dispatchEvent(new CustomEvent(type, { bubbles: true, detail: detail }));
  }
  /* a dialog's button closes it first, so the focus returns where it was, then posts its
     answer. A dialog Escape mustn't dismiss stays open: the browser lets its `cancel` be
     refused only once per user action, then closes it anyway on the next Escape, and the
     page opens it again, still shown on the server (neither event bubbles). */
  document.addEventListener("click", function (event) {
    var target = /** @type {Element} */ (event.target);
    if (target.closest("input,select,button,[data-cui-link],[data-own-events]") === null) {
      dispatch(target, "activate", {extended: event.shiftKey});
    }
    var closing = target.closest("[data-close-dialog]");
    if (closing !== null) /** @type {HTMLDialogElement} */ (closing.closest("dialog")).close();
  }, true);
  document.addEventListener("cancel", function (event) {
    if ("keepOpen" in /** @type {HTMLElement} */ (event.target).dataset) event.preventDefault();
  }, true);
  document.addEventListener("close", function (event) {
    var dialog = /** @type {HTMLDialogElement} */ (event.target);
    // one swapped out, or swapped in closed by the server, is no longer this one shown
    if ("keepOpen" in dialog.dataset && dialog.isConnected && !dialog.hidden) dialog.showModal();
    placeConnection();
  }, true);
  /* a menu's item, or the Theme menu's choice, closes its dropdown (daisyUI's stays open
     while it has the focus) */
  document.addEventListener("click", function (event) {
    var target = /** @type {Element} */ (event.target);
    var option = /** @type {HTMLElement | null} */ (target.closest("[data-theme-option]"));
    if (option !== null) setTheme(/** @type {string} */ (option.dataset.themeOption));
    if (option !== null || target.closest("[data-close-dropdown]") !== null) {
      /** @type {HTMLElement} */ (document.activeElement).blur();
    }
  });
  /* and so does Escape, in any of daisyUI's dropdowns that the focus holds open: a menu or a
     drop-down list. Not in a popover's, which the browser closes on Escape itself. */
  document.addEventListener("keydown", function (event) {
    if (event.key !== "Escape" || event.defaultPrevented) return;
    var target = /** @type {HTMLElement} */ (event.target);
    if (target.closest(".dropdown:not([popover])") === null) return;
    target.blur();
    event.preventDefault();  /* nor does a search field clear its text */
  });
  /* a combobox with a search (`WebComboBoxRenderer`): the arrow keys move from its search
     field through its choices (Escape closes it, as any dropdown). Enter in the field posts
     its text, by which the server picks: the choices shown can be those of an older text. */
  document.addEventListener("keydown", function (event) {
    var target = /** @type {HTMLElement} */ (event.target);
    var picker = target.closest("[data-picker]");
    if (picker === null) return;
    var search = /** @type {HTMLInputElement} */ (picker.querySelector('input[type="search"]'));
    var options = /** @type {HTMLButtonElement[]} */ (
      Array.from(picker.querySelectorAll('[role="option"]:not([disabled])'))
    );
    var at = options.indexOf(/** @type {HTMLButtonElement} */ (target));
    if (event.key === "ArrowDown" && (target === search || at >= 0)) {
      var next = options[at + 1];
      if (next !== undefined) next.focus();
    } else if (event.key === "ArrowUp" && at >= 0) {
      /** @type {HTMLElement} */ (at === 0 ? search : options[at - 1]).focus();
    } else if (event.key === "Enter" && target === search) {
      htmx.trigger(/** @type {Element} */ (picker.querySelector("[data-pick]")), "pick");
    } else {
      return;
    }
    event.preventDefault();
  });
  /* that pick closes the list once answered, unless nothing was found. The combobox is looked
     for by its id: the answer may have swapped it whole. */
  document.addEventListener("htmx:finally:request", function (event) {
    var id = event.detail.ctx.element.dataset.pick;
    if (id === undefined || event.detail.ctx.xhr.status !== 200) return;
    var picker = document.getElementById(id);
    var focused = /** @type {HTMLElement} */ (document.activeElement);
    if (picker === null || !picker.contains(focused)) return;
    if (picker.querySelector('[role="option"]') !== null) focused.blur();
  });
  /* such a combobox reports its list opened (`opened`) as the focus comes into it from
     outside, not as htmx gives the focus back to an element swapped in it, as the list
     stays open then. So the lists open are kept by id, and one is closed once the focus is
     out of it: after it leaves, or after a swap that took its element away. */
  /** @type {Set<string>} */
  var openPickers = new Set();
  document.addEventListener("focusin", function (event) {
    var picker = /** @type {Element} */ (event.target).closest("[data-picker]");
    if (picker === null || openPickers.has(picker.id)) return;
    openPickers.add(picker.id);
    htmx.trigger(picker, "list-opened");
  });
  function closePickersLeft() {
    openPickers.forEach(function (id) {
      var picker = document.getElementById(id);
      if (picker === null || !picker.contains(document.activeElement)) openPickers.delete(id);
    });
  }
  /* after the swap that may give the focus back, which runs within the same task */
  document.addEventListener("focusout", function () { setTimeout(closePickersLeft, 0); });
  document.addEventListener(PARTS_SWAPPED, closePickersLeft);
  /* a menu button's or a drop-down list's list opens under it, from its left edge
     (daisyUI's dropdowns never flip): where the window is too narrow for it, e.g. a button
     at a row's end on a phone, it opens from the button's right edge instead. A list wider
     than its button, which that would push past the window's left edge, moves left only as
     far as the window needs. Measured at each opening, from the left edge first: the window
     can have changed since. */
  document.addEventListener("focusin", function (event) {
    var dropdown = /** @type {Element} */ (event.target).closest("[data-fit-dropdown]");
    if (dropdown === null) return;
    var list = /** @type {HTMLElement} */ (dropdown.querySelector(".dropdown-content"));
    /* the list's edges from the dropdown's and its offset, without the scale that daisyUI's
       opening animates from */
    var start = dropdown.getBoundingClientRect().left;
    dropdown.classList.remove("dropdown-end");
    list.style.left = "";
    var width = document.documentElement.clientWidth;
    var left = start + list.offsetLeft;
    var overflow = left + list.offsetWidth - width;
    if (overflow <= 0) return;
    dropdown.classList.add("dropdown-end");
    if (start + list.offsetLeft >= 0) return;
    dropdown.classList.remove("dropdown-end");
    list.style.left = -Math.min(overflow, left) + "px";
  });
  /* one poll of the jobs at a time: another answer, such as Stop's, or a Save can bring a new
     poller while a poll is under way. It takes its place once that poll's answer came, or
     failed: two polls under way could answer in another order, the older text shown last.
     Of it and that answer's own poller, the one that asks sooner stays: either answer can be
     the older one, and its wait too long for what runs now. One that asks nothing isn't
     kept: that answer's poller, if it asks, does so once more. */
  var isPolling = false;
  /** @type {string | null} the poller that waits for the answer to the poll under way */
  var nextPoller = null;
  /* asks for what Save's action changed, as the user's own request; the answer brings the poller
     that the jobs need */
  var POLLER_AT_ONCE = '<div id="cui-jobs" data-asks hx-get="/_composeui/jobs" hx-trigger="load"'
    + ' hx-swap="outerHTML" hidden></div>';
  /* how long the page waits, after a poll or another request that failed, to ask again: as long
     as the page is open, since nothing else says that the network or the server is back */
  var POLL_RETRY_MS = 2000;
  /**
   * @param {string | null} poller
   * @returns {number} the milliseconds that it waits, or Infinity if it asks nothing
   */
  function pollerWait(poller) {
    if (poller === null || poller.indexOf("hx-get") < 0) return Infinity;
    var delay = /load delay:(\d+)ms/.exec(poller);
    return delay === null ? 0 : Number(delay[1]);
  }
  /** @returns {number} what `pollerWait` gives for the page's own poller, Infinity if it waits for
      the stream */
  function shownWait() {
    var shown = document.getElementById("cui-jobs");
    return shown === null || isHeld() ? Infinity : pollerWait(shown.outerHTML);
  }
  /** @param {string} poller */
  function showPoller(poller) {
    var shown = document.getElementById("cui-jobs");
    if (isPolling) nextPoller = poller;
    else if (shown !== null) {
      htmx.swap({text: poller, swap: "outerHTML", target: shown, sourceElement: shown});
    }
  }
  /* A poller that asks for what a lost answer brought. One that only follows other sessions
     (`follows_only`) stays so: its asks don't keep the session alive. */
  /* `data-asks`: the page's own, which asks even while a stream says when to (`isStreamLive`) */
  /** @param {string} trigger */
  function asker(trigger) {
    var shown = document.getElementById("cui-jobs");
    var url = shown !== null && shown.getAttribute("hx-get") || "/_composeui/jobs";
    return '<div id="cui-jobs" data-asks hx-get="' + url + '" hx-trigger="' + trigger
      + '" hx-swap="outerHTML" hidden></div>';
  }
  /* how long after a request failed the server can still take it: a post waits for the one
     before it, which may never come (`ORDER_TIMEOUT`, 2 s) */
  var SERVED_LATE_MS = 2500;
  /** until when a poll can leave before the server took a request that failed */
  var isUnsureUntil = 0;
  /** whether an answer is missing: the page then asks without waiting for the stream, which can't
      know it */
  var isMissingAnswer = false;
  /* asks in a while, unless the page asks sooner by itself */
  function askLater() {
    isUnsureUntil = performance.now() + SERVED_LATE_MS;
    isMissingAnswer = true;
    var wait = isPolling ? pollerWait(nextPoller) : shownWait();
    if (wait > POLL_RETRY_MS) showPoller(asker("load delay:" + POLL_RETRY_MS + "ms"));
  }
  document.addEventListener("htmx:before:request", function (event) {
    var element = event.detail.ctx.element;
    if (element.id !== "cui-jobs") return;
    var request = event.detail.ctx.xhr;
    isPolling = true;
    isTold = false;
    watchAsk(request);
    var sentAt = performance.now();
    request.addEventListener("loadend", function () {
      var poller = nextPoller;
      askedAt = performance.now();
      restMs = Math.min(Math.round(askedAt - sentAt), MAX_REST_MS);
      isPolling = false;
      nextPoller = null;
      // no answer (0), or an error of the server or of a proxy before it: an element asks
      // once, and the server, which believes that the page still asks, sends no other poller
      var failed = request.status === 0 || request.status >= 400;
      // or before the server took a request that failed, also while this poll was under way
      var isTooSoon = sentAt < isUnsureUntil;
      isMissingAnswer = failed || isMissingAnswer && isTooSoon;
      if (isUnanswered(request)) noteFailedAsk();
      if (failed && pollerWait(poller) > POLL_RETRY_MS) {
        element.setAttribute("hx-trigger", "load delay:" + POLL_RETRY_MS + "ms");
        poller = element.outerHTML;
      } else if (isTooSoon && pollerWait(poller) > POLL_RETRY_MS) {
        poller = asker("load delay:" + POLL_RETRY_MS + "ms");
      }
      // the same element once a poll failed: it asked already
      var wait = document.getElementById("cui-jobs") === element ? Infinity : shownWait();
      if (poller !== null && pollerWait(poller) < wait) showPoller(poller);
    });
  });
  document.addEventListener(BEFORE_PART, function (event) {
    var poller = event.detail.fragment.querySelector("#cui-jobs");
    if (poller === null) return;
    // the answer to the poll under way can be the older or the newer of the two. A poll too soon
    // brings the right wait, one too late leaves a job's changes unseen
    var wait = isPolling ? pollerWait(nextPoller) : shownWait();
    var asksSooner = pollerWait(poller.outerHTML) < wait;
    if (isPolling || !asksSooner) event.preventDefault();
    if (isPolling && asksSooner) nextPoller = poller.outerHTML;
  });
  /* The stream of `push.py`: the server says when something changed, and the page asks at once.
     Its poller says whether to open one (`data-stream`). Once the first message came, the pollers
     of the server wait for it instead of their delay. They ask again by themselves as soon as the
     stream ends, or says nothing for a while, such as behind a proxy that keeps the messages.
     Not in a hidden tab: a browser opens few connections to one server, for all its tabs. */
  var STREAM_SILENCE_MS = 30000;  /* twice `BEAT_SECONDS` */
  var STREAM_RETRY_MS = 30000;
  var MAX_STREAM_RETRY_MS = 300000;
  /** @type {HTMLElement | null} */
  var stream = null;
  var isStreamLive = false;
  var streamRetryMs = STREAM_RETRY_MS;
  /** when the page can open a stream again, after one that ended */
  var streamRetryAt = 0;
  /** @type {ReturnType<typeof setTimeout> | undefined} */
  var streamTimer;
  var sseLoader = newLoader();
  var hasStreams = false;
  /** @type {Element | null} the poller that waits for the stream */
  var heldPoller = null;
  function isHeld() {
    return heldPoller !== null && heldPoller === document.getElementById("cui-jobs");
  }
  /* A page whose views take long to draw asks less often: it leaves the server as much time
     between two asks as the last one took, up to the wait of a page without a stream
     (`DisplayDelay`). */
  var MAX_REST_MS = 300;
  var restMs = 0;
  /** when the last ask ended */
  var askedAt = 0;
  /** whether the stream told of a change since the last ask left: the next poller asks then,
      whichever it is, as a response's can replace the one that `askIn` made */
  var isTold = false;
  /** @param {number} wait */
  function askIn(wait) {
    var shown = document.getElementById("cui-jobs");
    /* one that asks nothing: the page left, or says that it no longer follows the others */
    if (shown === null || !shown.hasAttribute("hx-get")) return;
    showPoller(asker(wait === 0 ? "load" : "load delay:" + wait + "ms"));
  }
  document.addEventListener("htmx:config:request", function (event) {
    var element = event.detail.ctx.element;
    if (!isStreamLive || element.id !== "cui-jobs" || element.dataset.asks !== undefined
      || isTold || isMissingAnswer) return;
    heldPoller = element;
    event.preventDefault();
  });
  function syncStream() {
    var poller = document.getElementById("cui-jobs");
    /* the answer to the page's own ask brings the poller that tells */
    if (!document.hidden && poller !== null && poller.dataset.asks !== undefined) return;
    if (document.hidden || poller === null || poller.dataset.stream === undefined) closeStream();
    else if (stream === null && performance.now() >= streamRetryAt) openStream();
  }
  function openStream() {
    if (!hasStreams) {
      loadLibrary(sseLoader, /** @type {string} */ (PAGE_SCRIPT.dataset.sse), function () {
        hasStreams = true;
        syncStream();
      });
      return;
    }
    clearTimeout(streamTimer);
    stream = document.createElement("div");
    stream.id = "cui-push";
    stream.setAttribute("hx-sse:connect", "/_composeui/events");
    /* the page opens another one itself (`streamEnded`) */
    stream.setAttribute("hx-config", "sse.reconnect:false sse.pauseOnBackground:false");
    pageEnd.append(stream);
    streamTimer = setTimeout(streamEnded, STREAM_SILENCE_MS);
    htmx.process(stream);
  }
  function closeStream() {
    var closed = stream;
    if (closed === null) return;
    stream = null;
    isStreamLive = false;
    clearTimeout(streamTimer);
    /* the request still without an answer, as behind a proxy that keeps it, then the one under way:
       each holds one of the browser's few connections */
    htmx.trigger(closed, "htmx:abort");
    htmx.swap({text: "", swap: "delete", target: closed, sourceElement: closed});
    if (isHeld()) askIn(0);
  }
  function streamEnded() {
    closeStream();
    streamRetryAt = performance.now() + streamRetryMs;
    streamTimer = setTimeout(syncStream, streamRetryMs);
    streamRetryMs = Math.min(streamRetryMs * 2, MAX_STREAM_RETRY_MS);
  }
  document.addEventListener("htmx:sse:close", function (event) {
    if (stream !== null && event.target === stream) streamEnded();
  });
  ["stream-opened", "stream-changed", "stream-beat"].forEach(function (name) {
    document.addEventListener(name, function (event) {
      if (stream === null || event.target !== stream) return;
      clearTimeout(streamTimer);
      streamTimer = setTimeout(streamEnded, STREAM_SILENCE_MS);
      if (name === "stream-opened") {
        isStreamLive = true;
        streamRetryMs = STREAM_RETRY_MS;
      }
      /* as it opens too: something can have changed since the page's last ask */
      if (name !== "stream-beat") {
        isTold = true;
        /* the rest of an ask under way starts once it ends */
        askIn(isPolling ? restMs
          : Math.max(Math.round(askedAt + restMs - performance.now()), 0));
      }
    });
  });
  document.addEventListener("visibilitychange", function () {
    streamRetryAt = 0;
    syncStream();
  });
  /* a drop-down list swapped while the focus is in it, e.g. a multi-combobox whose choice the
     app changed: it's open only while the focus is in it, and htmx gives the focus back to
     the element of the same id, which a closed list hides. So the new list is open
     from the swap until it settles. */
  document.addEventListener(BEFORE_PART, function (event) {
    var field = document.activeElement;
    if (field === null || field.id === "") return;
    var shown = field.closest(".dropdown");
    var swapped = event.detail.fragment.querySelector("#" + CSS.escape(field.id));
    var dropdown = /** @type {HTMLElement | null} */ (
      swapped === null ? null : swapped.closest(".dropdown")
    );
    if (shown === null || dropdown === null) return;
    dropdown.classList.add("dropdown-open");
    dropdown.dataset.keptOpen = "";
  });
  /* a map comes without the parts that the page has, such as its points' places
     (`WebMapRenderer`): those of the map shown go in the new one, also before `maps.js` loads */
  document.addEventListener(BEFORE_PART, function (event) {
    if (event.defaultPrevented) return;
    event.detail.target.querySelectorAll("[data-map-part]").forEach(function (part) {
      var name = "-" + part.getAttribute("data-map-part");
      var figure = event.detail.fragment.querySelector(
        "#" + CSS.escape(part.id.slice(0, -name.length)));
      if (figure === null || figure.querySelector("[data-map]") === null) return;
      if (figure.querySelector("#" + CSS.escape(part.id)) === null) figure.append(part);
    });
  });
  /* a chart's points come with what changed since those that the page has (`WebChartRenderer`),
     which the new element then leads to: `charts.js` reads them, perhaps after several swaps */
  document.addEventListener(BEFORE_PART, function (event) {
    if (event.defaultPrevented) return;
    var fragment = event.detail.fragment;
    var target = event.detail.target;
    var selector = "[data-chart-points][data-from]";
    var parts = /** @type {HTMLElement[]} */ (Array.from(fragment.querySelectorAll(selector)));
    parts.forEach(function (part) {
      var shown = document.getElementById(part.id);
      if (shown !== null && target.contains(shown)) part.chartPointsBefore = shown;
    });
  });
  /* a part that scrolls under its view's `max_height`, such as a table's frame or a tree's
     lists (`data-keep-scroll`): a swap replaces it with an element scrolled to its top, so the
     new one takes the old one's scroll, where the user left it. Unless its key, the
     attribute's value, changed: a tree's key is its search, and the nodes of another search
     show from their top. */
  /** @type {Map<string, {top: number, key: string}>} each such part's scroll and key, by its
      id, while it is swapped */
  var keptScrolls = new Map();
  document.addEventListener(BEFORE_PART, function (event) {
    var target = event.detail.target;
    var parts = Array.from(target.querySelectorAll("[data-keep-scroll]"));
    if (target.matches("[data-keep-scroll]")) parts.push(target);
    parts.forEach(function (part) {
      var key = /** @type {HTMLElement} */ (part).dataset.keepScroll || "";
      if (part.id !== "") keptScrolls.set(part.id, { top: part.scrollTop, key: key });
    });
  });
  document.addEventListener(PARTS_SWAPPED, function () {
    keptScrolls.forEach(function (kept, id) {
      var part = document.getElementById(id);
      if (part !== null && part.dataset.keepScroll === kept.key) part.scrollTop = kept.top;
    });
    keptScrolls.clear();
  });
  /* once the swap settled, with the focus back in the list kept open above: its focus alone keeps
     it open again. It is the swapped element or in it, such as in an expander whose title
     changed: htmx sends the event to the swapped element, not to those in it. */
  document.addEventListener("htmx:after:settle", function (event) {
    var swapped = event.target;
    if (!(swapped instanceof Element)) return;
    var lists = Array.from(swapped.querySelectorAll("[data-kept-open]"));
    if (swapped.matches("[data-kept-open]")) lists.push(swapped);
    lists.forEach(function (list) {
      list.classList.remove("dropdown-open");
      list.removeAttribute("data-kept-open");
    });
  });
  /* a search of a table or a tree shows its clear button while it holds text (see
     `WebFilterBarRenderer` and `WebTreeRenderer`); the button empties it, and its `search`
     event posts it at once, as Escape does in the browsers that clear the field on it */
  /** @param {HTMLInputElement} field */
  function showClearButton(field) {
    if (!("search" in field.dataset)) return;
    var button = /** @type {HTMLElement | null} */ (
      field.parentElement && field.parentElement.querySelector("[data-clear-search]")
    );
    if (button !== null) button.hidden = field.value === "";
  }
  document.addEventListener("input", function (event) {
    showClearButton(/** @type {HTMLInputElement} */ (event.target));
  });
  document.addEventListener("click", function (event) {
    var button = /** @type {Element} */ (event.target).closest("[data-clear-search]");
    if (button === null) return;
    var field = /** @type {HTMLInputElement} */ (
      /** @type {HTMLElement} */ (button.parentElement).querySelector("[data-search]")
    );
    field.value = "";
    /** @type {HTMLElement} */ (button).hidden = true;
    field.focus();
    /* a table's posts as a field typed in does */
    if ("typedText" in field.dataset) field.dispatchEvent(new Event("input", {bubbles: true}));
    field.dispatchEvent(new Event("search", {bubbles: true}));
  });
  /* a slider's value follows its handle while it is dragged: the server only hears of the
     moves once the handle rests, and its answer never swaps the slider back */
  /** @param {HTMLInputElement} slider */
  function showSliderMove(slider) {
    var output = /** @type {HTMLOutputElement} */ (
      /** @type {HTMLElement} */ (slider.parentElement).querySelector("output")
    );
    /* the same decimals at every step: the browser writes 1 for 1.0 */
    output.value = Number(slider.value).toFixed(
      Number(slider.dataset.decimals),
    );
    /* the fill up to the handle, as a part of the track (`.cui-slider`) */
    if ("filled" in slider.dataset) {
      var span = Number(slider.max) - Number(slider.min);
      var part = span > 0 ? (Number(slider.value) - Number(slider.min)) / span : 0;
      slider.style.setProperty("--slider-fill", String(part));
    }
  }
  /* a range slider's handles, two range inputs on one track: the one dragged stops on the
     other, and the fill and the ends follow, as for a slider */
  /** @param {HTMLInputElement} input */
  function showRangeMove(input) {
    var track = /** @type {HTMLElement} */ (input.parentElement);
    var low = /** @type {HTMLInputElement} */ (track.querySelector('[data-range-end="low"]'));
    var high = /** @type {HTMLInputElement} */ (track.querySelector('[data-range-end="high"]'));
    if (Number(low.value) > Number(high.value)) {
      input.value = input === low ? high.value : low.value;
    }
    track.style.setProperty("--range-low", low.value);
    track.style.setProperty("--range-high", high.value);
    var isLowOnTop = low.value === high.value && Number(low.value) > Number(low.max) / 2;
    track.toggleAttribute("data-low-on-top", isLowOnTop);
    var texts = [low, high].map(function (end) {
      var value = Number(track.dataset.first) + Number(end.value) * Number(track.dataset.step);
      var text = value.toFixed(Number(track.dataset.decimals));
      end.setAttribute("aria-valuetext", text);
      return text;
    });
    var output = /** @type {HTMLOutputElement} */ (
      /** @type {HTMLElement} */ (track.parentElement).querySelector("output")
    );
    output.value = texts.join(" \u2013 ");
  }
  /** @param {HTMLInputElement} input a slider's handle, or another field: nothing to show */
  function showMove(input) {
    if ("slider" in input.dataset) showSliderMove(input);
    else if ("rangeEnd" in input.dataset) showRangeMove(input);
  }
  document.addEventListener("input", function (event) {
    showMove(/** @type {HTMLInputElement} */ (event.target));
  });
  /* the date fields' calendar, Cally's `<calendar-date>`: the page loads it only once it
     shows its first date field, from a swap too, as it does uPlot */
  var callyLoader = newLoader();
  function loadCalendars() {
    if (document.querySelector("calendar-date") === null) return;
    loadLibrary(callyLoader, /** @type {string} */ (PAGE_SCRIPT.dataset.cally), null, "module");
  }
  /* a date field's calendar (see `WebDateInputRenderer`), a popover its button opens: it
     names the months and days in the page's language, and starts on the date, focused,
     so the arrows move from it. Opened before Cally has loaded, it waits for it to draw
     the days: the language as an attribute, which the element keeps once Cally defines
     it, unlike a property set before then. The date picked closes it, the button taking the focus
     back, once its `change` has posted it: the server swaps the field back showing it. */
  document.addEventListener("toggle", function (event) {
    var target = /** @type {HTMLElement} */ (event.target);
    /** @type {(HTMLElement & {updated?: Promise<unknown>}) | null | undefined} */
    var calendar = target.querySelector && target.querySelector("[data-date-calendar]");
    var opened = /** @type {ToggleEvent} */ (event).newState === "open";
    if (calendar === null || calendar === undefined || !opened) return;
    var shown = calendar;
    var language = document.documentElement.lang;
    if (language) calendar.setAttribute("locale", language);
    customElements.whenDefined("calendar-date").then(function () {
      return shown.updated;  // its days drawn, which it focuses
    }).then(function () {
      if (target.matches(":popover-open")) shown.focus();
    });
  }, true);
  document.addEventListener("change", function (event) {
    var target = /** @type {HTMLElement} */ (event.target);
    if (!("dateCalendar" in target.dataset)) return;
    var popover = /** @type {HTMLElement} */ (target.closest("[popover]"));
    popover.hidePopover();
    var button = document.getElementById(/** @type {string} */ (popover.dataset.dateButton));
    /** @type {HTMLElement} */ (button).focus();
  }, true);
  /* a file path field's "…" button opens the browser's file picker, a hidden file input
     beside it, which uploads the file picked (see `WebFilePathInputRenderer`) */
  document.addEventListener("click", function (event) {
    var button = /** @type {Element} */ (event.target).closest("[data-file-browse]");
    if (button === null || button.getAttribute("aria-disabled") === "true") return;
    var parent = /** @type {HTMLElement} */ (button.parentElement);
    /** @type {HTMLInputElement} */ (parent.querySelector('input[type="file"]')).click();
  });
  /* a file upload's drop area (see `WebFileUploadRenderer`): the files dropped on it, and
     those of a folder dropped, of the input's types, go in its hidden input, which sends
     them as it sends a choice: the same post, checks and "Uploading..." text. A folder's
     reading stops at the first limit it passes, which the page then names. The area
     takes no drop while disabled, while its files go, or while it reads a folder. On a page
     that holds an area, a drop beside it opens nothing: the browser would leave the page. */
  /** @param {EventTarget | null} target */
  function dropArea(target) {
    return target instanceof Element
      ? /** @type {HTMLElement | null} */ (target.closest("[data-drop-area]"))
      : null;
  }
  /** @param {HTMLElement} area */
  function areaInput(area) {
    return /** @type {HTMLInputElement} */ (area.querySelector('input[type="file"]'));
  }
  /** @param {HTMLElement} area */
  function takesDrop(area) {
    var button = /** @type {Element} */ (area.querySelector("[data-file-browse]"));
    return !areaInput(area).disabled && button.getAttribute("aria-disabled") !== "true"
      && !area.hasAttribute("data-reading");
  }
  /** @param {Event} event */
  function draggedFiles(event) {
    var transfer = /** @type {DragEvent} */ (event).dataTransfer;
    return transfer !== null && Array.from(transfer.types).indexOf("Files") >= 0
      && document.querySelector("[data-drop-area]") !== null;
  }
  ["dragenter", "dragover"].forEach(function (type) {
    document.addEventListener(type, function (event) {
      if (!draggedFiles(event)) return;
      event.preventDefault();
      var area = dropArea(event.target);
      var takes = area !== null && takesDrop(area);
      /** @type {DataTransfer} */ (/** @type {DragEvent} */ (event).dataTransfer).dropEffect =
        takes ? "copy" : "none";
      if (area !== null && takes) area.setAttribute("data-drag-over", "");
    });
  });
  document.addEventListener("dragleave", function (event) {
    var area = dropArea(event.target);
    var into = /** @type {DragEvent} */ (event).relatedTarget;
    if (area !== null && !(into instanceof Node && area.contains(into))) {
      area.removeAttribute("data-drag-over");
    }
  });
  /**
   * What a drop gave: its files kept, the entries its folders held, the files' size, and the
   * first limit passed, which stops the reading, as the page names it to the route.
   * @typedef {{files: File[], entries: number, size: number, stop: string | null}} DropRead
   */
  /**
   * Read a folder and its folders into `read`, its own files first, in the order of their
   * names: their files of `types` (any if empty), never a hidden one. Stops at the first limit passed: the entries
   * read (`large_folder`), the files kept (`folder_too_many`), their size
   * (`folder_too_large`). Fails if an entry can't be read.
   * @param {FileSystemDirectoryEntry} folder
   * @param {string[]} types
   * @param {DropRead} read
   * @returns {Promise<void>}
   */
  function readFolder(folder, types, read) {
    var body = document.body.dataset;
    var reader = folder.createReader();
    /** @type {FileSystemEntry[]} */
    var entries = [];
    /** @returns {Promise<FileSystemEntry[]>} a reader gives its entries a part at a time */
    function readAll() {
      return new Promise(function (resolve, reject) {
        reader.readEntries(function (part) {
          read.entries += part.length;
          if (read.entries > Number(body.maxDropEntries)) read.stop = "large_folder";
          if (part.length === 0 || read.stop !== null) resolve(entries);
          else { entries = entries.concat(part); resolve(readAll()); }
        }, reject);
      });
    }
    return readAll().then(function (all) {
      /* its own files first, then its folders', as Qt and Textual give them */
      var shown = all.filter(function (entry) { return entry.name.charAt(0) !== "."; })
        .sort(function (a, b) {
          return a.isDirectory !== b.isDirectory ? (a.isDirectory ? 1 : -1)
            : a.name < b.name ? -1 : a.name > b.name ? 1 : 0;
        });
      return shown.reduce(function (/** @type {Promise<void>} */ previous, entry) {
        return previous.then(function () {
          if (read.stop !== null) return undefined;
          if (entry.isDirectory) {
            return readFolder(/** @type {FileSystemDirectoryEntry} */ (entry), types, read);
          }
          var name = entry.name.toLowerCase();
          var dot = name.lastIndexOf(".");
          if (types.length > 0 && (dot <= 0 || types.indexOf(name.slice(dot)) < 0)) {
            return undefined;
          }
          return new Promise(function (resolve, reject) {
            /** @type {FileSystemFileEntry} */ (entry).file(resolve, reject);
          }).then(function (file) {
            var kept = /** @type {File} */ (file);
            read.files.push(kept);
            read.size += kept.size;
            read.stop = read.files.length > Number(body.maxUploadFiles) ? "folder_too_many"
              : read.size > maxUpload() ? "folder_too_large" : null;
          });
        });
      }, Promise.resolve());
    });
  }
  /**
   * Put `files` in the area's input, which sends them; with `folder`, the folder that gave
   * them, named if it gave none, or if `refusal` stopped its reading. The area may have been
   * swapped while a folder was read.
   * @param {string} areaId
   * @param {File[]} files
   * @param {string | undefined} folder
   * @param {string | null} refusal
   */
  function dropFiles(areaId, files, folder, refusal) {
    var area = document.getElementById(areaId);
    if (area === null || !area.hasAttribute("data-drop-area")) return;
    area.removeAttribute("data-reading");
    if (!takesDrop(area)) return;
    var input = areaInput(area);
    var transfer = new DataTransfer();
    if (refusal === null) files.forEach(function (file) { transfer.items.add(file); });
    input.files = transfer.files;
    if (folder !== undefined) input.dataset.droppedFolder = folder;
    if (refusal !== null) input.dataset.droppedRefusal = refusal;
    input.dispatchEvent(new Event("change", { bubbles: true }));
  }
  document.addEventListener("drop", function (event) {
    if (!draggedFiles(event)) return;
    event.preventDefault();
    var area = dropArea(event.target);
    if (area === null) return;
    area.removeAttribute("data-drag-over");
    if (!takesDrop(area)) return;
    var transfer = /** @type {DataTransfer} */ (/** @type {DragEvent} */ (event).dataTransfer);
    /* read now: the drop's items are gone once this handler returns */
    var dropped = Array.from(transfer.items).filter(function (item) {
      return item.kind === "file";
    }).map(function (item) {
      return { entry: item.webkitGetAsEntry(), file: item.getAsFile() };
    });
    var areaId = area.id;
    if (!dropped.some(function (item) { return item.entry !== null && item.entry.isDirectory; })) {
      dropFiles(areaId, Array.from(transfer.files), undefined, null);
      return;
    }
    var types = (areaInput(area).accept || "").split(",").filter(Boolean);
    area.setAttribute("data-reading", "");
    /** @type {DropRead} */
    var read = { files: [], entries: 0, size: 0, stop: null };
    var folderName = "";
    /* the files dropped first, then the folders, one after the other: the limits count all */
    /** @type {FileSystemDirectoryEntry[]} */
    var folders = [];
    dropped.forEach(function (item) {
      var entry = item.entry;
      if (entry !== null && entry.isDirectory) {
        folderName = folderName || entry.name;
        folders.push(/** @type {FileSystemDirectoryEntry} */ (entry));
      } else if (item.file !== null) {
        read.files.push(item.file);
        read.size += item.file.size;
      }
    });
    folders.reduce(function (/** @type {Promise<void>} */ previous, folder) {
      return previous.then(function () {
        return read.stop === null ? readFolder(folder, types, read) : undefined;
      });
    }, Promise.resolve()).then(function () {
      dropFiles(areaId, read.files, folderName, read.stop);
    }, function () {
      // a folder that can't be read: nothing goes, and the area takes drops again
      var current = document.getElementById(areaId);
      if (current !== null) current.removeAttribute("data-reading");
    });
  });
  /* the sidebar (see `WebSidebarRenderer`): on a wide screen, its button in the header
     retracts and expands the column, then posts its state; on a phone, it shows and hides
     the drawer, through the drawer's checkbox, which a click beside the drawer unchecks
     too. The button tells screen readers whether the column, or the drawer, shows; Escape
     hides the drawer, as following a link of the drawer does, e.g. to a page of the side
     list. */
  var wideScreen = window.matchMedia("(width >= 64rem)");
  /** @param {HTMLElement} toggle */
  function sidebarDrawer(toggle) {
    return /** @type {HTMLInputElement | null} */ (
      document.getElementById(/** @type {string} */ (toggle.dataset.sidebarToggle))
    );
  }
  /** @param {HTMLElement} toggle */
  function sidebarOf(toggle) {
    return document.getElementById(/** @type {string} */ (toggle.getAttribute("aria-controls")));
  }
  function syncSidebarToggles() {
    document.querySelectorAll("[data-sidebar-toggle]").forEach(function (element) {
      var toggle = /** @type {HTMLElement} */ (element);
      var sidebar = sidebarOf(toggle);
      var drawer = sidebarDrawer(toggle);
      if (sidebar === null || drawer === null) return;
      var shows = wideScreen.matches ? !sidebar.hasAttribute("data-retracted") : drawer.checked;
      toggle.setAttribute("aria-expanded", String(shows));
    });
  }
  wideScreen.addEventListener("change", syncSidebarToggles);
  document.addEventListener("click", function (event) {
    var link = /** @type {Element} */ (event.target).closest(".drawer-side a[data-cui-link]");
    if (link !== null && !wideScreen.matches) {
      var drawer = /** @type {Element} */ (link.closest(".cui-drawer")).querySelector(
        ":scope > .drawer-toggle"
      );
      if (drawer instanceof HTMLInputElement && drawer.checked) drawer.click();
      return;
    }
    var toggle = /** @type {Element} */ (event.target).closest("[data-sidebar-toggle]");
    if (!(toggle instanceof HTMLElement)) return;
    if (wideScreen.matches) {
      /** @type {HTMLElement} */ (sidebarOf(toggle)).toggleAttribute("data-retracted");
      htmx.trigger(toggle, "sidebar-toggle");
    } else {
      /** @type {HTMLInputElement} */ (sidebarDrawer(toggle)).click();
    }
    syncSidebarToggles();
  });
  document.addEventListener("change", function (event) {
    if (/** @type {Element} */ (event.target).classList.contains("drawer-toggle")) {
      syncSidebarToggles();
    }
  });
  document.addEventListener("keydown", function (event) {
    if (event.key !== "Escape") return;
    document.querySelectorAll("[data-sidebar-toggle]").forEach(function (element) {
      var toggle = /** @type {HTMLElement} */ (element);
      var drawer = sidebarDrawer(toggle);
      if (drawer !== null && drawer.checked) {
        drawer.click();
        toggle.focus();
      }
    });
  });
  /* a view enlarged over the page (`EnlargeMixin`): its button lifts it into the top layer, a
     popover over the whole window, and the button or Escape puts it back. A box as large as
     the view keeps its place meanwhile, so the views around it don't move and the page keeps
     its scroll. The server never knows: a swap that brings the view back with its button
     enlarges the new element, and one that takes it away, hides it or a view around it, or
     drops its button puts it back. One view at a time: enlarging another, e.g. in a dialog,
     puts the first back. */
  /** @type {{id: string, element: HTMLElement, place: HTMLElement} | null} */
  var enlarged = null;
  /** @param {HTMLElement} element @param {boolean} isEnlarged */
  function setEnlargeText(element, isEnlarged) {
    var button = /** @type {HTMLElement | null} */ (element.querySelector("[data-enlarge]"));
    if (button === null) return;
    button.textContent = /** @type {string} */ (
      isEnlarged ? button.dataset.restoreText : button.dataset.enlargeText
    );
    button.setAttribute("aria-pressed", String(isEnlarged));
  }
  /* a box where `element` is, as large, that holds its place in a row, a column or a grid */
  /** @param {HTMLElement} element */
  function placeOf(element) {
    var box = element.getBoundingClientRect();
    var style = getComputedStyle(element);
    var place = document.createElement("div");
    place.style.width = box.width + "px";
    place.style.height = box.height + "px";
    place.style.flex = style.flex;
    place.style.alignSelf = style.alignSelf;
    place.style.gridArea = style.gridArea;
    element.before(place);
    return place;
  }
  /** @param {HTMLElement} element */
  function lift(element) {
    element.setAttribute("popover", "manual");
    element.dataset.enlarged = "";
    element.showPopover();
    setEnlargeText(element, true);
  }
  /** @param {HTMLElement} element */
  function enlarge(element) {
    var place = placeOf(element);
    lift(element);
    enlarged = { id: element.id, element: element, place: place };
  }
  function putBack() {
    if (enlarged === null) return;
    var element = enlarged.element;
    if (element.matches(":popover-open")) element.hidePopover();
    element.removeAttribute("popover");
    delete element.dataset.enlarged;
    setEnlargeText(element, false);
    enlarged.place.remove();
    enlarged = null;
  }
  function syncEnlarged() {
    if (enlarged === null) return;
    var element = document.getElementById(enlarged.id);
    // still shown with its button, and not in a view hidden: the view goes back otherwise, as
    // on the other backends
    var stays = element !== null && element.closest("[hidden]") === null
      && element.hasAttribute("data-enlargeable");
    if (stays && element === enlarged.element) {
      setEnlargeText(element, true);  // a part swapped, e.g. a table's bar with the button
      return;
    }
    putBack();  // the element swapped out, hidden, or no longer in the page
    // its view drawn again: the new element, where the swap left it, goes over the page. Not
    // over a dialog opened over the view, which it would hide: the view stays in its place
    if (stays && !isUnderDialog(/** @type {HTMLElement} */ (element))) {
      enlarge(/** @type {HTMLElement} */ (element));
    }
  }
  /** @param {HTMLElement} element */
  function isUnderDialog(element) {
    return Array.prototype.some.call(document.querySelectorAll("dialog:modal"), function (dialog) {
      return !/** @type {Element} */ (dialog).contains(element);
    });
  }
  document.addEventListener("click", function (event) {
    var button = /** @type {Element} */ (event.target).closest("[data-enlarge]");
    var element = button === null ? null : button.closest("[data-enlargeable]");
    if (!(element instanceof HTMLElement)) return;
    var isShown = enlarged !== null && enlarged.element === element;
    putBack();
    if (!isShown) enlarge(element);
  });
  /* not the Escape of a field, a dialog or another popover, e.g. a table's search clearing
     its text: Escape again, once out of it, puts the view back. A dialog holding the view
     never takes it, not even from a field of the view: it stays open as the view goes back,
     and closes at an Escape once the view is in its place */
  var OWN_ESCAPE = 'input:not([type="checkbox"], [type="radio"]), select, textarea,'
    + " [contenteditable], dialog, [popover]:not([data-enlarged])";
  /* a text editor's text has no more use for Escape once read only, or after the Escape that
     lets Tab leave it; nor its search once empty: as on Qt and Textual, Escape then puts the
     editor back */
  /** @param {Element} target */
  function leavesEscape(target) {
    if (target instanceof HTMLTextAreaElement && "textEditor" in target.dataset) {
      return target.readOnly || "leaving" in target.dataset;
    }
    return target instanceof HTMLInputElement && "editorSearch" in target.dataset
      && target.value === "";
  }
  /* a search holding text, which the browser empties at Escape: it keeps the dialog open */
  /** @param {Element} target */
  function emptiesItself(target) {
    return target instanceof HTMLInputElement && target.type === "search" && target.value !== "";
  }
  document.addEventListener("keydown", function (event) {
    if (event.key !== "Escape" || enlarged === null || event.defaultPrevented) return;
    var target = /** @type {Element} */ (event.target);
    var isInView = enlarged.element.contains(target);
    var own = target.closest(OWN_ESCAPE);
    // a field of the view, or a dialog over it, which is then its own
    if (own !== null && !own.contains(enlarged.element) && !(isInView && leavesEscape(target))) {
      // the browser would close a dialog holding the view at a field's Escape too
      if (isInView && enlarged.element.closest("dialog") !== null && !emptiesItself(target)) {
        event.preventDefault();
      }
      return;
    }
    event.preventDefault();
    putBack();
  });
  /* the focus stays in the enlarged view: Tab past its last control goes to its first, and
     Shift+Tab before its first to its last, never to a control hidden under it, which would
     act on the focus, e.g. a drop-down list that tells the app it opened. A text editor's text
     takes Tab, to indent, until an Escape lets it leave. A dialog opened over the view keeps
     the focus: as a modal, it makes the view inert */
  var TABBABLE = 'a[href], button, input:not([type="hidden"]), select, textarea, [tabindex],'
    + " [contenteditable]";
  /** @param {HTMLElement} element @returns {HTMLElement[]} */
  function tabbables(element) {
    return Array.prototype.filter.call(element.querySelectorAll(TABBABLE), function (control) {
      var shown = /** @type {HTMLElement} */ (control);
      return shown.tabIndex >= 0 && !shown.matches(":disabled")
        && shown.getClientRects().length > 0;
    });
  }
  document.addEventListener("keydown", function (event) {
    if (event.key !== "Tab" || enlarged === null || event.defaultPrevented) return;
    var target = /** @type {Element} */ (event.target);
    if (target instanceof HTMLTextAreaElement && "textEditor" in target.dataset
        && !target.readOnly && !("leaving" in target.dataset)) return;
    // never empty: the view has its button
    var controls = tabbables(enlarged.element);
    var first = /** @type {HTMLElement} */ (controls[0]);
    var last = /** @type {HTMLElement} */ (controls[controls.length - 1]);
    if (target !== (event.shiftKey ? first : last)) return;
    event.preventDefault();
    (event.shiftKey ? last : first).focus();
  });
  document.addEventListener(PARTS_SWAPPED, syncEnlarged);
  /* splitters (see `WebSplitterRenderer`): dragging a border, or the arrow keys on it,
     shares the length of the shown panes beside it between them at once: their widths,
     or their heights across a horizontal border (a vertical splitter's). Each pane's
     share becomes its length in pixels, so they keep it as the window resizes. The
     panes' lengths are posted once the drag ends, or on each key, then with those of the border
     as far as it goes that way: the server looks there for sizes that the app takes. */
  var PANE_MIN_LENGTH = 48;
  var BORDER_KEY_STEP = 16;
  /** @param {Element} border */
  function isAcross(border) {
    return border.getAttribute("aria-orientation") === "horizontal";
  }
  /** @param {Element} border @param {HTMLElement} pane */
  function paneLength(border, pane) {
    return isAcross(border) ? pane.offsetHeight : pane.offsetWidth;
  }
  /** @param {Element} border @returns {HTMLElement[]} */
  function splitterPanes(border) {
    var children = /** @type {HTMLElement} */ (border.parentElement).children;
    return Array.prototype.filter.call(children, function (child) {
      return child.hasAttribute("data-pane");
    });
  }
  /** @param {Element} border @param {number} step */
  function paneBeside(border, step) {
    var element = /** @type {HTMLElement | null} */ (
      step < 0 ? border.previousElementSibling : border.nextElementSibling
    );
    while (
      element !== null &&
      !(element.hasAttribute("data-pane") && paneLength(border, element) > 0)
    ) {
      element = /** @type {HTMLElement | null} */ (
        step < 0 ? element.previousElementSibling : element.nextElementSibling
      );
    }
    return element;
  }
  /** @param {Element} border @param {HTMLElement} pane @param {number} total */
  function paneMinimum(border, pane, total) {
    // the pane's own, if larger: side by side, as wide as its text needs to be read
    var style = getComputedStyle(pane);
    var length = parseFloat(isAcross(border) ? style.minHeight : style.minWidth) || 0;
    return Math.min(Math.max(PANE_MIN_LENGTH, length), total / 2);
  }
  /** @typedef {{before: number, after: number}} BorderStart */
  /** @param {Element} border @param {BorderStart} start @param {number} pixels */
  function moveBorder(border, start, pixels) {
    var before = paneBeside(border, -1);
    var after = paneBeside(border, 1);
    if (before === null || after === null) return;
    var total = start.before + start.after;
    var beforeLength = Math.min(
      Math.max(start.before + pixels, paneMinimum(border, before, total)),
      total - paneMinimum(border, after, total)
    );
    var panes = splitterPanes(border);
    // every length read before any is written: each write lays the panes out again
    var lengths = panes.map(function (pane) { return paneLength(border, pane); });
    panes.forEach(function (pane, index) {
      var length = /** @type {number} */ (lengths[index]);
      if (length > 0) pane.style.setProperty("--share", length + " 1 0%");
    });
    before.style.setProperty("--share", beforeLength + " 1 0%");
    after.style.setProperty("--share", total - beforeLength + " 1 0%");
    var shown = 0;
    var lengthBefore = 0;
    panes.forEach(function (pane) {
      shown += paneLength(border, pane);
      if (pane.compareDocumentPosition(border) & Node.DOCUMENT_POSITION_FOLLOWING) {
        lengthBefore += paneLength(border, pane);
      }
    });
    border.setAttribute("aria-valuenow", String(Math.round((100 * lengthBefore) / (shown || 1))));
  }
  /** Get the panes' lengths with the border as far as it goes the way of `step`.
      @param {Element} border @param {number} step @returns {number[]} */
  function furthestLengths(border, step) {
    var before = paneBeside(border, -1);
    var after = paneBeside(border, 1);
    var panes = splitterPanes(border);
    var lengths = panes.map(function (pane) { return paneLength(border, pane); });
    if (before === null || after === null) return lengths;
    var total = paneLength(border, before) + paneLength(border, after);
    var shortened = step < 0 ? before : after;
    var minimum = paneMinimum(border, shortened, total);
    lengths[panes.indexOf(before)] = step < 0 ? minimum : total - minimum;
    lengths[panes.indexOf(after)] = step < 0 ? total - minimum : minimum;
    return lengths;
  }
  /** @param {Element} border @param {number} [step] the key's, for a key */
  function postPaneLengths(border, step) {
    var splitter = /** @type {HTMLElement} */ (border.closest("[data-splitter]"));
    htmx.ajax("post", "/_composeui/widget/" + splitter.id, {
      source: splitter,
      swap: "none",
      values: {
        event: "resize",
        lengths: splitterPanes(border)
          .map(function (pane) { return paneLength(border, pane); })
          .join(","),
        ...(step !== undefined && { furthest: furthestLengths(border, step).join(",") }),
      },
    });
  }
  /** @param {Element} border @returns {BorderStart} */
  function borderStart(border) {
    var before = paneBeside(border, -1);
    var after = paneBeside(border, 1);
    return {
      before: before === null ? 0 : paneLength(border, before),
      after: after === null ? 0 : paneLength(border, after),
    };
  }
  /** @param {HTMLElement} border @param {PointerEvent} event */
  function placeSplitterGrip(border, event) {
    if (event.pointerType === "touch") {
      border.style.removeProperty("--splitter-grip-position");
      return;
    }
    var box = border.getBoundingClientRect();
    var offset = isAcross(border) ? event.clientX - box.left : event.clientY - box.top;
    border.style.setProperty("--splitter-grip-position", offset + "px");
  }
  /** @param {PointerEvent} event */
  function trackSplitterGrip(event) {
    var border = event.target;
    if (border instanceof HTMLElement &&
        border.matches('.cui-splitter-border:not([aria-disabled="true"])')) {
      placeSplitterGrip(border, event);
    }
  }
  document.addEventListener("pointerover", trackSplitterGrip);
  document.addEventListener("pointermove", trackSplitterGrip);
  document.addEventListener("pointerdown", function (event) {
    var target = /** @type {Element} */ (event.target);
    var border = /** @type {HTMLElement | null} */ (target.closest(".cui-splitter-border"));
    if (border === null || border.getAttribute("aria-disabled") === "true") return;
    var dragged = border;
    if (event.button !== 0) return;
    event.preventDefault();  // no text selected while dragging
    border.focus();
    border.setPointerCapture(event.pointerId);
    placeSplitterGrip(border, event);
    border.setAttribute("data-dragging", "");
    var across = isAcross(border);
    var from = across ? event.clientY : event.clientX;
    var start = borderStart(border);
    /** @param {PointerEvent} moveEvent */
    function move(moveEvent) {
      moveBorder(dragged, start, (across ? moveEvent.clientY : moveEvent.clientX) - from);
    }
    function end() {
      dragged.removeEventListener("pointermove", move);
      dragged.removeEventListener("pointerup", end);
      dragged.removeEventListener("pointercancel", end);
      dragged.removeAttribute("data-dragging");
      postPaneLengths(dragged);
    }
    border.addEventListener("pointermove", move);
    border.addEventListener("pointerup", end);
    border.addEventListener("pointercancel", end);
  });
  document.addEventListener("keydown", function (event) {
    var border = event.target;
    if (!(border instanceof HTMLElement) || !border.classList.contains("cui-splitter-border")) {
      return;
    }
    /** @type {Record<string, number | undefined>} */
    var steps = isAcross(border)
      ? { ArrowUp: -BORDER_KEY_STEP, ArrowDown: BORDER_KEY_STEP }
      : { ArrowLeft: -BORDER_KEY_STEP, ArrowRight: BORDER_KEY_STEP };
    var step = steps[event.key];
    if (step === undefined || border.getAttribute("aria-disabled") === "true") return;
    event.preventDefault();
    moveBorder(border, borderStart(border), step);
    var moved = border;
    onceReleased(function () { postPaneLengths(moved, step); });
  });
  /* tabs (see `WebTabsRenderer`): a click on a tab shows its panel at once, then htmx
     posts the pick; the arrow keys, Home and End move to a tab that can be picked, and
     pick it, as an ARIA tab list does. Only the tab shown is in the tab order. */
  var tabMotion = window.matchMedia("(prefers-reduced-motion: no-preference)");
  /** @param {HTMLElement} tab @param {boolean} animate */
  function showTab(tab, animate) {
    if (tab.getAttribute("aria-selected") === "true") return;
    var list = /** @type {HTMLElement} */ (tab.closest('[role="tablist"]'));
    // Read the old line where it is now, not where the last click sent it.
    var from = animate && tabMotion.matches
      ? list.querySelector('[aria-selected="true"] > .cui-tab-line')?.getBoundingClientRect()
      : undefined;
    list.querySelectorAll('[role="tab"]').forEach(function (element) {
      var other = /** @type {HTMLElement} */ (element);
      var isShown = other === tab;
      other.setAttribute("aria-selected", String(isShown));
      other.tabIndex = isShown ? 0 : -1;
      other.classList.toggle("tab-active", isShown);
      var panel = /** @type {HTMLElement} */ (
        document.getElementById(/** @type {string} */ (other.getAttribute("aria-controls")))
      );
      panel.hidden = !isShown;
    });
    if (from === undefined || from.width === 0) return;
    var line = /** @type {HTMLElement} */ (tab.querySelector(".cui-tab-line"));
    var to = line.getBoundingClientRect();
    // Wrapped tabs on different rows snap into place rather than slide over the labels.
    if (to.width === 0 || Math.abs(from.bottom - to.bottom) >= 1) return;
    // Put the new line in the old line's place, then let CSS move it to its own tab.
    line.style.transition = "none";
    line.style.transform =
      `translateX(${100 * (from.left - to.left) / to.width}%) scaleX(${from.width / to.width})`;
    line.getBoundingClientRect();  // apply the start before restoring the transition
    line.style.removeProperty("transition");
    line.style.removeProperty("transform");
  }
  document.addEventListener("click", function (event) {
    var tab = /** @type {HTMLButtonElement | null} */ (
      /** @type {Element} */ (event.target).closest("[data-tab]")
    );
    if (tab !== null && !tab.disabled) showTab(tab, event.detail > 0);
  });
  document.addEventListener("keydown", function (event) {
    var tab = event.target;
    if (!(tab instanceof HTMLElement) || !("tab" in tab.dataset)) return;
    /** @type {HTMLButtonElement[]} */
    var tabs = Array.prototype.filter.call(
      /** @type {HTMLElement} */ (tab.closest('[role="tablist"]')).querySelectorAll('[role="tab"]'),
      function (other) { return !other.hidden && !other.disabled; },
    );
    var index = tabs.indexOf(/** @type {HTMLButtonElement} */ (tab));
    /** @type {Record<string, HTMLButtonElement | undefined>} */
    var keys = {
      ArrowRight: tabs[(index + 1) % tabs.length],
      ArrowLeft: tabs[(index - 1 + tabs.length) % tabs.length],
      Home: tabs[0],
      End: tabs[tabs.length - 1],
    };
    var next = keys[event.key];
    if (next === undefined) return;
    event.preventDefault();
    var picked = next;
    picked.focus();
    showTab(picked, false);
    onceReleased(function () { picked.click(); });
  });
  /* the page's language, for screen readers and the browser's spell checker, and its
     title: the server swaps in its marker when the app changes them (see `page_marker`) */
  function syncPage() {
    var marker = document.getElementById("cui-page");
    if (marker === null) return;
    var language = /** @type {string} */ (marker.dataset.language);
    /* the page's every change calls this: a write of `lang`, even of the same value, has the
       browser lay out all of the page's text again */
    if (document.documentElement.lang !== language) document.documentElement.lang = language;
    var title = /** @type {string} */ (marker.dataset.title);
    if (document.title !== title) document.title = title;
  }
  /* places a field's help, opened by its "?" button, right of the button, or under it
     when the window is too narrow (a phone), never over its field: a popover otherwise
     opens in the window's middle. Placed again once shown, its size then known.
     `data-side` points its arrow at the button (see `css/app.css`). */
  /** @param {Event} event */
  function placeHelp(event) {
    var help = event.target;
    if (!(help instanceof HTMLElement) || !help.matches("[data-help]")) return;
    if (/** @type {ToggleEvent} */ (event).newState !== "open") return;
    var button = document.querySelector('[popovertarget="' + help.id + '"]');
    if (button === null) return;
    var rect = button.getBoundingClientRect();
    var gap = 8;
    help.style.inset = "auto";
    if (rect.right + gap + help.offsetWidth <= window.innerWidth - gap) {
      help.dataset.side = "right";
      help.style.left = rect.right + gap + "px";
      help.style.top = rect.top + rect.height / 2 - help.offsetHeight / 2 + "px";
    } else {
      var left = Math.max(gap, Math.min(rect.left, window.innerWidth - help.offsetWidth - gap));
      help.dataset.side = "bottom";
      help.style.left = left + "px";
      help.style.top = rect.bottom + gap + "px";
      help.style.setProperty("--arrow-x", rect.left + rect.width / 2 - left + "px");
    }
  }
  /* a console (see `WebConsoleRenderer`) keeps the last lines that the line being written
     says (`data-kept`), that line not counted, and stays at its end as lines come, unless the user
     scrolled up to read (a scroll doesn't bubble). Resized, it stays at its end too, or goes on
     leaving it alone: a taller box can come to show its end without the user's scroll. */
  /* each box's size as last seen, and where a resize left a box that the user scrolled up */
  /** @type {WeakMap<Element, {width: number, height: number, top: number | null}>} */
  var consoleSizes = new WeakMap();
  /* tell whether the box's size has changed since it was last seen */
  /** @param {HTMLElement} box */
  function keepResizedConsole(box) {
    var size = consoleSizes.get(box);
    var width = box.clientWidth, height = box.clientHeight;
    if (size !== undefined && size.width === width && size.height === height) return false;
    var isUp = box.dataset.scrolledUp === "true";
    if (!isUp) box.scrollTop = box.scrollHeight;
    consoleSizes.set(box, {width: width, height: height, top: isUp ? box.scrollTop : null});
    return true;
  }
  var consoleResizes = new ResizeObserver(function (entries) {
    entries.forEach(function (entry) {
      keepResizedConsole(/** @type {HTMLElement} */ (entry.target));
    });
  });
  document.addEventListener("scroll", function (event) {
    var box = event.target;
    if (!(box instanceof HTMLElement) || !("console" in box.dataset)) return;
    /* the scroll to a line shown, not the user's (see `markConsoleLine`) */
    if ("scrollingToMark" in box.dataset) {
      delete box.dataset.scrollingToMark;
      return;
    }
    /* the resize's scroll, not the user's: its event can come before the observer's call, or
       after it */
    if (keepResizedConsole(box)) return;
    var size = /** @type {{top: number | null}} */ (consoleSizes.get(box));
    if (size.top === box.scrollTop) return;
    size.top = null;
    box.dataset.scrolledUp = String(box.scrollTop + box.clientHeight < box.scrollHeight - 4);
  }, true);
  /* a console's Copy all writes its whole text to the clipboard: the page holds the lines
     the view keeps. Without the clipboard (a page over plain HTTP from another host), it
     selects the text instead, for the user's Ctrl+C. A text editor's copies its field's
     text, as the user sees it. */
  /** @type {WeakMap<HTMLElement, {timer: number}>} */
  var consoleCopies = new WeakMap();
  /** @param {HTMLElement} box */
  function selectConsoleText(box) {
    if (box instanceof HTMLTextAreaElement) box.select();
    else window.getSelection()?.selectAllChildren(box);
  }
  /** @param {HTMLElement} box */
  function consoleText(box) {
    if (box instanceof HTMLTextAreaElement) return box.value;
    return /** @type {string} */ (box.textContent);
  }
  document.addEventListener("click", function (event) {
    const button = /** @type {Element} */ (event.target).closest("[data-copy-console]");
    if (!(button instanceof HTMLElement)) return;
    const box = document.getElementById(/** @type {string} */ (button.dataset.copyConsole));
    if (box === null) return;
    if (navigator.clipboard) {
      var status = /** @type {HTMLElement} */ (button.nextElementSibling);
      var copied = /** @type {HTMLElement} */ (
        button.querySelector(".cui-console-copy > :last-child")
      );
      var attempt = {timer: 0};
      clearTimeout(consoleCopies.get(button)?.timer);
      consoleCopies.set(button, attempt);
      button.removeAttribute("data-console-copied");
      status.textContent = "";
      navigator.clipboard.writeText(consoleText(box)).then(function () {
        // A replaced button or an older attempt must not announce success.
        if (!button.isConnected || consoleCopies.get(button) !== attempt) return;
        button.setAttribute("data-console-copied", "");
        status.textContent = copied.textContent;
        attempt.timer = window.setTimeout(function () {
          if (consoleCopies.get(button) !== attempt) return;
          button.removeAttribute("data-console-copied");
          status.textContent = "";
          consoleCopies.delete(button);
        }, 1800);
      }, function () {
        if (consoleCopies.get(button) !== attempt) return;
        consoleCopies.delete(button);
        if (document.activeElement === button) selectConsoleText(box);
      });
    } else {
      selectConsoleText(box);
    }
  });
  /* a text editor's Save writes its field's text to a file, in the page: the server may
     not have the last edit yet, which posts after a pause or as the field loses the focus */
  document.addEventListener("click", function (event) {
    const button = /** @type {Element} */ (event.target).closest("[data-save-text]");
    if (!(button instanceof HTMLElement)) return;
    const field = document.getElementById(/** @type {string} */ (button.dataset.saveText));
    if (!(field instanceof HTMLTextAreaElement)) return;
    var link = document.createElement("a");
    link.href = URL.createObjectURL(new Blob([field.value], {type: "text/plain"}));
    link.download = /** @type {string} */ (button.dataset.filename);
    link.click();
    /* once the download took the file: a browser can read it after the click returns, and
       Firefox later than the next task (as `charts.js`'s images) */
    window.setTimeout(function () { URL.revokeObjectURL(link.href); }, 1000);
  });
  /* a text editor: its field's text is transparent, over a `<pre>` that shows it, colored
     by the server. Typing shows the new text in the `<pre>` at once, plain; the server's
     colors replace it only while they are of the same text: a late answer is of an older
     one. The numbers follow the lines, and both follow the field's scrolling: a line of the
     text is a line of the numbers, taller on a phone, where the lines wrap. The bar
     says where the caret is. */
  /** @param {HTMLTextAreaElement} field */
  function syncEditor(field) {
    var frame = /** @type {HTMLElement} */ (field.closest("[data-cui]"));
    var numbers = /** @type {HTMLElement} */ (frame.querySelector("[data-editor-lines]"));
    var shown = /** @type {HTMLElement} */ (
      document.getElementById(/** @type {string} */ (field.dataset.textEditor))
    );
    var lines = field.value.split("\n");
    /* unchanged, not set: the page's observer would run this again */
    if (shown.textContent !== field.value) {
      shown.replaceChildren(...lines.map(function (line, index) {
        var block = document.createElement("span");
        block.textContent = index < lines.length - 1 ? line + "\n" : line;
        return block;
      }));
    }
    if (numbers.children.length !== lines.length) {
      numbers.replaceChildren(...lines.map(function (_line, index) {
        var number = document.createElement("span");
        number.textContent = String(index + 1);
        return number;
      }));
    }
    /* wrapped, on a phone: the text under the field wraps where the field does, and
       each number takes the height of its line's rows */
    var isWrapped = getComputedStyle(field).whiteSpace === "pre-wrap";
    var scrollBar = field.offsetWidth - field.clientWidth;
    shown.style.paddingRight = isWrapped
      ? "calc(" + getComputedStyle(field).paddingRight + " + " + scrollBar + "px)" : "";
    Array.prototype.forEach.call(numbers.children, function (number, index) {
      /* a number per line: `numbers` got as many as `shown` above */
      var line = /** @type {HTMLElement} */ (shown.children[index]);
      var height = isWrapped ? line.offsetHeight + "px" : "";
      if (number.style.height !== height) number.style.height = height;
    });
    numbers.scrollTop = field.scrollTop;
    shown.scrollTop = field.scrollTop;
    shown.scrollLeft = field.scrollLeft;
  }
  /* a phone turned, a pane resized: the lines wrap anew */
  var editorSizes = new ResizeObserver(function (entries) {
    entries.forEach(function (entry) {
      /* one that left the page, with its size: its text's element is gone */
      if (!entry.target.isConnected) return;
      syncEditor(/** @type {HTMLTextAreaElement} */ (entry.target));
    });
  });
  /** @param {HTMLTextAreaElement} field */
  function showCaret(field) {
    var frame = /** @type {HTMLElement} */ (field.closest("[data-cui]"));
    var place = /** @type {HTMLElement} */ (frame.querySelector("[data-editor-position]"));
    var before = field.value.slice(0, field.selectionStart);
    var line = before.split("\n").length;
    var column = before.length - before.lastIndexOf("\n");
    place.textContent = /** @type {string} */ (place.dataset.editorPosition)
      .replace("{line}", String(line)).replace("{column}", String(column));
  }
  /** @param {EventTarget | null} target */
  function editorField(target) {
    return target instanceof HTMLTextAreaElement && "textEditor" in target.dataset
      ? target : null;
  }
  /** @param {HTMLTextAreaElement} field */
  function editorSearch(field) {
    var frame = /** @type {HTMLElement} */ (field.closest("[data-cui]"));
    return /** @type {HTMLInputElement} */ (frame.querySelector("[data-editor-search]"));
  }
  /* each search's query, by the search's id: an editor swapped in, e.g. its texts in another
     language, comes with an empty search, which takes the query back. Not `hx-preserve`,
     which would keep the old search whole, its words in the previous language. */
  /** @type {Map<string, string>} */
  var editorQueries = new Map();
  /* after a swap: the colors of another text, or a new editor */
  function keepEditors() {
    document.querySelectorAll("[data-text-editor]").forEach(function (element) {
      var field = /** @type {HTMLTextAreaElement} */ (element);
      editorSizes.observe(field);  /* once for a field: observing it again changes nothing */
      syncEditor(field);
      var search = editorSearch(field);
      var query = editorQueries.get(search.id);
      if (query !== undefined && search.value !== query) {
        search.value = query;
        /* htmx gave the focus back with the caret at the start of the empty search */
        if (document.activeElement === search) search.setSelectionRange(query.length, query.length);
      }
      if (search.value !== "") searchEditor(search, "keep");
    });
  }
  document.addEventListener("input", function (event) {
    var field = editorField(event.target);
    if (field !== null) {
      syncEditor(field);
      showCaret(field);
      var search = editorSearch(field);
      if (search.value !== "") searchEditor(search, "keep");
    } else if ("editorSearch" in /** @type {HTMLElement} */ (event.target).dataset) {
      var typed = /** @type {HTMLInputElement} */ (event.target);
      editorQueries.set(typed.id, typed.value);
      searchEditor(typed, "first");
    }
  });
  /* scrolling doesn't bubble: caught on its way down */
  document.addEventListener("scroll", function (event) {
    var field = editorField(event.target);
    if (field !== null) syncEditor(field);
  }, true);
  document.addEventListener("selectionchange", function () {
    var field = editorField(document.activeElement);
    if (field !== null) showCaret(field);
  });
  /* the search's Enter shows the next match, Shift+Enter the previous one */
  document.addEventListener("keydown", function (event) {
    var search = /** @type {HTMLInputElement} */ (event.target);
    if (!("editorSearch" in search.dataset) || event.key !== "Enter") return;
    event.preventDefault();
    searchEditor(search, event.shiftKey ? "previous" : "next");
  });
  /* a text editor's search: its matches in the text shown under the field, plain text in any
     case as `find_in_lines` finds them, highlighted as a console's are. A change of the text
     keeps the current match, or the next one if it went. */
  /** @param {HTMLInputElement} search @param {string} move */
  function searchEditor(search, move) {
    var shown = document.getElementById(/** @type {string} */ (search.dataset.editorSearch));
    if (shown === null) return;
    /** @type {TextPoint[]} */
    var nodes = [];
    var text = "", match;
    var walker = document.createTreeWalker(shown, NodeFilter.SHOW_TEXT);
    while (walker.nextNode()) {
      nodes.push({node: walker.currentNode, start: text.length});
      text += walker.currentNode.textContent;
    }
    /** @type {Range[]} */
    var ranges = [];
    /** @type {[number, number][]} */
    var places = [];
    if (search.value !== "") {
      var pattern = new RegExp(search.value.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"), "gi");
      while ((match = pattern.exec(text)) !== null) {
        var range = new Range(), end = match.index + match[0].length;
        var from = textPoint(nodes, match.index, false), to = textPoint(nodes, end, true);
        range.setStart(from.node, match.index - from.start);
        range.setEnd(to.node, end - to.start);
        ranges.push(range);
        places.push([0, match.index]);
      }
    }
    var previous = consoleMatches.get(shown.id), current = 0;
    if (move !== "first" && previous !== undefined && ranges.length > 0) {
      var was = previous.places[previous.current];
      if (move === "keep" && was !== undefined) {
        var start = was[1];
        current = places.findIndex(function (place) { return place[1] >= start; });
        if (current < 0) current = ranges.length - 1;
      } else {
        current = previous.current + (move === "next" ? 1 : move === "previous" ? -1 : 0);
        current = (current % ranges.length + ranges.length) % ranges.length;
      }
    }
    if (search.value === "") consoleMatches.delete(shown.id);
    else consoleMatches.set(shown.id, {ranges: ranges, places: places, current: current});
    paintConsoleMatches();
    var field = /** @type {HTMLTextAreaElement} */ (
      /** @type {HTMLElement} */ (shown.parentElement).querySelector("textarea")
    );
    if (move !== "keep" && ranges.length > 0) {
      /* the field scrolls, the text under it follows: the match in the middle */
      var box = shown.getBoundingClientRect();
      var place = /** @type {Range} */ (ranges[current]).getBoundingClientRect();
      field.scrollTop += place.top - box.top - field.clientHeight / 2;
      field.scrollLeft += place.left - box.left - field.clientWidth / 2;
      syncEditor(field);
    }
    var count = /** @type {HTMLElement} */ (
      /** @type {HTMLElement} */ (search.parentElement).querySelector("[data-editor-matches]")
    );
    var matches = /** @type {string} */ (search.dataset.matches);
    var noMatch = /** @type {string} */ (search.dataset.noMatch);
    var said = search.value === "" ? "" : ranges.length === 0 ? noMatch :
      matches.replace("{current}", String(current + 1)).replace("{count}", String(ranges.length));
    if (count.textContent !== said) count.textContent = said;
  }
  /* in a text editor, Tab indents by four spaces, as an undoable edit that posts as typing
     does; Escape, then Tab, moves the focus out, so that the keyboard can leave the field.
     That Escape is the field's: a dialog holding the editor stays open, until the next one */
  document.addEventListener("keydown", function (event) {
    var field = event.target;
    if (!(field instanceof HTMLTextAreaElement) || !("textEditor" in field.dataset)) return;
    if (field.readOnly) return;  /* nothing to indent: Tab moves the focus, as elsewhere */
    var isLeaving = "leaving" in field.dataset;
    delete field.dataset.leaving;
    if (event.key === "Escape") {
      if (!isLeaving) event.preventDefault();
      field.dataset.leaving = "";
    } else if (event.key === "Tab" && !isLeaving && !event.shiftKey && !event.ctrlKey &&
        !event.altKey && !event.metaKey) {
      event.preventDefault();
      document.execCommand("insertText", false, "    ");
    }
  });
  /* an Escape counts for the next key only while the field keeps the focus: back in it,
     Tab indents again */
  document.addEventListener("focusout", function (event) {
    var field = editorField(event.target);
    if (field !== null) delete field.dataset.leaving;
  });
  function keepConsoles() {
    document.querySelectorAll("[data-console]").forEach(function (element) {
      var box = /** @type {HTMLElement} */ (element);
      consoleResizes.observe(box);  /* once for a box: observing it again changes nothing */
      var last = /** @type {HTMLElement} */ (box.lastElementChild);
      var excess = box.children.length - 1 - Number(last.dataset.kept);
      for (var dropped = 0; dropped < excess; dropped++) {
        /** @type {Element} */ (box.firstElementChild).remove();
      }
      /* the lines dropped since the console was drawn whole, for its search */
      if (excess > 0) box.dataset.dropped = String(Number(box.dataset.dropped || 0) + excess);
      markConsoleLine(box);
      if (box.dataset.scrolledUp !== "true") box.scrollTop = box.scrollHeight;
    });
    document.querySelectorAll("[data-console-search]").forEach(function (element) {
      var field = /** @type {HTMLInputElement} */ (element);
      if (field.value !== "" || consoleMatches.has(field.dataset.consoleSearch)) {
        searchConsole(field, "keep");
      }
    });
  }
  /* a console's line that the app showed (`ConsoleView.show_line`): its mark beside the box
     says which, from the first line ever, and how many times the app showed a line. The
     line takes `data-mark`, again after each swap, which replaces the line being written;
     the box scrolls to it once a show, then no longer follows the end until the user scrolls
     to it, even when the line is in the last screen. The shows seen, by the box's id: a
     page loaded scrolls to the mark. A box hidden, as in a closed dialog, scrolls once
     swapped in shown. */
  /** @type {Map<string, string>} */
  var consoleMarkShows = new Map();
  /** @param {HTMLElement} box */
  function markConsoleLine(box) {
    var mark = /** @type {HTMLElement | null} */ (
      /** @type {HTMLElement} */ (box.parentElement).querySelector(":scope > [data-console-mark]")
    );
    var line = null;
    if (mark !== null && mark.dataset.line !== undefined) {
      var index = Number(mark.dataset.line) - Number(box.dataset.firstLine || 0) -
        Number(box.dataset.dropped || 0);
      line = /** @type {HTMLElement | null} */ (box.children[index] || null);
    }
    var marked = /** @type {HTMLElement | null} */ (box.querySelector(":scope > [data-mark]"));
    if (marked !== null && marked !== line) marked.removeAttribute("data-mark");
    if (line === null) return;
    var level = /** @type {string} */ (/** @type {HTMLElement} */ (mark).dataset.level);
    if (line.dataset.mark !== level) line.dataset.mark = level;
    var shows = /** @type {string} */ (/** @type {HTMLElement} */ (mark).dataset.shows);
    if (consoleMarkShows.get(box.id) === shows || box.clientHeight === 0) return;
    consoleMarkShows.set(box.id, shows);
    var before = box.scrollTop;
    box.scrollTop = line.offsetTop - box.clientHeight / 2;
    box.dataset.scrolledUp = "true";
    /* its scroll's event comes later, once, and would follow the end again from there */
    if (box.scrollTop !== before) box.dataset.scrollingToMark = "";
  }
  /* a console's search: its matches, plain text in any case as `find_in_lines` finds them,
     highlighted by the CSS Custom Highlight API, which leaves the text as it is. Typing
     shows the first, Enter the next, Shift+Enter the previous, around the ends; new lines
     keep the current one, or the next if it went with the oldest lines, as `follow_match`
     does. The count, in the page's language, is beside the field. */
  /* a console's id: its matches' ranges and places (line, from the first line ever, and
     start), and the current one's index */
  /** @typedef {{node: Node, start: number}} TextPoint */
  /**
   * @type {Map<string | undefined,
   *   {ranges: Range[], places: [number, number][], current: number}>}
   */
  var consoleMatches = new Map();
  document.addEventListener("input", function (event) {
    var field = /** @type {HTMLInputElement} */ (event.target);
    if ("consoleSearch" in field.dataset) searchConsole(field, "first");
  });
  document.addEventListener("keydown", function (event) {
    var field = /** @type {HTMLInputElement} */ (event.target);
    if (!("consoleSearch" in field.dataset) || event.key !== "Enter") return;
    event.preventDefault();
    searchConsole(field, event.shiftKey ? "previous" : "next");
  });
  /** @param {HTMLInputElement} field @param {string} move */
  function searchConsole(field, move) {
    var box = document.getElementById(/** @type {string} */ (field.dataset.consoleSearch));
    if (box === null) return;
    /** @type {Range[]} */
    var ranges = [];
    /** @type {[number, number][]} */
    var places = [];
    var first = Number(box.dataset.dropped || 0);
    if (field.value !== "") {
      var pattern = new RegExp(field.value.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"), "gi");
      /* a line: its text's nodes, several when ANSI codes styled its parts */
      Array.prototype.forEach.call(box.children, function (line, index) {
        /** @type {TextPoint[]} */
        var nodes = [];
        var text = "", match;
        var walker = document.createTreeWalker(line, NodeFilter.SHOW_TEXT);
        while (walker.nextNode()) {
          nodes.push({node: walker.currentNode, start: text.length});
          text += walker.currentNode.textContent;
        }
        pattern.lastIndex = 0;
        while ((match = pattern.exec(text)) !== null) {
          var range = new Range(), end = match.index + match[0].length;
          var from = textPoint(nodes, match.index, false), to = textPoint(nodes, end, true);
          range.setStart(from.node, match.index - from.start);
          range.setEnd(to.node, end - to.start);
          ranges.push(range);
          places.push([first + index, match.index]);
        }
      });
    }
    var previous = consoleMatches.get(box.id), current = 0;
    if (move !== "first" && previous !== undefined && ranges.length > 0) {
      var shown = previous.places[previous.current];
      if (move === "keep" && shown !== undefined) {
        current = places.length - 1;
        for (var index = 0; index < places.length; index++) {
          var place = /** @type {[number, number]} */ (places[index]);
          if (place[0] > shown[0] || (place[0] === shown[0] && place[1] >= shown[1])) {
            current = index;
            break;
          }
        }
      } else {
        current = previous.current + (move === "next" ? 1 : move === "previous" ? -1 : 0);
        current = (current % ranges.length + ranges.length) % ranges.length;
      }
    }
    if (field.value === "") consoleMatches.delete(box.id);
    else consoleMatches.set(box.id, {ranges: ranges, places: places, current: current});
    paintConsoleMatches();
    if (move !== "keep" && ranges.length > 0) {
      var shownRange = /** @type {Range} */ (ranges[current]);
      var line = /** @type {HTMLElement} */ (shownRange.startContainer.parentElement);
      box.scrollTop = line.offsetTop - box.clientHeight / 2;
      /* now, not on the scroll's event: the page's observer, running first, would scroll
         the box back to its end */
      box.dataset.scrolledUp = String(box.scrollTop + box.clientHeight < box.scrollHeight - 4);
    }
    var count = /** @type {HTMLElement} */ (field.parentElement).querySelector(
      "[data-console-matches]"
    );
    var matches = /** @type {string} */ (field.dataset.matches);
    var noMatch = /** @type {string} */ (field.dataset.noMatch);
    var text = field.value === "" ? "" : ranges.length === 0 ? noMatch :
      matches.replace("{current}", String(current + 1)).replace("{count}", String(ranges.length));
    /* unchanged, not set: the page's observer would run this again */
    if (count !== null && count.textContent !== text) count.textContent = text;
  }
  /* the text node holding a line's `offset`: the one it starts, or for an `isEnd`, ends */
  /** @param {TextPoint[]} nodes @param {number} offset @param {boolean} isEnd */
  function textPoint(nodes, offset, isEnd) {
    for (var index = 0; index < nodes.length; index++) {
      var node = /** @type {TextPoint} */ (nodes[index]);
      var length = /** @type {string} */ (node.node.textContent).length;
      if (offset < node.start + length || (isEnd && offset === node.start + length)) return node;
    }
    // a match is in the line's text: it has a node
    return /** @type {TextPoint} */ (nodes[nodes.length - 1]);
  }
  function paintConsoleMatches() {
    if (!window.CSS || !CSS.highlights) return;  /* still counted, and scrolled to */
    /** @type {Range[]} */
    var others = [];
    /** @type {Range[]} */
    var currents = [];
    consoleMatches.forEach(function (found, id) {
      if (document.getElementById(/** @type {string} */ (id)) === null) {
        consoleMatches.delete(id);
        return;
      }
      found.ranges.forEach(function (range, index) {
        (index === found.current ? currents : others).push(range);
      });
    });
    CSS.highlights.set("cui-match", new Highlight(...others));
    CSS.highlights.set("cui-match-current", new Highlight(...currents));
  }
  /* neither bubbles */
  document.addEventListener("beforetoggle", placeHelp, true);
  document.addEventListener("toggle", placeHelp, true);
  document.addEventListener("DOMContentLoaded", function () {
    openDialogs();
    showReloaded();
    startDownloads();
    syncNotifications();
    syncCharts();
    syncMaps();
    syncMeshes();
    syncWidgets();
    syncStream();
    loadCalendars();
    syncSidebarToggles();
    keepConsoles();
    keepEditors();
    new MutationObserver(function (changes) {
      /* first: what follows forgets the charts and the widgets that left the page */
      if (window.ComposeUI.widgets !== undefined) window.ComposeUI.widgets.keepViews();
      /* what a script draws in its own widget, maybe at each move of the mouse. Not what an
         answer changed in a view that the widget holds */
      if (changes.every(function (change) {
        var target = /** @type {Element} */ (change.target);
        var closest = target.closest("[data-web-widget], [data-web-cell], [data-cui-view]");
        return closest !== null && !closest.matches("[data-cui-view]");
      })) return;
      syncInvalidFields();
      syncSidebarToggles();
      openDialogs();
      startDownloads();
      syncNotifications();
      syncPage();
      syncCharts();
      syncMaps();
      syncMeshes();
      syncWidgets();
      syncStream();
      loadCalendars();
      keepConsoles();
      keepEditors();
    }).observe(document.body, {
      childList: true,
      subtree: true,
    });
  });
})();
