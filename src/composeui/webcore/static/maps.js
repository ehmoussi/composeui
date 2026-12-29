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
   * @param {[number, number][]} places @param {number[] | null} radii
   * @param {number[]} selected @param {[number, number]} coordinate @param {number} zoom
   */
  function pointAt(places, radii, selected, coordinate, zoom) {
    var world = 512 * Math.pow(2, zoom);
    var clickedY = mercator(coordinate[1]);
    var count = places.length;
    var nearest = -1;
    var least = 5;
    for (var i = selected.length + count - 1; i >= 0; --i) {
      var index = i < count ? i : /** @type {number} */ (selected[i - count]);
      var point = /** @type {[number, number]} */ (places[index]);
      var dx = (point[0] - coordinate[0]) / 360;
      dx -= Math.round(dx);
      var distance = world * Math.hypot(dx, mercator(point[1]) - clickedY) -
        (radii ? /** @type {number} */ (radii[index]) : 3);
      if (distance <= 0) return index;
      if (distance < least) {
        nearest = index;
        least = distance;
      }
    }
    return nearest;
  }
  /** The element of a part that the map goes with; null: the page has none, or an older one, as
   * another tab of the session got the new one.
   * @param {HTMLElement} element @param {MapSpec} spec @param {MapPart} name */
  function partOf(element, spec, name) {
    var part = document.getElementById(element.dataset.widget + "-" + name);
    return part !== null && Number(part.dataset.number) === spec.parts[name] ? part : null;
  }
  /** @param {HTMLElement} part @returns {any} */
  function contentOf(part) {
    return JSON.parse(/** @type {string} */ (part.dataset.content));
  }
  /** @type {MapMarks} */
  var NO_MARKS = {colors: null, radii: null, texts: null};
  /* the time for the answer that brings again what a lost one held, before the page asks */
  var PARTS_WAIT_MS = 1000;
  /* what no point and no area selected gives */
  var NONE_SELECTED = '{"points":[],"areas":[]}';
  /** The points and areas selected, as the server's last answer says. @param {HTMLElement} element */
  function selectedText(element) {
    var selected = document.getElementById(element.dataset.widget + "-selected");
    return (selected && selected.dataset.mapSelected) || NONE_SELECTED;
  }
  /**
   * Each color as deck.gl takes it, once rather than at each call of an accessor.
   * The opacity goes in the colors, not in the layer's own `opacity`, to which deck.gl applies a
   * gamma.
   * @param {string[]} colors @param {number} alpha
   */
  function fillsOf(colors, alpha) {
    return colors.map(function (color) {
      return [parseInt(color.slice(1, 3), 16), parseInt(color.slice(3, 5), 16),
        parseInt(color.slice(5, 7), 16), alpha];
    });
  }
  /**
   * The outline of a cell of a grid of hexagons, as `MapHexagon.pieces` in Python.
   * @param {number} columns how many hexagons go round the world
   * @param {number} cell @returns {[number, number][][]}
   */
  function hexagonOf(columns, cell) {
    var row = Math.floor(cell / columns);
    var middle = cell % columns + row % 2 / 2;
    var radius = 1 / Math.sqrt(3);
    var corners = [[0, -radius], [0.5, -radius / 2], [0.5, radius / 2], [0, radius],
      [-0.5, radius / 2], [-0.5, -radius / 2]];
    return [corners.map(function (corner) {
      var x = (middle + /** @type {number} */ (corner[0])) / columns;
      var y = (row * Math.sqrt(3) / 2 + /** @type {number} */ (corner[1])) / columns;
      var latitude = Math.atan(Math.sinh(Math.PI * (1 - 2 * y)));
      return [x * 360 - 180, latitude * 180 / Math.PI];
    })];
  }
  /* how long a map waits before it asks again for the tiles that failed, twice as long each time */
  var FIRST_RETRY_MS = 30000;
  var LAST_RETRY_MS = 300000;
  /** @type {Promise<MapCountries> | null} the countries, loaded once for all the maps */
  var countriesLoad = null;
  /* the waits before each new try of their file */
  var COUNTRIES_RETRIES_MS = [500, 1000, 2000];
  /** @param {number} failures @returns {Promise<any>} */
  function fetchCountries(failures) {
    var script = /** @type {HTMLElement} */ (document.querySelector("script[data-countries]"));
    return window.ComposeUI.fetch(/** @type {string} */ (script.dataset.countries))
      .then(function (response) {
        if (!response.ok) throw new Error("Countries unavailable");
        return response.json();
      }).catch(function (error) {
        if (failures === COUNTRIES_RETRIES_MS.length) throw error;
        return new Promise(function (resolve) {
          setTimeout(resolve, COUNTRIES_RETRIES_MS[failures]);
        }).then(function () { return fetchCountries(failures + 1); });
      });
  }
  function loadCountries() {
    if (countriesLoad === null) {
      countriesLoad = fetchCountries(0)
        .then(function (land) {
          return {polygons: land.coordinates, borders: bordersOf(land.coordinates)};
        });
      /* the next map asks again */
      countriesLoad.catch(function () { countriesLoad = null; });
    }
    return countriesLoad;
  }
  /**
   * The coasts and borders, but not where the file cuts a country at the date line, or at the
   * southern end of the map.
   * @param {[number, number][][][]} polygons
   */
  function bordersOf(polygons) {
    /** @type {[number, number][][]} */
    var lines = [];
    polygons.forEach(function (polygon) {
      polygon.forEach(function (ring) {
        /** @type {[number, number][]} */
        var line = [];
        ring.forEach(function (point, index) {
          var last = ring[index - 1];
          if (last !== undefined && ((Math.abs(last[0]) === 180 && Math.abs(point[0]) === 180) ||
              (last[1] < -85 && point[1] < -85))) {
            lines.push(line);
            line = [];
          }
          line.push(point);
        });
        lines.push(line);
      });
    });
    return lines.filter(function (line) { return line.length > 1; });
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
    /* a tile of the map's server failed: the countries show where the tiles are missing */
    var hasFailed = false;
    var retryTimer = 0;
    var retryWait = FIRST_RETRY_MS;
    /** @type {Set<string>} the tiles to ask for again, by deck.gl's id */
    var toRetry = new Set();
    /** @type {Set<string>} the tiles missing, also those not to ask for again */
    var missing = new Set();
    /** @param {string} address @param {string} id @param {boolean} isPassing */
    function tileFailed(address, id, isPassing) {
      if (address !== spec.tiles) return;  /* the map has another server since */
      hasFailed = true;
      missing.add(id);
      showCountries();
      if (!isPassing) return;
      toRetry.add(id);
      if (retryTimer !== 0) return;
      retryTimer = window.setTimeout(retryTiles, retryWait);
      retryWait = Math.min(2 * retryWait, LAST_RETRY_MS);
    }
    /* the browser has the network again, or the wait is over */
    function retryTiles() {
      if (retryTimer === 0 || spec.tiles === null) return;
      clearTimeout(retryTimer);
      retryTimer = 0;
      var failed = toRetry;
      toRetry = new Set();
      /* a layer not drawn yet has no tile: it asks for them all */
      if (!tiles.state) return;
      /* the failed ones alone: deck.gl's own way loads again all those shown, and drops the rest */
      tiles.state.tileset.tiles.forEach(function (/** @type {any} */ tile) {
        if (failed.has(tile.id)) tile.setNeedsReload();
      });
      tiles.setNeedsUpdate();
    }
    function forgetFailures() {
      hasFailed = false;
      toRetry.clear();
      missing.clear();
      clearTimeout(retryTimer);
      retryTimer = 0;
      retryWait = FIRST_RETRY_MS;
    }
    /** @param {string} address */
    function tilesLayer(address) {
      return new deck.TileLayer({
        /* the address: deck.gl keeps the tiles that a layer of the same id holds */
        id: "streets-" + address, data: address,
        tileSize: 256, minZoom: 0, maxZoom: 19,
        maxCacheSize: 128,
        onViewportLoad: function () {
          element.setAttribute("aria-busy", "false");
          if (retryTimer === 0) retryWait = FIRST_RETRY_MS;
          if (hasFailed && missing.size === 0) {
            /* all are back: the countries would show through transparent ones */
            hasFailed = false;
            showCountries();
          }
        },
        /** @param {{id: string, url: string, signal: AbortSignal}} tile */
        getTileData: function (tile) {
          var isPassing = true;
          return fetch(tile.url, {
            signal: tile.signal, credentials: "omit", referrerPolicy: "origin"
          })
            .then(function (response) {
              if (response.ok) return response.blob();
              /* a server that has no such tile, or refuses it, says the same later */
              isPassing = response.status >= 500 || response.status === 429;
              throw new Error("Map tiles unavailable");
            }).then(function (blob) { return createImageBitmap(blob); })
            .then(function (image) {
              missing.delete(tile.id);
              return image;
            })
            .catch(function (error) {
              if (!tile.signal.aborted) tileFailed(address, tile.id, isPassing);
              throw error;
            });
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
      var alpha = Math.round(255 * spec.opacity);
      fills = marks.colors && fillsOf(marks.colors, alpha);
      return new deck.ScatterplotLayer({
        id: "pickups", data: places,
        getPosition: function (/** @type {[number, number]} */ point) { return point; },
        getRadius: marks.radii ? function (/** @type {[number, number]} */ _point,
          /** @type {{index: number}} */ info) {
          return /** @type {number[]} */ (marks.radii)[info.index];
        } : 3,
        radiusUnits: "pixels", pickable: marks.texts !== null,
        getFillColor: fills ? function (/** @type {[number, number]} */ _point,
          /** @type {{index: number}} */ info) {
          return /** @type {number[][]} */ (fills)[info.index];
        } : [37, 99, 235, alpha],
        /* deck.gl calls the accessors again for new data, or at a new trigger */
        updateTriggers: {getFillColor: [alpha, partElements.marks], getRadius: [partElements.marks]}
      });
    }
    /** @type {MapPiece[]} */
    var pieces = [];
    /** @type {[number, number][]} */
    var places = [];
    var marks = NO_MARKS;
    /** @type {Record<MapPart, HTMLElement | null>} the elements that these three come from */
    var partElements = {outlines: null, places: null, marks: null};
    var askTimer = 0;
    /* the same `pieces` and `places` for the same elements: deck.gl then cuts the outlines into
       triangles and places the points once */
    function readParts() {
      var last = partElements;
      var next = partElements = {
        outlines: partOf(element, spec, "outlines"),
        places: partOf(element, spec, "places"),
        marks: partOf(element, spec, "marks")
      };
      if (next.outlines !== null && next.places !== null && next.marks !== null) {
        clearTimeout(askTimer);
        askTimer = 0;
      } else if (askTimer === 0) {  /* not again at each swap: they can come faster */
        askTimer = window.setTimeout(function () {
          askTimer = 0;
          if (element.isConnected) mapPost(element, "parts", state);
        }, PARTS_WAIT_MS);
      }
      /* the marks go with the places by their index: without one of them, no point shows */
      if (next.places === null || next.marks === null) next.places = next.marks = null;
      if (next.places !== last.places) places = next.places === null ? [] : contentOf(next.places);
      if (next.marks !== last.marks) marks = next.marks === null ? NO_MARKS : contentOf(next.marks);
      if (next.outlines === last.outlines) return;
      pieces = [];
      if (next.outlines === null) return;
      var outlines = /** @type {MapOutlines} */ (contentOf(next.outlines));
      outlines.areas.forEach(function (area, index) {
        var polygons = typeof area === "number" ? [hexagonOf(outlines.columns, area)] : area;
        polygons.forEach(function (polygon) { pieces.push({index: index, polygon: polygon}); });
      });
    }
    /* the layer of the areas, or none without areas */
    function areasLayers() {
      if (pieces.length === 0) return [];
      var alpha = Math.round(255 * spec.area_opacity);
      var areaFills = spec.area_colors && fillsOf(spec.area_colors, alpha);
      return [new deck.PolygonLayer({
        id: "areas", data: pieces,
        getPolygon: function (/** @type {MapPiece} */ piece) { return piece.polygon; },
        getFillColor: areaFills ? function (/** @type {MapPiece} */ piece) {
          return /** @type {number[][]} */ (areaFills)[piece.index];
        } : [37, 99, 235, alpha],
        getLineColor: [55, 65, 81, alpha], getLineWidth: 1, lineWidthUnits: "pixels",
        lineJointRounded: true, pickable: spec.area_texts !== null,
        updateTriggers: {
          getFillColor: [alpha, String(spec.area_colors)], getLineColor: alpha
        }
      })];
    }
    /* the outlines of the selected areas, dark with white edges, over the other areas */
    function selectedAreas() {
      var chosen = new Set(selected.areas);
      var data = pieces.filter(function (piece) { return chosen.has(piece.index); });
      return [[7, [255, 255, 255, 255]], [3, [17, 24, 39, 255]]].map(function (line) {
        return new deck.PolygonLayer({
          id: "selected-areas-" + line[0], data: data,
          getPolygon: function (/** @type {MapPiece} */ piece) { return piece.polygon; },
          filled: false, getLineColor: line[1], getLineWidth: line[0],
          lineWidthUnits: "pixels", lineJointRounded: true
        });
      });
    }
    /** @type {MapSelected} the indexes of the points and the areas selected */
    var selected = {points: [], areas: []};
    var shownText = NONE_SELECTED;
    /* the selected points, opaque, in a dark ring and a white one, over the others */
    function selectedLayers() {
      /* none while the map waits for its points */
      var data = selected.points.filter(function (index) { return index < places.length; });
      return [[4, [17, 24, 39, 255]], [2, [255, 255, 255, 255]], [0, null]].map(function (ring) {
        return new deck.ScatterplotLayer({
          id: "selected-" + ring[0], data: data,
          getPosition: function (/** @type {number} */ index) { return places[index]; },
          getRadius: function (/** @type {number} */ index) {
            return (marks.radii ? /** @type {number} */ (marks.radii[index]) : 3) +
              /** @type {number} */ (ring[0]);
          },
          radiusUnits: "pixels", pickable: marks.texts !== null,
          getFillColor: function (/** @type {number} */ index) {
            return ring[1] ||
              (fills ? /** @type {number[]} */ (fills[index]).slice(0, 3) : [37, 99, 235]);
          }
        });
      });
    }
    /* the same layers as long as they show the same: the first holds the tiles loaded */
    var tiles = spec.tiles === null ? null : tilesLayer(spec.tiles);
    /** @type {any[]} */
    var countries = [];
    readParts();
    var points = pointsLayer();
    var areas = areasLayers();
    /* deck.gl listens to the pointer on its parent: a box of its own, which moves with it */
    var box = document.createElement("div");
    box.style.cssText = "position:absolute;inset:0";
    element.appendChild(box);
    function layers() {
      return countries.concat(
        tiles === null ? [] : [tiles],
        areas, selected.areas.length === 0 ? [] : selectedAreas(),
        points, selected.points.length === 0 ? [] : selectedLayers()
      );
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
      /* deck.gl drops a click held for more than 250 ms: it looks for what is under the pointer
         as the press starts, and prepares the graphics card the first time, which can take longer */
      eventRecognizerOptions: {click: {time: 2000}},
      views: view(),
      initialViewState: shownState(state),
      layers: layers(),
      /* the text of the point or the area under the pointer, which deck.gl writes as text, never
         as HTML */
      /** @param {{index: number, layer: any}} info */
      getTooltip: function (info) {
        if (!info.layer) return null;
        var texts = marks.texts;
        /** @type {number | undefined} */
        var index = info.index;
        if (info.layer.id === "areas") {
          var piece = pieces[index];
          texts = spec.area_texts;
          index = piece && piece.index;
        } else if (info.layer.id !== "pickups") {
          index = selected.points[index];
        }
        var text = texts && index !== undefined ? texts[index] : "";
        return text ? {text: text} : null;
      },
      /* deck.gl makes its parent a stop of Tab: the region around it is one, which takes the keys */
      onLoad: function () { box.removeAttribute("tabindex"); },
      onAfterRender: function () {
        if (spec.tiles === null && !spec.countries) element.setAttribute("aria-busy", "false");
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
        var index = pointAt(
          places, marks.radii, selected.points, info.coordinate, info.viewport.zoom);
        var point = places[index];
        /* with its place: the server may have other points by now. It finds the area itself */
        mapPost(element, "click", point === undefined ? click : Object.assign(click, {
          point: index, point_longitude: point[0], point_latitude: point[1]
        }));
      }
    });
    /* the countries, once their file came: the app's choice, or under tiles that failed */
    function showCountries() {
      var isShown = spec.countries || hasFailed;
      element.style.backgroundColor = isShown ? "#eef2f6" : "#e5e7eb";
      if (!isShown) {
        countries = [];
        return;
      }
      if (countries.length !== 0) {
        if (spec.tiles === null) element.setAttribute("aria-busy", "false");
        return;
      }
      loadCountries().then(function (land) {
        if (!element.isConnected || !(spec.countries || hasFailed) || countries.length !== 0) return;
        countries = [
          new deck.SolidPolygonLayer({
            id: "countries", data: land.polygons, getFillColor: [211, 217, 224],
            getPolygon: function (/** @type {[number, number][][]} */ polygon) { return polygon; }
          }),
          new deck.PathLayer({
            id: "borders", data: land.borders, getColor: [255, 255, 255],
            getPath: function (/** @type {[number, number][]} */ line) { return line; },
            getWidth: 1, widthUnits: "pixels"
          })
        ];
        map.setProps({layers: layers()});
      }).catch(function () {}).then(function () {
        if (spec.tiles === null) element.setAttribute("aria-busy", "false");
      });
    }
    showCountries();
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
    window.addEventListener("online", retryTiles);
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
        forgetFailures();
        tiles = spec.tiles === null ? null : tilesLayer(spec.tiles);
        element.setAttribute("aria-busy", "true");
      }
      /* the text of a point or an area that may be gone: the pointer's next move shows the one
         under it */
      box.querySelectorAll(".deck-tooltip").forEach(function (tooltip) {
        /** @type {HTMLElement} */ (tooltip).style.display = "none";
      });
      showCountries();
      readParts();
      points = pointsLayer();
      areas = areasLayers();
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
        clearTimeout(askTimer);
        forgetFailures();
        window.removeEventListener("online", retryTiles);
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
