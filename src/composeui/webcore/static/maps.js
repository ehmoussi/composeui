/* maps (see `WebMapRenderer`): deck.gl draws each `[data-map]` element from its JSON.
   The page loads this script and deck.gl only once it shows its first map, from a swap
   too (see `page.js`), which then calls `sync` at each change of the page. Tile
   fetches identify the page by its origin, never its path, and never carry credentials
   to the tile provider. */
(function () {
  /** @type {Map<HTMLElement, any>} each element drawn to its deck.gl `Deck` */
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
   * @param {{latitude: number, longitude: number, zoom?: number}} state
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
  /** @param {HTMLElement} element */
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
        var text = spec.texts && info.layer && info.index >= 0 ? spec.texts[info.index] : "";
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
      /** @param {{coordinate?: [number, number]}} info */
      onClick: function (info) {
        if (spec.enabled && info.coordinate) mapPost(element, "click", {
          longitude: info.coordinate[0], latitude: info.coordinate[1]
        });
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
    return map;
  }
  /* the maps shown, and those swapped out finalized */
  function syncMaps() {
    maps.forEach(function (map, element) {
      if (!element.isConnected) {
        /** @type {ResizeObserver} */ (element.mapObserver).disconnect();
        map.finalize();
        maps.delete(element);
      }
    });
    document.querySelectorAll("[data-map]").forEach(function (element) {
      if (!(element instanceof HTMLElement)) return;
      if (!maps.has(element) && element.clientWidth > 0) maps.set(element, drawMap(element));
    });
  }
  window.ComposeUI.maps = {sync: syncMaps};
})();
