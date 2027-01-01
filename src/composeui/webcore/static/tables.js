/* the tables' script (see `WebTableRenderer` and `WebSourceTableRenderer`), run once after
   `page.js`, before the body is parsed: its listeners are there before the user can act */
(function () {
  /* a double click on a table's row, or Enter, activates it, unless on a cell's field,
     widget or editable text; a row with `data-activate-on-click`, a click without Ctrl,
     Shift or Meta instead of the double click, whose second click does nothing. On a row
     with `data-expand-on-click`, that click expands or collapses the row's detail instead,
     if it has one (its button), and the double click does nothing: Enter still activates
     it. Posted after the click or Enter selecting it, so the server handles it after (see
     `webcore/order.py`). Captured, as
     `page.js`'s Enter, which runs first: it dispatches the `activate` selecting the row. */
  document.addEventListener("keydown", function (event) {
    var target = /** @type {Element} */ (event.target);
    if (event.key === "Enter" && target.closest("input,select,button,[data-own-events]") === null) {
      activateRow(target, "key");
    }
  }, true);
  document.addEventListener("dblclick", function (event) {
    activateRow(/** @type {Element} */ (event.target), "dblclick");
  });
  document.addEventListener("click", function (event) {
    if (event.detail === 1 && !event.ctrlKey && !event.shiftKey && !event.metaKey) {
      activateRow(/** @type {Element} */ (event.target), "click");
    }
  });
  /* the second click of a double click on a row selects nothing (stopped before `page.js`'s
     listener, on the document): in a table that selects several rows, it would take back the
     first one's selection. It selects another row that came under the pointer, such as when
     the table moved down: the double click opens that one. A click while the rows are new
     since the first click selects nothing either: it lands on another row. The double click
     posts the rows' version as its first click saw them: when the answer to that click gives
     new rows, the server opens the row selected. */
  /** @type {{body: string, version: string | undefined, row: string | undefined,
      cells: string | undefined} | null} */
  var firstClick = null;
  window.addEventListener("click", function (event) {
    var row = selectedBy(/** @type {Element} */ (event.target));
    if (event.detail === 1) firstClick = null; // an older one, when this click selects no row
    if (row === null) return;
    var body = /** @type {HTMLElement} */ (row.parentElement);
    if (event.detail === 1) {
      firstClick = {body: body.id, version: body.dataset.version, row: row.dataset.activate,
        cells: row.dataset.cells};
    } else if (firstVersion(body) !== body.dataset.version || (event.detail === 2 &&
        firstClick?.body === body.id && firstClick.row === row.dataset.activate)) {
      event.stopPropagation();
    }
  }, true);
  /** @param {HTMLElement} body @returns {string | undefined} */
  function firstVersion(body) {
    return firstClick !== null && firstClick.body === body.id
      ? firstClick.version : body.dataset.version;
  }
  /* the row that a click on `target` selects, null for none: a cell that edits selects its
     row too, but its double click opens the cell's field, not the row (`rowOf`) */
  /** @param {Element} target @returns {HTMLElement | null} */
  function selectedBy(target) {
    if (target.closest("input,select,button,a,[data-own-events]") !== null) return null;
    return /** @type {HTMLElement | null} */ (target.closest("tr[data-activate]"));
  }
  /** @param {Element} target @returns {HTMLElement | null} */
  function rowOf(target) {
    return target.closest("[data-edit]") === null ? selectedBy(target) : null;
  }
  /** @param {Element} target @param {"key" | "click" | "dblclick"} how */
  function activateRow(target, how) {
    var row = rowOf(target);
    if (row === null) return;
    var expands = "expandOnClick" in row.dataset;
    var onClick = expands || "activateOnClick" in row.dataset;
    if ((how === "click" && !onClick) || (how === "dblclick" && onClick)) return;
    var event = "activate_row";
    if (how === "click" && expands) {
      if (row.querySelector(":scope > td > button[aria-expanded]") === null) return; // no detail
      event = "toggle_detail";
    }
    var body = /** @type {HTMLElement} */ (row.parentElement);
    /* the rows' version: the server opens (or expands) the row selected if the select
       posted before gave new rows */
    var version = how === "dblclick" ? firstVersion(body) : body.dataset.version;
    htmx.ajax("post", /** @type {string} */ (row.getAttribute("hx-post")), {
      source: body,
      values: {event: event, row: row.dataset.activate, version: version},
      swap: "none"
    });
  }
  /* a row's click, or a cell's edit, posts its index, or its position in a large table, with the
     version of the rows shown: once these changed, the server knows that it can name another row */
  document.addEventListener("htmx:config:request", function (event) {
    var ctx = event.detail.ctx;
    var values = /** @type {FormData} */ (ctx.request.body);
    if (values.get("event") === "start_edit") {
      /* with its row's cells, by which the server knows a row that new ones left as it was. A
         double click's as its first click saw them, as in `activateRow`; F2 sends no mouse
         event */
      var edited = /** @type {HTMLElement} */ (ctx.element.closest("tr"));
      var body = /** @type {HTMLElement} */ (edited.parentElement);
      var version = ctx.sourceEvent instanceof MouseEvent
        ? firstVersion(body) : body.dataset.version;
      values.set("version", String(version));
      values.set("cells", String(version === body.dataset.version
        ? edited.dataset.cells : firstClick?.cells));
      return;
    }
    if (values.get("event") !== "select") return;
    var row = ctx.element;
    if (row.tagName !== "TR") return;
    values.set("version",
      String(/** @type {HTMLElement} */ (row.parentElement).dataset.version));
    var by = /** @type {CustomEvent | null} */ (ctx.sourceEvent);
    if (by?.detail?.extended) values.set("extended", "true");
  });
  /* in a table that selects several rows (`aria-selected`), Shift+click and Shift+Space select
     the rows from the one clicked last. The browser would select the text between the two
     clicks instead: its press is refused, and the row takes the focus that it gives. */
  document.addEventListener("mousedown", function (event) {
    if (event.button !== 0 || !event.shiftKey) return;
    var target = /** @type {Element} */ (event.target);
    /* the clicks that select a row (see `page.js`), those on a cell that edits included */
    if (target.closest("input,select,button,[data-cui-link],[data-own-events]") !== null) return;
    var row = /** @type {HTMLElement | null} */ (
      target.closest("tr[data-activate][aria-selected]")
    );
    if (row === null) return;
    event.preventDefault();
    row.focus({preventScroll: true});
  });
  document.addEventListener("keydown", function (event) {
    var row = /** @type {Element} */ (event.target);
    if (event.key !== " " || !event.shiftKey || event.ctrlKey || event.altKey ||
        event.metaKey || !row.matches("tr[data-activate][aria-selected]")) return;
    event.preventDefault();  // the page's scroll
    if (event.repeat) return;
    row.dispatchEvent(new CustomEvent("activate", {bubbles: true, detail: {extended: true}}));
  });
  /* editing a table cell: the server swaps the table back with a field in the cell (see
     `WebTableRenderer`), posting its text on Enter or when the user leaves it. F2 on a row
     edits its first editable cell, as a double click on the cell does; the field comes
     with its text selected, and Escape puts the text back before leaving it. */
  document.addEventListener("keydown", function (event) {
    var target = /** @type {Element} */ (event.target);
    if (event.key !== "F2" || target.tagName !== "TR") return;
    var cell = target.querySelector("[data-edit]");
    if (cell !== null) {
      event.preventDefault();
      htmx.trigger(cell, "dblclick");
    }
  });
  /* a row's menu (see `WebTableRenderer`): its list, a popover, arrives in the answer to its
     "⋮" button's click, and shows if the button still has the focus. The keyboard's menu
     key, or Shift+F10, on a row clicks its button. The button takes the focus on its click,
     which Safari doesn't give a button. In the list, the arrow keys move through the
     entries. Escape, or an entry's click, closes the list and gives the focus back to the
     row; the focus moving out of the menu closes it too. The server sends the list of the
     row opened last with each swap of the body: it shows again only if it was open, or its
     button was clicked, not when the focus is on its button by chance. */
  /** @type {string | null} the id of the button whose list is open, or asked for */
  var openRowMenu = null;
  document.addEventListener("htmx:after:process", function (event) {
    var swapped = /** @type {HTMLElement} */ (event.target);
    swapped.querySelectorAll("[data-row-menu] > [popover]").forEach(function (list) {
      var button = /** @type {Element} */ (list.previousElementSibling);
      if (button.id !== openRowMenu) return;
      if (button === document.activeElement) {
        /** @type {HTMLElement} */ (list).showPopover();
      } else {
        openRowMenu = null;  /* the focus lost in the swap: closed */
      }
    });
  });
  /** @param {Element} target */
  function closeRowMenu(target) {
    var list = target.closest("[data-row-menu]")?.querySelector(":popover-open");
    if (list) /** @type {HTMLElement} */ (list).hidePopover();
    openRowMenu = null;
    /** @type {HTMLElement} */ (target.closest("tr")).focus();
  }
  document.addEventListener("keydown", function (event) {
    var target = /** @type {HTMLElement} */ (event.target);
    var isMenuKey = event.key === "ContextMenu" || (event.key === "F10" && event.shiftKey);
    if (isMenuKey && target.tagName === "TR") {
      var button = /** @type {HTMLButtonElement | null} */ (
        target.querySelector("[data-row-menu] > button:not([disabled])")
      );
      if (button === null) return;
      event.preventDefault();
      button.focus();
      button.click();
      return;
    }
    var menu = target.closest("[data-row-menu]");
    if (menu === null) return;
    var entries = /** @type {HTMLButtonElement[]} */ (
      Array.from(menu.querySelectorAll('[role="menuitem"]:not([disabled])'))
    );
    var at = entries.indexOf(/** @type {HTMLButtonElement} */ (target));
    if (event.key === "Escape") {
      closeRowMenu(target);
    } else if (event.key === "ArrowDown") {
      var next = entries[at + 1];
      if (next !== undefined) next.focus();
    } else if (event.key === "ArrowUp" && at > 0) {
      /** @type {HTMLButtonElement} */ (entries[at - 1]).focus();
    } else {
      return;
    }
    event.preventDefault();
    event.stopPropagation();  /* not `page.js`'s Escape, which hides the sidebar's drawer */
  }, true);
  document.addEventListener("click", function (event) {
    var target = /** @type {Element} */ (event.target);
    var button = target.closest("[data-row-menu] > button");
    if (button !== null) {
      /** @type {HTMLButtonElement} */ (button).focus();
      openRowMenu = button.id;
    }
    if (target.closest('[data-row-menu] [role="menuitem"]') !== null) closeRowMenu(target);
  });
  document.addEventListener("focusout", function (event) {
    var menu = /** @type {Element} */ (event.target).closest("[data-row-menu]");
    var to = /** @type {Node | null} */ (event.relatedTarget);
    if (menu === null || (to !== null && menu.contains(to))) return;
    var list = menu.querySelector(":popover-open");
    if (list) /** @type {HTMLElement} */ (list).hidePopover();
    /* a swap that removes the focused button gives the new one the focus: still open */
    setTimeout(function () {
      if (document.activeElement?.id !== openRowMenu) openRowMenu = null;
    });
  });
  /* captured, so before `page.js`'s Escape hiding the sidebar's drawer, which this script's
     listeners would else follow: its focus would leave the field first, posting its text */
  document.addEventListener("keydown", function (event) {
    var target = /** @type {HTMLInputElement} */ (event.target);
    if (event.key !== "Escape" || !("cell" in target.dataset)) return;
    target.value = /** @type {string} */ (target.dataset.original);
    delete target.dataset.typed;
    target.blur();
  }, true);
  document.addEventListener("htmx:after:process", function (event) {
    var field = /** @type {HTMLInputElement | null} */ (
      /** @type {Element} */ (event.target).querySelector("[data-cell]")
    );
    if (field === null || "typed" in field.dataset) return;
    /* htmx gives an `autofocus` field the focus only after this event */
    if (field.autofocus) field.focus();
    if (field === document.activeElement) field.select();
  });
  /* the field keeps the text the user is typing through a swap of its table (e.g. the
     answer to the double click's first click, selecting the row, arriving after a key):
     the server only gets the text at the end, so its copy of the table has the old. */
  document.addEventListener("input", function (event) {
    var target = /** @type {HTMLElement} */ (event.target);
    if ("cell" in target.dataset) target.dataset.typed = "";
  });
  document.addEventListener(window.ComposeUI.BEFORE_PART, function (event) {
    var field = /** @type {HTMLInputElement | null} */ (document.activeElement);
    if (field === null || !("typed" in field.dataset)) return;
    var swapped = /** @type {HTMLElement | null} */ (
      event.detail.fragment.querySelector("#" + CSS.escape(field.id))
    );
    if (swapped === null) return;
    swapped.setAttribute("value", field.value);
    swapped.dataset.typed = "";
  });
  /* a table's check-all box while some of its rows are checked: only a script shows a
     box partly checked */
  document.addEventListener("htmx:after:process", function (event) {
    var swapped = /** @type {Element} */ (event.target);
    swapped.querySelectorAll("[data-indeterminate]").forEach(function (box) {
      /** @type {HTMLInputElement} */ (box).indeterminate = true;
    });
  });
  /* a table's filter editor: its regular expression toggle shows only for a column a
     pattern filters, and the value's placeholder hints at what filters the column picked */
  document.addEventListener("change", function (event) {
    var form = /** @type {HTMLInputElement} */ (event.target).form;
    if (!form || form.querySelector("[data-filter-column]") === null) return;
    var column = /** @type {HTMLSelectElement} */ (form.querySelector("[data-filter-column]"));
    var option = /** @type {HTMLOptionElement} */ (column.selectedOptions[0]);
    var toggle = /** @type {HTMLElement} */ (form.querySelector("[data-filter-pattern]"));
    var patternHint = option.dataset.patternPlaceholder;
    toggle.hidden = patternHint === "";
    var isPattern =
      patternHint !== "" && /** @type {HTMLInputElement} */ (toggle.querySelector("input")).checked;
    var value = /** @type {HTMLInputElement} */ (form.querySelector('[name="value"]'));
    var hint = isPattern ? patternHint : option.dataset.placeholder;
    value.placeholder = /** @type {string} */ (hint);
  });
  /* An element moved loses the focus, which htmx gives back to a new element only. The swap runs
     within the same task. */
  /** @param {Element} element */
  function focusAfterSwap(element) {
    var field = /** @type {HTMLInputElement} */ (element);
    var start = field.type === "text" ? field.selectionStart : null;
    var end = field.type === "text" ? field.selectionEnd : null;
    queueMicrotask(function () {
      field.focus({preventScroll: true});
      if (start !== null) field.setSelectionRange(start, end);
    });
  }
  /* an answer that draws the whole table again, such as at new rows, keeps the editor that the
     user fills in, whose text the server doesn't have yet: the same element, with what was typed.
     Not one that the server opened since, or draws with other texts or columns. */
  document.addEventListener(window.ComposeUI.BEFORE_PART, function (event) {
    if (event.defaultPrevented) return;  /* refused (`page.js`): the editor stays as it is */
    event.detail.fragment.querySelectorAll("[data-filter-editor]").forEach(function (element) {
      var next = /** @type {HTMLElement} */ (element);
      var editor = document.getElementById(next.id);
      if (editor !== null && editor.dataset.filterEditor === next.dataset.filterEditor) {
        /* it takes the focus as it opens only: the user may type elsewhere since */
        editor.querySelectorAll("[autofocus]").forEach(function (field) {
          field.removeAttribute("autofocus");
        });
        var focused = document.activeElement;
        if (focused !== null && editor.contains(focused)) focusAfterSwap(focused);
        next.replaceWith(editor);
      }
    });
  });
  /* a large table draws the rows around the view alone (see `WebSourceTableRenderer`): once
     the user stops scrolling its frame outside them, post the row under the headers and
     how far down the rows it is, in rows' heights, which the frame's hidden fields take,
     with the first row drawn: the rows that the server sent last may never have come.
     A filler stands for its rows, scaled past the rows the scroll bar's height stands for:
     the row is where the scroll position falls among the rows each filler stands for.
     Scrolling doesn't bubble: captured. */
  var WINDOW_SCROLL_MS = 100;
  /** @param {HTMLElement} frame */
  function fetchWindow(frame) {
    var rows = frame.querySelectorAll("tr[data-window-row]");
    if (rows.length === 0) return;
    var view = frame.getBoundingClientRect();
    var head = /** @type {Element} */ (frame.querySelector("thead")).getBoundingClientRect().height;
    var top = view.top + frame.clientTop + head;  /* under the frame's border and headers */
    var bottom = view.bottom - frame.clientTop;
    var firstRow = /** @type {Element} */ (rows[0]);
    var first = firstRow.getBoundingClientRect();
    var last = /** @type {Element} */ (rows[rows.length - 1]).getBoundingClientRect();
    if (first.top <= top && last.bottom >= bottom) return;  // drawn already
    var body = /** @type {Element} */ (frame.querySelector("tbody")).getBoundingClientRect();
    var table = /** @type {Element} */ (frame.querySelector("table"));
    var count = Number(table.getAttribute("aria-rowcount")) - 1;
    var drawn = Number(firstRow.getAttribute("aria-rowindex")) - 2;  /* the first row drawn */
    var at = top - body.top;  /* the rows' offset under the headers */
    var above = first.top - body.top;
    var below = last.bottom - body.top;
    var shown;
    if (at < above) {
      shown = (at / above) * drawn;
    } else if (at < below) {
      shown = drawn + (at - above) / first.height;
    } else {
      var after = count - drawn - rows.length;
      var past = body.height > below ? ((at - below) / (body.height - below)) * after : 0;
      shown = drawn + rows.length + past;
    }
    var offset = /** @type {HTMLInputElement} */ (frame.querySelector("[data-scroll-offset]"));
    offset.value = String(at / first.height);
    var held = /** @type {HTMLInputElement} */ (frame.querySelector("[data-scroll-drawn]"));
    held.value = String(drawn);
    var start = /** @type {HTMLInputElement} */ (frame.querySelector("[data-scroll-start]"));
    start.value = String(Math.min(Math.max(Math.floor(shown), 0), Math.max(count - 1, 0)));
    postWindow(start);
  }
  /** A copy of the field posts it, and stays in the page until its answer shows, also when another
     answer replaces the field: it says which places are posted. The rows of a place posted
     already come with its answer.
     @param {HTMLInputElement} start */
  function postWindow(start) {
    var frame = /** @type {Element} */ (start.closest("[data-virtual-scroll]"));
    /* not by the row, which the page finds again as other rows come (a filler's scale) */
    var place = String(frame.scrollTop);
    var values = start.getAttribute("hx-vals");
    var isPosted = Array.from(document.querySelectorAll("[data-scroll-copy]")).some(
      function (element) {
        var other = /** @type {HTMLInputElement} */ (element);
        return other.dataset.scrollCopy === frame.id && other.dataset.scrollPlace === place &&
          other.getAttribute("hx-vals") === values;
      }
    );
    if (isPosted) return;
    var copy = /** @type {HTMLInputElement} */ (start.cloneNode());
    copy.value = start.value;
    copy.removeAttribute("data-scroll-start");
    copy.dataset.scrollCopy = frame.id;
    copy.dataset.scrollPlace = place;
    copy.addEventListener("htmx:config:request", function (event) {
      event.detail.ctx.xhr.addEventListener(window.ComposeUI.ANSWER_SHOWN, function () {
        copy.remove();
      });
    });
    document.body.append(copy);
    htmx.process(copy);
    window.ComposeUI.dispatch(copy, "scroll-window");
  }
  /** @param {HTMLElement} frame */
  function fetchWindowSoon(frame) {
    clearTimeout(frame.windowTimer);
    frame.windowTimer = setTimeout(function () { fetchWindow(frame); }, WINDOW_SCROLL_MS);
  }
  /* where the user scrolled each frame, by its id, and what the frame's `data-virtual-scroll`
     held: a frame drawn again, such as when its page shows again, is at its top, and goes back
     there. The server changes that value with the sort, the search, the filters or the source,
     whose rows start from the first. Kept for this tab while it loads the page again, and for
     one session: another one's frames have the same ids. */
  var SCROLLED_KEY = "cui-scrolled";
  /** @type {{[id: string]: {place: string | undefined, top: number}}} */
  var scrolled = {};
  var isLoaded = false;
  function loadScrolled() {
    isLoaded = true;
    try {
      var kept = JSON.parse(sessionStorage.getItem(SCROLLED_KEY) || "null");
      if (kept !== null && kept.session === document.body.dataset.session) {
        scrolled = kept.frames || {};
      }
    } catch (error) { /* no storage */ }
  }
  document.addEventListener("scroll", function (event) {
    var target = event.target;
    if (!(target instanceof HTMLElement) || !("virtualScroll" in target.dataset)) return;
    scrolled[target.id] = { place: target.dataset.virtualScroll, top: target.scrollTop };
    fetchWindowSoon(target);
  }, true);
  /** @param {Element} root */
  function placeFrames(root) {
    var frames = Array.from(root.querySelectorAll("[data-virtual-scroll]"));
    if (root.matches("[data-virtual-scroll]")) frames.push(root);  // swapped alone
    frames.forEach(function (element) {
      var frame = /** @type {HTMLElement} */ (element);
      var kept = scrolled[frame.id];
      if (kept !== undefined && kept.place === frame.dataset.virtualScroll) {
        frame.scrollTop = kept.top;
        // fewer rows since: not back there once there are more. A frame hidden has no scroll
        if (frame.clientHeight > 0) kept.top = frame.scrollTop;
      }
      fetchWindow(frame);  // the server may draw others, such as those of another tab
    });
  }
  document.addEventListener("htmx:after:process", function (event) {
    var elt = /** @type {Element} */ (event.target);
    if (!isLoaded) loadScrolled();  // the page's own first load
    placeFrames(elt);
    /* the rows alone, new ones or those around where another tab of the session scrolled. This
       tab's frame has the headers of an older sort, when another tab sorted since: the page then
       asks for the frame */
    if (elt.matches("[data-virtual-scroll] tbody")) {
      var rows = /** @type {HTMLElement} */ (elt);
      var frame = /** @type {HTMLElement} */ (rows.closest("[data-virtual-scroll]"));
      var table = /** @type {Element} */ (rows.closest("table"));
      table.setAttribute("aria-rowcount", String(Number(rows.dataset.rowCount) + 1));
      if (rows.dataset.asked === frame.dataset.virtualScroll) {
        fetchWindowSoon(frame);
      } else {
        var start = /** @type {HTMLInputElement} */ (frame.querySelector("[data-scroll-start]"));
        start.setAttribute("hx-vals", '{"event": "scroll", "asked": ""}');  // no sort's number
        postWindow(start);
      }
    }
  });
  window.addEventListener("pagehide", function () {
    try {
      sessionStorage.setItem(SCROLLED_KEY, JSON.stringify(
        { session: document.body.dataset.session, frames: scrolled }));
    } catch (error) { /* no storage: the frames start from their top */ }
  });
  /* Ctrl+C in a large table's frame copies its selected rows, unless the user selected text
     there, which the browser copies: the server answers them in the hidden element posting
     the copy, or for many rows the address where the page fetches them. Firefox and Safari
     let the page write the clipboard only during the user's Ctrl+C, before the answer: the
     clipboard gets an item then, its text a promise the answer keeps (`copyAnswers`). No row
     selected, it's refused: the clipboard keeps its text. A browser without `ClipboardItem`
     writes the text once answered. */
  /** @type {{resolve: (text: string) => void, reject: (error: Error) => void}[]} */
  var copyAnswers = [];
  /* a post refused, such as from a table disabled since, or lost brings no text: its place in the
     list would take the next copy's */
  document.addEventListener("htmx:before:request", function (event) {
    if (!event.detail.ctx.element.matches("[data-copied]")) return;
    var answer = copyAnswers[copyAnswers.length - 1];  /* sent as the user copies */
    event.detail.ctx.xhr.addEventListener(window.ComposeUI.ANSWER_SHOWN, function () {
      if (answer === undefined || !copyAnswers.includes(answer)) return;
      copyAnswers.splice(copyAnswers.indexOf(answer), 1);
      answer.reject(new Error("no answer"));
    });
  });
  /* cancels the text being fetched for a copy */
  var copying = new AbortController();
  document.addEventListener("copy", function (event) {
    /* what the user copied before would come late and replace this in the clipboard. Its
       answer still takes its place in the list */
    copying.abort();
    copyAnswers.forEach(function (answer) { answer.reject(new Error("copied again")); });
    var target = event.target;
    var frame = target instanceof Element ? target.closest("[data-virtual-scroll]") : null;
    if (frame === null || !(/** @type {Selection} */ (document.getSelection()).isCollapsed)) {
      return;
    }
    event.preventDefault();
    if (window.ClipboardItem && navigator.clipboard && navigator.clipboard.write) {
      /** @type {Promise<string>} */
      var text = new Promise(function (resolve, reject) {
        copyAnswers.push({ resolve: resolve, reject: reject });
      });
      var item = new ClipboardItem({
        "text/plain": text.then(function (copied) {
          return new Blob([copied], { type: "text/plain" });
        }),
      });
      navigator.clipboard.write([item]).catch(function () {});  /* nothing to copy */
    }
    var parent = /** @type {Element} */ (frame.parentElement);
    var copied = /** @type {Element} */ (parent.querySelector("[data-copied]"));
    window.ComposeUI.dispatch(copied, "copy-rows");
  });
  document.addEventListener("htmx:after:process", function (event) {
    /* the answer comes on its own, or in the whole table swapped in */
    var elt = /** @type {Element} */ (event.target);
    var copied = elt.matches("[data-copy-answer]") ? elt : elt.querySelector("[data-copy-answer]");
    if (copied === null) return;
    var answer = copyAnswers.shift();
    copying.abort();  /* that of an earlier copy, in a browser without `ClipboardItem` */
    var from = copied.getAttribute("data-copy-from");
    if (from === null) {
      giveCopied(/** @type {string} */ (copied.textContent), answer);
      return;
    }
    copying = new AbortController();
    window.ComposeUI.fetch(from, copying.signal).then(function (response) {
      if (!response.ok) throw new Error("no text to copy");
      return response.text();
    }).then(function (text) {
      giveCopied(text, answer);
    }).catch(function () {  /* no answer, one cut or cancelled: the clipboard keeps its text */
      giveCopied("", answer);
    });
  });
  /**
   * @param {string} text
   * @param {{resolve: (text: string) => void, reject: (error: Error) => void} | undefined} answer
   */
  function giveCopied(text, answer) {
    if (answer !== undefined) {
      if (text !== "") answer.resolve(text);
      else answer.reject(new Error("no row selected"));
    } else if (text !== "" && navigator.clipboard) {
      navigator.clipboard.writeText(text).catch(function () {});
    }
  }
  /* a cell's text that its column ended with "…" (`truncate`, the text's own after a mark)
     shows whole on hover; set then, on a cell cut only: a title on each cell would send each
     text twice, and show a cell's text whole under it */
  document.addEventListener("pointerover", function (event) {
    var cell = /** @type {Element} */ (event.target).closest("td.truncate");
    if (cell === null) return;
    var cut = [cell].concat(Array.from(cell.querySelectorAll(".truncate")));
    if (cut.some(function (part) { return part.scrollWidth > part.clientWidth; })) {
      cell.setAttribute("title", /** @type {string} */ (cell.textContent));
    } else {
      cell.removeAttribute("title");
    }
  });
})();
