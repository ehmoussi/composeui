/* maps (see `WebMapRenderer`): deck.gl draws each `[data-map]` element from its JSON.
   The page loads this script and deck.gl only once it shows its first map, from a swap
   too (see `page.js`), which then calls `sync` at each change of the page. Tile
   fetches identify the page by its origin, never its path, and never carry credentials
   to the tile provider. */
(function () {
  /** @type {Map<HTMLElement, DrawnMap>} */
  var maps = new Map();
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
    return Object.assign({}, state, {minZoom: -1, maxZoom: 18, normalize: false});
  }
  /**
   * @param {HTMLElement} element @param {string} event
   * @param {{latitude: number, longitude: number, zoom?: number, point?: number,
   *   point_latitude?: number, point_longitude?: number}} state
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
  /** @param {HTMLElement} element @returns {DrawnMap} */
  function drawMap(element) {
    element.setAttribute("aria-busy", "true");
    /** @type {MapSpec} */
    var spec = JSON.parse(/** @type {string} */ (element.dataset.map));
    var autoFit = spec.zoom === null;
    /** @type {MapState} */
    var state = {
      latitude: spec.latitude, longitude: spec.longitude,
      zoom: (spec.zoom === null ? fittedMapZoom(element, spec.span) : spec.zoom) - 1
    };
    /** @type {any[]} */
    var layers = [];
    if (spec.tiles) {
      layers.push(new deck.TileLayer({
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
      }));
    }
    /* in the colors, not the layer's own `opacity`, to which deck.gl applies a gamma */
    var alpha = Math.round(255 * spec.opacity);
    /* each point's color once, not at each call of the accessor */
    var fills = spec.colors && spec.colors.map(function (color) {
      return [parseInt(color.slice(1, 3), 16), parseInt(color.slice(3, 5), 16),
        parseInt(color.slice(5, 7), 16), alpha];
    });
    layers.push(new deck.ScatterplotLayer({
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
    }));
    /** @type {number[]} */
    var selected = [];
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
    /** @type {number | undefined} */
    var timer;
    var map = new deck.Deck({
      parent: element, width: "100%", height: "100%",
      /* the world drawn again on each side: else the points and the tiles across the date line
         from the center are missing */
      views: new deck.MapView({repeat: true}),
      initialViewState: shownState(state),
      controller: spec.enabled ? {dragRotate: false, touchRotate: false, keyboard: false} : false,
      layers: layers,
      /* the hovered point's text, which deck.gl writes as text, never as HTML */
      /** @param {{index: number, layer: any}} info */
      getTooltip: function (info) {
        var index = info.layer && info.layer.id !== "pickups" ? selected[info.index] : info.index;
        var text = spec.texts && info.layer && index !== undefined ? spec.texts[index] : "";
        return text ? {text: text} : null;
      },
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
        autoFit = false;
        clearTimeout(timer);
        timer = setTimeout(function () {
          if (!element.isConnected) return;
          mapPost(element, "viewport", {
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
      if (!autoFit || element.clientWidth === 0 || element.clientHeight === 0) return;
      state.zoom = fittedMapZoom(element, spec.span) - 1;
      map.setProps({initialViewState: shownState(state)});
    });
    element.mapObserver = observer;
    observer.observe(element);
    element.addEventListener("keydown", function (event) {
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
      autoFit = false;
      event.preventDefault();
      state = next = centeredInWorld(next);
      map.setProps({initialViewState: shownState(next)});
      window.ComposeUI.onceReleased(function () {
        mapPost(element, "viewport", {
          latitude: next.latitude, longitude: next.longitude, zoom: next.zoom + 1
        });
      });
    });
    var shownText = "[]";
    return {
      deck: map,
      /* the other layers stay as they are, with the tiles loaded */
      showSelected: function () {
        var text = selectedText(element);
        if (text === shownText) return;
        shownText = text;
        selected = JSON.parse(text);
        map.setProps({layers: layers.concat(selectedLayers())});
      }
    };
  }
  /* the maps shown, and those swapped out finalized */
  function syncMaps() {
    maps.forEach(function (map, element) {
      if (!element.isConnected) {
        /** @type {ResizeObserver} */ (element.mapObserver).disconnect();
        map.deck.finalize();
        maps.delete(element);
      }
    });
    document.querySelectorAll("[data-map]").forEach(function (element) {
      if (!(element instanceof HTMLElement)) return;
      if (!maps.has(element) && element.clientWidth > 0) maps.set(element, drawMap(element));
      var map = maps.get(element);
      if (map !== undefined) map.showSelected();
    });
  }
  window.ComposeUI.maps = {sync: syncMaps};
})();
