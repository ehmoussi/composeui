/* maps (see `WebMapRenderer`): deck.gl draws each `[data-map]` element from its JSON.
   The page loads this script and deck.gl only once it shows its first map, from a swap
   too (see `page.js`), which then calls `sync` at each change of the page. A swap gives a map a
   new element: the `Deck` moves into it with its tiles, and takes the new points. Tile
   fetches identify the page by its origin, never its path, and never carry credentials
   to the tile provider. */
(function () {
  /** @type {Map<HTMLElement, DrawnMap>} each element drawn to its map */
  var maps = new Map();
  /* counts the states that code shows, each unlike the others: deck.gl ignores one equal to the
     last that code gave it, also once the user moved the map since */
  var shownCount = 0;
  /**
   * `state` with its center in the world, the longitude from -180 to 180.
   * @template {{latitude: number, longitude: number}} State
   * @param {State} state @returns {State}
   */
  function centeredInWorld(state) {
    return Object.assign({}, state, {
      latitude: Math.max(-85.05112878, Math.min(85.05112878, state.latitude)),
      longitude: ((state.longitude + 180) % 360 + 360) % 360 - 180
    });
  }
  /**
   * What deck.gl takes to show `state`. Without `normalize: false`, it raises the zoom until the
   * world fills the height, but only at its first draw, at a new height and at a move of the
   * user: the zoom of the fit then depends on which came last.
   * @param {MapState} state
   */
  function shownState(state) {
    return Object.assign({}, state, {
      minZoom: -1, maxZoom: 18, normalize: false, shown: ++shownCount
    });
  }
  /**
   * @param {HTMLElement} element @param {string} event
   * @param {{latitude: number, longitude: number, zoom?: number, number?: number,
   *   point?: number, point_latitude?: number, point_longitude?: number}} state
   */
  function mapPost(element, event, state) {
    htmx.ajax("post", "/_composeui/widget/" + element.dataset.widget, {
      source: element,
      values: Object.assign({event: event}, centeredInWorld(state)),
      swap: "none"
    });
  }
  /** @param {HTMLElement} element @param {[number, number]} span */
  function fittedMapZoom(element, span) {
    if (span[0] === 0 && span[1] === 0) return 12;
    /** @type {number[]} */
    var scales = [];
    [element.clientWidth, element.clientHeight].forEach(function (size, index) {
      var extent = /** @type {number} */ (span[index]);
      if (extent > 0) scales.push(Math.max(1, size - 64) / (256 * extent));
    });
    return Math.max(0, Math.min(19, Math.log2(Math.min.apply(null, scales))));
  }
  /** @param {number} latitude */
  function mercator(latitude) {
    var sine = Math.sin(latitude * Math.PI / 180);
    return 0.5 - Math.log((1 + sine) / (1 - sine)) / (4 * Math.PI);
  }
  /**
   * The index of the point under a click, the one on top: a selected one, else the one drawn last.
   * Else the nearest within 5 pixels of its edge, or -1. As Qt's (`pointAt` in `map.qml`).
   * @param {MapSpec} spec @param {number[]} selected
   * @param {[number, number]} coordinate @param {number} zoom
   */
  function pointAt(spec, selected, coordinate, zoom) {
    var world = 512 * Math.pow(2, zoom);
    var clickedY = mercator(coordinate[1]);
    var count = spec.points.length;
    var nearest = -1;
    var least = 5;
    for (var i = selected.length + count - 1; i >= 0; --i) {
      var index = i < count ? i : /** @type {number} */ (selected[i - count]);
      var point = /** @type {[number, number]} */ (spec.points[index]);
      var dx = (point[0] - coordinate[0]) / 360;
      dx -= Math.round(dx);
      var distance = world * Math.hypot(dx, mercator(point[1]) - clickedY) -
        (spec.radii ? /** @type {number} */ (spec.radii[index]) : 3);
      if (distance <= 0) return index;
      if (distance < least) {
        nearest = index;
        least = distance;
      }
    }
    return nearest;
  }
  /** The points selected, as the server's last answer says. @param {HTMLElement} element */
  function selectedText(element) {
    var selected = document.getElementById(element.dataset.widget + "-selected");
    return (selected && selected.dataset.mapSelected) || "[]";
  }
  /** @param {HTMLElement} element @returns {MapSpec} */
  function mapSpec(element) {
    return JSON.parse(/** @type {string} */ (element.dataset.map));
  }
  /** @param {HTMLElement} element @returns {DrawnMap} */
  function drawMap(element) {
    element.setAttribute("aria-busy", "true");
    var spec = mapSpec(element);
    /* the user moved the map since the app's last center or zoom: theirs stays, with new points
       or at a new size, also before the server knows it */
    var hasMoved = false;
    /** @type {MapState} */
    var state = givenState();
    function givenState() {
      return {
        latitude: spec.latitude, longitude: spec.longitude,
        zoom: (spec.zoom === null ? fittedMapZoom(element, spec.span) : spec.zoom) - 1
      };
    }
    function tilesLayer() {
      return new deck.TileLayer({
        id: "streets", data: "https://tile.openstreetmap.org/{z}/{x}/{y}.png",
        tileSize: 256, minZoom: 0, maxZoom: 19,
        maxCacheSize: 128,
        onViewportLoad: function () { element.setAttribute("aria-busy", "false"); },
        /** @param {{url: string, signal: AbortSignal}} tile */
        getTileData: function (tile) {
          return fetch(tile.url, {
            signal: tile.signal, credentials: "omit", referrerPolicy: "origin"
          })
            .then(function (response) {
              if (!response.ok) throw new Error("Map tiles unavailable");
              return response.blob();
            }).then(function (blob) { return createImageBitmap(blob); });
        },
        /** @param {any} props */
        renderSubLayers: function (props) {
          var bounds = props.tile.boundingBox;
          return new deck.BitmapLayer(props, {
            data: null, image: props.data,
            bounds: [bounds[0][0], bounds[0][1], bounds[1][0], bounds[1][1]]
          });
        }
      });
    }
    /** @type {number[][] | null} */
    var fills = null;
    function pointsLayer() {
      /* in the colors, not the layer's own `opacity`, to which deck.gl applies a gamma */
      var alpha = Math.round(255 * spec.opacity);
      /* each point's color once, not at each call of the accessor */
      fills = spec.colors && spec.colors.map(function (color) {
        return [parseInt(color.slice(1, 3), 16), parseInt(color.slice(3, 5), 16),
          parseInt(color.slice(5, 7), 16), alpha];
      });
      return new deck.ScatterplotLayer({
        id: "pickups", data: spec.points,
        getPosition: function (/** @type {[number, number]} */ point) { return point; },
        getRadius: spec.radii ? function (/** @type {[number, number]} */ _point,
          /** @type {{index: number}} */ info) {
          return /** @type {number[]} */ (spec.radii)[info.index];
        } : 3,
        radiusUnits: "pixels", pickable: spec.texts !== null,
        getFillColor: fills ? function (/** @type {[number, number]} */ _point,
          /** @type {{index: number}} */ info) {
          return /** @type {number[][]} */ (fills)[info.index];
        } : [37, 99, 235, alpha]
      });
    }
    /** @type {number[]} the indexes of the points selected */
    var selected = [];
    var shownText = "[]";
    /* the selected points, opaque, in a dark ring and a white one, over the others */
    function selectedLayers() {
      return [[4, [17, 24, 39, 255]], [2, [255, 255, 255, 255]], [0, null]].map(function (ring) {
        return new deck.ScatterplotLayer({
          id: "selected-" + ring[0], data: selected,
          getPosition: function (/** @type {number} */ index) { return spec.points[index]; },
          getRadius: function (/** @type {number} */ index) {
            return (spec.radii ? /** @type {number} */ (spec.radii[index]) : 3) +
              /** @type {number} */ (ring[0]);
          },
          radiusUnits: "pixels", pickable: spec.texts !== null,
          getFillColor: function (/** @type {number} */ index) {
            return ring[1] ||
              (fills ? /** @type {number[]} */ (fills[index]).slice(0, 3) : [37, 99, 235]);
          }
        });
      });
    }
    /* the same layers as long as they show the same: the first holds the tiles loaded */
    var tiles = spec.tiles ? tilesLayer() : null;
    var points = pointsLayer();
    /* deck.gl listens to the pointer on its parent: a box of its own, which moves with it */
    var box = document.createElement("div");
    box.style.cssText = "position:absolute;inset:0";
    element.appendChild(box);
    function layers() {
      /** @type {any[]} */
      var shown = tiles === null ? [points] : [tiles, points];
      return selected.length === 0 ? shown : shown.concat(selectedLayers());
    }
    function view() {
      return new deck.MapView({
        /* the world drawn again on each side: else the points and the tiles across the date line
           from the center are missing */
        repeat: true,
        controller: spec.enabled && {dragRotate: false, touchRotate: false, keyboard: false}
      });
    }
    /** @type {number | undefined} */
    var timer;
    var map = new deck.Deck({
      parent: box, width: "100%", height: "100%",
      views: view(),
      initialViewState: shownState(state),
      layers: layers(),
      /* the hovered point's text, which deck.gl writes as text, never as HTML */
      /** @param {{index: number, layer: any}} info */
      getTooltip: function (info) {
        var index = info.layer && info.layer.id !== "pickups" ? selected[info.index] : info.index;
        var text = spec.texts && info.layer && index !== undefined ? spec.texts[index] : "";
        return text ? {text: text} : null;
      },
      /* deck.gl makes its parent a stop of Tab: the region around it is one, which takes the keys */
      onLoad: function () { box.removeAttribute("tabindex"); },
      onAfterRender: function () {
        if (!spec.tiles) element.setAttribute("aria-busy", "false");
      },
      /** @param {{viewState: MapState, interactionState?: Record<string, boolean>}} event */
      onViewStateChange: function (event) {
        state = centeredInWorld(event.viewState);
        var interaction = event.interactionState || {};
        /* returned: deck.gl shows it, so that the user can't drag the map out of sight. Not in a
           double click's zoom, which passes the longitude 180: deck.gl stops it at another state
           than its own */
        var shown = interaction.inTransition ? event.viewState : state;
        if (!interaction.isDragging && !interaction.isPanning && !interaction.isZooming &&
            !interaction.isRotating) return shown;
        hasMoved = true;
        clearTimeout(timer);
        timer = setTimeout(function () {
          if (!element.isConnected) return;
          mapPost(element, "viewport", {
            number: spec.number,
            latitude: state.latitude, longitude: state.longitude, zoom: state.zoom + 1
          });
        }, 150);
        return shown;
      },
      /** @param {{coordinate?: [number, number], viewport?: {zoom: number}}} info */
      onClick: function (info) {
        if (!spec.enabled || !info.coordinate || !info.viewport) return;
        var click = {longitude: info.coordinate[0], latitude: info.coordinate[1]};
        var index = pointAt(spec, selected, info.coordinate, info.viewport.zoom);
        var point = spec.points[index];
        /* with its place: the server may have other points by now */
        mapPost(element, "click", point === undefined ? click : Object.assign(click, {
          point: index, point_longitude: point[0], point_latitude: point[1]
        }));
      }
    });
    var observer = new ResizeObserver(function () {
      if (hasMoved || spec.zoom !== null) return;
      if (element.clientWidth === 0 || element.clientHeight === 0) return;
      show(givenState());
    });
    /** Show another state than the map's own: deck.gl draws the map again even for the same one.
     * @param {MapState} next */
    function show(next) {
      if (next.latitude === state.latitude && next.longitude === state.longitude &&
          next.zoom === state.zoom) return;
      state = next;
      map.setProps({initialViewState: shownState(state)});
    }
    /** @param {KeyboardEvent} event */
    function moveByKey(event) {
      if (!spec.enabled) return;
      var next = Object.assign({}, state);
      var step = 360 / Math.pow(2, state.zoom + 4);
      if (event.key === "+" || event.key === "=") next.zoom = Math.min(18, state.zoom + 1);
      else if (event.key === "-") next.zoom = Math.max(-1, state.zoom - 1);
      else if (event.key === "ArrowLeft") next.longitude -= step;
      else if (event.key === "ArrowRight") next.longitude += step;
      else if (event.key === "ArrowUp") next.latitude += step;
      else if (event.key === "ArrowDown") next.latitude -= step;
      else return;
      hasMoved = true;
      event.preventDefault();
      next = centeredInWorld(next);
      var number = spec.number;
      show(next);
      window.ComposeUI.onceReleased(function () {
        mapPost(element, "viewport", {
          number: number,
          latitude: next.latitude, longitude: next.longitude, zoom: next.zoom + 1
        });
      });
    }
    function listen() {
      observer.observe(element);
      element.addEventListener("keydown", moveByKey);
    }
    listen();
    function readSelected() {
      shownText = selectedText(element);
      selected = JSON.parse(shownText);
    }
    /** Move the map into the element that a swap gave it, and show what this one says.
     * @param {HTMLElement} next */
    function moveInto(next) {
      var last = spec;
      next.setAttribute("aria-busy", /** @type {string} */ (element.getAttribute("aria-busy")));
      observer.disconnect();
      element = next;
      element.appendChild(box);
      spec = mapSpec(element);
      if (spec.tiles !== last.tiles) {
        tiles = spec.tiles ? tilesLayer() : null;
        element.setAttribute("aria-busy", "true");
      }
      /* the text of a point that may be gone: the pointer's next move shows the one under it */
      box.querySelectorAll(".deck-tooltip").forEach(function (tooltip) {
        /** @type {HTMLElement} */ (tooltip).style.display = "none";
      });
      points = pointsLayer();
      readSelected();
      map.setProps({layers: layers()});
      /* only then: another view ends the user's gesture */
      if (spec.enabled !== last.enabled) map.setProps({views: view()});
      /* a map disabled takes no move, not even the last one, if the server doesn't know it */
      if (spec.number !== last.number || !spec.enabled) {
        hasMoved = false;
        clearTimeout(timer);
      }
      /* without a size, the zoom fits once the map has one */
      if (!hasMoved) show(givenState());
      listen();
    }
    return {
      moveInto: moveInto,
      showSelected: function () {
        if (selectedText(element) === shownText) return;
        readSelected();
        map.setProps({layers: layers()});
      },
      close: function () {
        observer.disconnect();
        clearTimeout(timer);
        map.finalize();
      }
    };
  }
  /* the maps shown; those swapped out moved into their new element, else finalized */
  function syncMaps() {
    /** @type {Map<string | undefined, DrawnMap>} the maps swapped out, by their widget's id */
    var left = new Map();
    maps.forEach(function (map, element) {
      if (element.isConnected) return;
      maps.delete(element);
      left.set(element.dataset.widget, map);
    });
    document.querySelectorAll("[data-map]").forEach(function (element) {
      if (!(element instanceof HTMLElement) || maps.has(element)) return;
      var map = left.get(element.dataset.widget);
      if (map !== undefined) {
        left.delete(element.dataset.widget);
        map.moveInto(element);
        maps.set(element, map);
      } else if (element.clientWidth > 0) {
        maps.set(element, drawMap(element));
      }
    });
    maps.forEach(function (map) { map.showSelected(); });
    left.forEach(function (map) { map.close(); });
  }
  window.ComposeUI.maps = {sync: syncMaps};
})();
