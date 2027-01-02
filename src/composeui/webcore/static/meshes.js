/* mesh views (see `WebMeshRenderer`): `scenes.js` draws each `[data-mesh]` element from its JSON
   and from the surfaces that the session's route gives at the JSON's version. A field's
   positions on its color scale come from a route of their own, at a version of their own, and
   so does how far a deformation moves each point: the script moves the points by it times the
   JSON's scale, so that a change of the scale fetches nothing. The page loads
   this script, `scenes.js` and three.js only once it shows its first mesh, from a swap too (see
   `page.js`), which then calls `sync` at each change of the page.

   The view goes from one whole image to the next: the surfaces, the field, the deformation,
   the title and the legend of the last one stay (`drawn`) until those of the new JSON are all
   here, or can't be fetched, then the script draws once (`show`).

   A scene lives as long as its widget is on the page, whatever swaps its element: a new element
   of the same widget gets the old one's canvas, and the surfaces are fetched again only when
   their version changes. */
(function () {
  /* a failed fetch of a version is asked again at later changes of the page, a few times */
  var MAX_FAILURES = 5;
  /* the server shows another version than the page by the time it is asked for one: the answer
     that brings it is most often on its way. The page asks for the view after this long, in
     milliseconds, such as when another tab of the session changed it */
  var ASK_DELAY = 1000;
  /* the user's moves post the camera once they stop for this long, in milliseconds */
  var POST_DELAY = 150;
  /* the lightness of a background past which it is light, as on Qt */
  var LIGHT = 128;
  /* how many pixels of a saved image a pixel of the page gives, as on Qt: sharp in a document */
  var IMAGE_SCALE = 2;
  /* the heights of the image's title and legend, in the page's pixels */
  var IMAGE_TITLE_HEIGHT = 28;
  var IMAGE_LEGEND_HEIGHT = 72;
  /* the legend's width at most, as on the page (`WebMeshRenderer`) */
  var IMAGE_LEGEND_WIDTH = 512;
  /* how far from a line cell the pointer still picks it, in pixels, and how near two depths are
     at the same place, as a share of the depth: `MESH_LINE_REACH` and `MESH_SAME_DEPTH` on Qt */
  var LINE_REACH = 4;
  var SAME_DEPTH = 1e-5;
  /* how much a face slants at most where a line on it is picked beside the line itself, as the
     depth that it goes for a pixel's size on the screen: `MESH_LINE_SLANT` on Qt */
  var LINE_SLANT = 10;
  /** @type {Map<string, MeshEntry>} each widget's scene, by widget id */
  var meshes = new Map();
  var scenes = /** @type {NonNullable<ComposeUI["scenes"]>} */ (window.ComposeUI.scenes);
  var along = scenes.along;
  var pointAt = scenes.pointAt;

  /** @param {string} color @returns {number[]} red, green, blue from 0 to 1 */
  function rgb(color) {
    return [1, 3, 5].map(function (start) {
      return parseInt(color.slice(start, start + 2), 16) / 255;
    });
  }
  /** a CSS color as red, green, blue from 0 to 255
   * @param {string} color @returns {number[]} */
  function rgbOf(color) {
    var canvas = document.createElement("canvas");
    canvas.width = 1;
    canvas.height = 1;
    var context = /** @type {CanvasRenderingContext2D} */ (canvas.getContext("2d"));
    // the browser resolves any color syntax, oklch included
    context.fillStyle = color;
    context.fillRect(0, 0, 1, 1);
    return Array.from(context.getImageData(0, 0, 1, 1).data.slice(0, 3));
  }
  /** the element's background, which the theme sets
   * @param {HTMLElement} element @returns {number[]} */
  function backgroundOf(element) {
    return rgbOf(getComputedStyle(element).backgroundColor);
  }
  /** @param {HTMLElement} element */
  function showDescription(element) {
    element.hidden = true;
    // nothing drawn: no image to save
    var figure = element.closest("figure");
    var button = figure === null ? null : figure.querySelector("[data-mesh-png]");
    if (button instanceof HTMLElement) button.hidden = true;
    var description = document.getElementById(
      /** @type {string} */ (element.getAttribute("aria-describedby"))
    );
    if (description !== null) description.classList.remove("sr-only");
  }
  /** @param {MeshEntry} entry */
  function removeParts(entry) {
    entry.colored = null; // new shapes: without the field's values
    removeUndeformed(entry); // of these parts
    entry.parts.forEach(function (part) {
      [part.faces, part.edges, part.lines].forEach(function (shape) {
        if (shape !== null) shape.remove();
      });
    });
    entry.parts = [];
  }
  /** @param {MeshEntry} entry */
  function removeUndeformed(entry) {
    if (entry.undeformed === null) return;
    entry.undeformed.shapes.forEach(function (shape) { shape.remove(); });
    entry.undeformed = null;
  }
  /* the mesh before its deformation, of the groups shown only if any, as the JSON drawn has it:
     nothing without a deformation. It is made of what the page has: the
     geometry's points, and each part's own triangles, edges and segments */
  /** @param {MeshEntry} entry @param {boolean} isDark */
  function showUndeformed(entry, isDark) {
    var spec = entry.drawn;
    var look = spec.undeformed;
    // `movePoints` moved them, unless what moves them could not be fetched
    if (look === null || entry.moved === null || spec.deformation === null ||
        entry.deformation === null) {
      removeUndeformed(entry);
      return;
    }
    // the same shapes for another deformation or opacity: the graphics card has theirs
    var kind = look.shape;
    var displacement = entry.deformation.displacement;
    if (entry.undeformed === null || entry.undeformed.kind !== kind) {
      removeUndeformed(entry);
      var points = scenes.newPoints(/** @type {Float32Array} */ (entry.base));
      /** @type {SceneShape[]} */
      var shapes = [];
      /** @type {SceneShape[]} */
      var movedOnly = [];
      entry.parts.forEach(function (part, index) {
        var own = spec.parts[index];
        if (own === undefined || !own.group) return; // the other cells
        if (kind === "surface") {
          var faces = entry.scene.addFaces(points, part.triangles);
          faces.isUnder = true; // the deformed mesh hides it where it didn't move
          shapes.push(faces);
        }
        [kind === "surface" ? null : part.outline, part.segments].forEach(function (segments) {
          if (segments === null || segments.length === 0) return;
          var lines = entry.scene.addLines(points, segments);
          movedOnly.push(lines);
          shapes.push(lines);
        });
      });
      entry.undeformed = {kind: kind, displacement: null, shapes: shapes, movedOnly: movedOnly};
    }
    if (entry.undeformed.displacement !== displacement) {
      entry.undeformed.displacement = displacement;
      entry.undeformed.movedOnly.forEach(function (lines) { lines.setMovedOnly(displacement); });
    }
    // hidden at a scale of 0, not removed: an animation goes through it
    var isMoved = spec.deformation.scale !== 0;
    var color = rgb(look.colors[isDark ? 1 : 0]);
    var opacity = look.opacity;
    entry.undeformed.shapes.forEach(function (shape) {
      shape.setVisible(isMoved);
      shape.setColor(color, opacity);
      shape.setLit(kind === "surface"); // an edge has no side for the lamp
      shape.width = kind === "edges" ? spec.edge_width : spec.line_width;
    });
  }
  /* `count` rows of `width` numbers, as `_packed` in `graphics.py` writes them: each row's
     difference with the one before, column after column, the first byte of all, then the second,
     up to the fourth. The sums wrap at 32 bits, as the differences did: the server's numbers,
     bit for bit */
  /** @param {ArrayBuffer} buffer @param {number} offset @param {number} count @param {number} width */
  function unpack(buffer, offset, count, width) {
    var length = count * width;
    var bytes = new Uint8Array(buffer, offset, length * 4);
    var numbers = new Uint32Array(length);
    for (var column = 0, at = 0; column < width; column++) {
      for (var row = 0, value = 0, place = column; row < count; row++, at++, place += width) {
        value = (value + (/** @type {number} */ (bytes[at]) |
          /** @type {number} */ (bytes[length + at]) << 8 |
          /** @type {number} */ (bytes[2 * length + at]) << 16 |
          /** @type {number} */ (bytes[3 * length + at]) << 24)) | 0;
        numbers[place] = value;
      }
    }
    return numbers;
  }
  /* the surfaces: a header's length, the header, the points, then each part's arrays (see
     `_geometry` in `graphics.py`). It throws on a body that is not one, before anything of
     the image changes */
  /** @param {ArrayBuffer} buffer @returns {MeshGeometry} */
  function readGeometry(buffer) {
    var headerLength = new DataView(buffer).getUint32(0, true);
    /** @type {MeshGeometryHeader} */
    var header = JSON.parse(new TextDecoder().decode(new Uint8Array(buffer, 4, headerLength)));
    var offset = 4 + headerLength;
    /** @param {number} count @param {number} width */
    function take(count, width) {
      var numbers = unpack(buffer, offset, count, width);
      offset += count * width * 4;
      return numbers;
    }
    var base = new Float32Array(take(header.points, 3).buffer); // the floats of these bits
    var parts = header.parts.map(function (counts) {
      var triangles = take(counts[0], 3);
      return {triangles: triangles, edges: take(counts[1], 2), segments: take(counts[2], 2)};
    });
    if (offset !== buffer.byteLength) throw new Error("Mesh geometry of another length");
    return {counts: header.parts, middle: header.middle, base: base, parts: parts};
  }
  /** @param {MeshEntry} entry @param {MeshGeometry} geometry */
  function showGeometry(entry, geometry) {
    removeParts(entry);
    var camera = cameraShown(entry);
    entry.middle = geometry.middle;
    placeCamera(entry, camera); // where it was in the mesh's coordinates
    entry.counts = geometry.counts;
    entry.base = geometry.base;
    var points = entry.points = scenes.newPoints(geometry.base);
    entry.moved = null; // the points where the geometry has them
    entry.parts = geometry.parts.map(function (arrays, index) {
      var look = entry.spec.parts[index];
      var faces = entry.scene.addFaces(points, arrays.triangles);
      // a group's faces lie on those of the other cells, and would flicker through them
      faces.isUnder = look !== undefined && !look.group;
      return {
        faces: faces,
        edges: arrays.edges.length > 0 ? entry.scene.addLines(points, arrays.edges) : null,
        lines: arrays.segments.length > 0 ? entry.scene.addLines(points, arrays.segments) : null,
        triangles: arrays.triangles, outline: arrays.edges, segments: arrays.segments
      };
    });
  }
  /** @param {ArrayBuffer} buffer */
  function readFloats(buffer) { return new Float32Array(buffer); }
  /* the load of what is fetched from `route` and read with `read`, of nothing yet */
  /**
   * @template T
   * @param {string} route @param {(buffer: ArrayBuffer) => T} read
   * @returns {MeshLoad<T>}
   */
  function newLoad(route, read) {
    return {
      route: route, read: read, version: null, values: null, request: null, failures: 0,
      isOutdated: false
    };
  }
  /** @param {MeshEntry} entry @returns {MeshLoad<any>[]} */
  function loadsOf(entry) {
    return [entry.loads.geometry, entry.loads.field, entry.loads.deformation];
  }
  /* a new JSON's version of what `load` fetches: nothing of another version stays, neither
     what came nor what is on its way */
  /** @param {MeshLoad<any>} load @param {{version: string | null} | null} named */
  function want(load, named) {
    var version = named === null ? null : named.version;
    load.isOutdated = false; // the server showed it when it made the JSON
    if (version === load.version) return;
    load.version = version;
    load.values = load.request = null;
    load.failures = 0;
  }
  /* whether the image drawn is made of what `load` fetches, at its version */
  /** @param {MeshEntry} entry @param {MeshLoad<any>} load */
  function isLoadDrawn(entry, load) {
    if (load === entry.loads.geometry) return load.version === entry.version;
    var drawn = load === entry.loads.field ? entry.field : entry.deformation;
    return load.version === (drawn === null ? null : drawn.version);
  }
  /* whether something that the JSON names is still on its way: neither drawn, nor here, nor
     refused by a failed fetch, which draws the view without it */
  /** @param {MeshEntry} entry */
  function isIncomplete(entry) {
    return loadsOf(entry).some(function (load) {
      return load.version !== null && load.values === null && load.failures === 0 &&
        !isLoadDrawn(entry, load);
    });
  }
  /* busy while the image is not the JSON's, or asked again after a failure */
  /** @param {MeshEntry} entry */
  function showBusy(entry) {
    entry.element.setAttribute("aria-busy", String(isIncomplete(entry) ||
      loadsOf(entry).some(function (load) { return load.request !== null; })));
  }
  /* the title of the image drawn, over it, and the name that assistive technology reads */
  /** @param {MeshEntry} entry */
  function showTitle(entry) {
    var title = entry.drawn.image.title;
    var caption = /** @type {HTMLElement} */ (
      /** @type {HTMLElement} */ (entry.element.closest("figure"))
        .querySelector("[data-mesh-title]"));
    // set once: each change of the page's elements asks again for what failed
    if (caption.textContent !== title) caption.textContent = title;
    if (title === "") entry.element.removeAttribute("aria-label");
    else entry.element.setAttribute("aria-label", title);
  }
  /* the legend of the image drawn, under it: the JSON's own once the image is, and hidden
     until then */
  /** @param {MeshEntry} entry @param {boolean} isDrawn whether the image is the JSON's */
  function showLegend(entry, isDrawn) {
    var kept = entry.legend;
    var own = entry.ownLegend;
    if (kept === own) return;
    if (own !== null) own.hidden = !isDrawn;
    if (!isDrawn) {
      // moved once: each change of the page's elements asks again for what failed
      if (kept !== null && kept.previousElementSibling !== entry.element) {
        entry.element.after(kept);
      }
      return;
    }
    if (kept !== null) kept.remove();
    entry.legend = own;
  }
  /* the JSON's image, once all that it is made of is here: until then, the last one stays */
  /** @param {MeshEntry} entry */
  function show(entry) {
    var isDrawn = !isIncomplete(entry);
    if (isDrawn) entry.drawn = entry.spec;
    showTitle(entry);
    showLegend(entry, isDrawn);
    showBusy(entry);
    if (!isDrawn) return;
    var spec = entry.drawn;
    var geometry = entry.loads.geometry;
    var field = entry.loads.field;
    var deformation = entry.loads.deformation;
    if (spec.version === null) {
      removeParts(entry);
      entry.version = null;
      entry.base = entry.points = entry.moved = null; // not kept without their mesh
    } else if (geometry.values !== null) {
      showGeometry(entry, geometry.values);
      entry.version = spec.version;
    }
    if (spec.field === null) entry.field = null;
    else if (field.values !== null) {
      entry.field = {version: spec.field.version, positions: field.values};
    }
    if (spec.deformation === null) entry.deformation = null;
    else if (deformation.values !== null) {
      entry.deformation = {version: spec.deformation.version, displacement: deformation.values};
    }
    geometry.values = field.values = deformation.values = null;
    if (entry.isCameraDue) showCamera(entry);
    paint(entry);
    entry.scene.restAgain();
  }
  /* the parts' colors, opacity and edges, and the background, from the spec and the theme,
     or from another background, an image's */
  /** @param {MeshEntry} entry @param {number[]} [background] */
  function paint(entry, background) {
    dress(entry, background === undefined ? backgroundOf(entry.element) : background);
    entry.scene.draw();
  }
  /** @param {MeshEntry} entry @param {number[]} background */
  function dress(entry, background) {
    var spec = entry.drawn;
    var isDark = (Math.max.apply(null, background) + Math.min.apply(null, background)) / 2 <
      LIGHT;
    entry.scene.setBackground(background.map(function (value) { return value / 255; }));
    movePoints(entry);
    // the field's values and table set again only when what they are made of changes: a swap
    // of the fragment, such as a camera's post answered, would send them to the GPU again
    var colored = JSON.stringify([
      entry.version, spec.version, spec.field, entry.field === null ? null : entry.field.version,
      spec.parts.map(function (look) { return look.group; })
    ]);
    if (colored !== entry.colored) colorByField(entry);
    entry.colored = colored;
    var noValue = spec.field === null ? null : rgb(spec.field.nan_colors[isDark ? 1 : 0]);
    entry.parts.forEach(function (part, index) {
      if (noValue !== null) {
        part.faces.setNoValue(noValue);
        if (part.lines !== null) part.lines.setNoValue(noValue);
      }
      var look = spec.parts[index];
      if (look === undefined) return; // the last surfaces, after a failed fetch of the JSON's
      var color = rgb(look.colors[isDark ? 1 : 0]);
      part.faces.setColor(color, look.opacity);
      if (part.lines !== null) {
        part.lines.setColor(color, look.opacity);
        part.lines.width = spec.line_width;
      }
      if (part.edges !== null) {
        part.edges.setColor(rgb(spec.edge_color), 1);
        part.edges.width = spec.edge_width;
        part.edges.setVisible(look.edges);
      }
    });
    showUndeformed(entry, isDark);
  }
  /* the points moved by the deformation times its scale, or where the geometry has them while
     no deformation shows, or its values or the surfaces could not be fetched */
  /** @param {MeshEntry} entry */
  function movePoints(entry) {
    var spec = entry.drawn.deformation;
    var base = entry.base;
    if (base === null || entry.points === null) return;
    var deformation = entry.deformation;
    /** @type {Float32Array | null} */
    var displacement = null;
    var scale = 0;
    var moved = null;
    if (spec !== null && deformation !== null && deformation.version === spec.version &&
        entry.version === entry.drawn.version) {
      displacement = deformation.displacement;
      scale = spec.scale;
      moved = JSON.stringify([entry.version, spec.version, scale]);
    }
    if (moved === entry.moved) return; // the same points: not sent to the GPU again
    entry.moved = moved;
    var data = base;
    if (displacement !== null) {
      data = new Float32Array(base.length);
      for (var index = 0; index < base.length; index++) {
        data[index] = /** @type {number} */ (base[index]) +
          scale * /** @type {number} */ (displacement[index]);
      }
    }
    entry.points.set(data);
  }
  /* the values of a route of the widget at a version; null once the view shows another one: the
     page then asks for the view, unless a newer one came meanwhile */
  /** @param {MeshEntry} entry @param {string} route @param {string} version
      @returns {Promise<ArrayBuffer | null>} */
  function fetchValues(entry, route, version) {
    return window.ComposeUI.fetch("/_composeui/widget/" + entry.id + "/" + route + "?version=" +
      encodeURIComponent(version)).then(function (response) {
      if (!response.ok) throw new Error("Mesh values unavailable");
      return response.status === 204 ? null : response.arrayBuffer();
    });
  }
  /* the view asked for after `ASK_DELAY`, unless its new JSON comes meanwhile, and again while
     the request fails. After `MAX_FAILURES`, the view is drawn without the values, as after a
     failed fetch of them */
  /** @param {MeshEntry} entry */
  function askForView(entry) {
    if (entry.askTimer !== undefined) return;
    var timer = entry.askTimer = setTimeout(function () {
      if (entry.asks === MAX_FAILURES) {
        entry.askTimer = undefined;
        loadsOf(entry).forEach(function (load) {
          if (load.isOutdated) load.failures = MAX_FAILURES;
        });
        show(entry);
        return;
      }
      entry.asks += 1;
      // from the figure: htmx keeps one waiting request per element, the camera's post for
      // the mesh's own, which the other would replace
      var figure = /** @type {HTMLElement} */ (entry.element.closest("figure"));
      htmx.ajax("get", "/_composeui/widget/" + entry.id,
        {source: figure, target: figure, swap: "outerHTML"}).then(askAgain, askAgain);
    }, ASK_DELAY);
    /* the request failed, or its answer is not shown yet: the new JSON ends the wait */
    function askAgain() {
      if (entry.askTimer !== timer) return; // a new JSON came, or the widget left the page
      entry.askTimer = undefined;
      if (loadsOf(entry).some(function (load) { return load.isOutdated; })) askForView(entry);
    }
  }
  /* what the JSON names and the page doesn't have, fetched, or fetched again after a failure */
  /** @param {MeshEntry} entry */
  function loadValues(entry) {
    loadsOf(entry).forEach(function (load) {
      if (load.version === null || load.values !== null || load.request !== null ||
          load.isOutdated || load.failures >= MAX_FAILURES || isLoadDrawn(entry, load)) return;
      // this request, not its version: the view can leave a version and come back to it
      var request = load.request = {};
      fetchValues(entry, load.route, load.version).then(function (buffer) {
        // another version wanted since, or the widget left the page: dropped
        if (load.request !== request) return;
        if (buffer === null) {
          load.request = null;
          load.isOutdated = true;
          askForView(entry);
          return;
        }
        // while the request stands: a body that can't be read is a failed fetch
        load.values = load.read(buffer);
        load.request = null;
        load.failures = 0;
        show(entry);
      }).catch(function () {
        if (load.request !== request) return;
        load.request = null;
        load.failures += 1;
        show(entry);
      });
    });
  }
  /* the parts' faces and lines in the field's colors, or in their own while the field shown is
     not drawn: none, or its positions or the surfaces could not be fetched. The other cells keep
     their own */
  /** @param {MeshEntry} entry */
  function colorByField(entry) {
    var field = entry.drawn.field;
    var last = entry.table;
    entry.table = null;
    /** @type {SceneTable | null} */
    var table = null;
    /** @type {SceneValues | null} */
    var ofPoints = null; // the same for all the parts, as their points
    if (field !== null && entry.field !== null && entry.field.version === field.version &&
        entry.version === entry.drawn.version) {
      table = entry.table = scenes.newTable(field.table.map(rgb));
      if (field.on === "points") ofPoints = scenes.newValues(entry.field.positions.map(placed));
    }
    // per cell, one per triangle and segment; per corner, 3 per triangle and 2 per segment:
    // each part's triangles, then its segments, part after part
    var start = 0;
    entry.parts.forEach(function (part, index) {
      var look = entry.drawn.parts[index];
      [{shape: part.faces, size: 3, count: part.triangles.length / 3},
        {shape: part.lines, size: 2, count: part.segments.length / 2}].forEach(function (item) {
        if (item.shape !== null) {
          item.shape.setValues(look === undefined || !look.group || table === null ? null : {
            values: ofPoints || scenes.newValues(valuesOf(entry, start, item.count, item.size)),
            isPerCorner: ofPoints === null, table: table
          });
        }
        if (field !== null) start += item.count * (field.on === "corners" ? item.size : 1);
      });
    });
    if (last !== null) last.dispose();
  }
  /* the positions of a field on the cells or their corners, of `count` triangles or segments from
     the place `start`, as one per corner: `size` for each, a cell's own at each of its corners. A
     place under any other for no value */
  /** @param {MeshEntry} entry @param {number} start @param {number} count @param {number} size */
  function valuesOf(entry, start, count, size) {
    var positions = /** @type {{positions: Float32Array}} */ (entry.field).positions;
    if (/** @type {MeshFieldSpec} */ (entry.drawn.field).on === "corners") {
      return positions.slice(start, start + count * size).map(placed);
    }
    var values = new Float32Array(count * size);
    for (var cell = 0, at = 0; cell < count; cell++) {
      var value = placed(/** @type {number} */ (positions[start + cell]));
      for (var corner = 0; corner < size; corner++) values[at++] = value;
    }
    return values;
  }
  /** @param {number} position @returns {number} */
  function placed(position) { return Number.isNaN(position) ? scenes.noValue : position; }
  /** @param {MeshCameraSpec} camera @returns {number[]} */
  function cameraValues(camera) {
    return camera.position.concat(camera.focal_point, camera.view_up);
  }
  /* the camera of the JSON drawn, or the nearest that fits the box of its cells in the canvas,
     as `MeshFit.camera` gives it */
  /** @param {MeshEntry} entry @returns {MeshCameraSpec} */
  function specCamera(entry) {
    var spec = entry.drawn;
    if (spec.camera !== null) return spec.camera;
    var fit = /** @type {MeshFitSpec} */ (spec.fit);
    var width = entry.scene.container.clientWidth;
    var height = entry.scene.container.clientHeight;
    var aspect = width > 0 && height > 0 ? width / height : 1;
    var distance = Math.max.apply(null, fit.spans.map(function (span) {
      return span[0] + Math.max(span[1] / aspect, span[2]);
    }));
    return {
      position: fit.focal_point.map(function (value, index) {
        return value + /** @type {number} */ (fit.direction[index]) * distance;
      }),
      focal_point: fit.focal_point,
      view_up: fit.view_up
    };
  }
  /* the scene counts from the geometry's middle, and the JSON and the posts from the mesh's own
     origin: each camera goes from one to the other here */
  /** @param {MeshEntry} entry @param {MeshCameraSpec} camera */
  function placeCamera(entry, camera) {
    entry.scene.setCamera({
      position: along(/** @type {SceneVector} */ (camera.position), -1, entry.middle),
      focalPoint: along(/** @type {SceneVector} */ (camera.focal_point), -1, entry.middle),
      viewUp: /** @type {SceneVector} */ (camera.view_up)
    }, entry.drawn.view_angle);
  }
  /** @param {MeshEntry} entry @returns {MeshCameraSpec} */
  function cameraShown(entry) {
    var shown = entry.scene.camera();
    return {
      position: along(shown.position, 1, entry.middle),
      focal_point: along(shown.focalPoint, 1, entry.middle), view_up: shown.viewUp
    };
  }
  /** @param {MeshEntry} entry @param {MeshCameraSpec} camera */
  function setCamera(entry, camera) {
    placeCamera(entry, camera);
    entry.camera = cameraValues(camera);
  }
  /* the camera of the JSON drawn, shown with its image. A fit equal to the camera shown, such as
     one from the side that the user just looked from, still fits the next width */
  /** @param {MeshEntry} entry */
  function showCamera(entry) {
    entry.isCameraDue = false;
    var camera = specCamera(entry);
    if (entry.camera === null || cameraValues(camera).some(function (value, index) {
      return value !== /** @type {number[]} */ (entry.camera)[index];
    })) setCamera(entry, camera);
    entry.isFitted = entry.drawn.fit !== null;
  }
  /* the user moved the camera: posted once they stop */
  /** @param {MeshEntry} entry */
  function cameraMoved(entry) {
    var camera = cameraShown(entry);
    entry.camera = cameraValues(camera);
    entry.isFitted = entry.isCameraDue = false; // theirs, also over the next image's
    var move = ++entry.moves;
    entry.isMoving = true;
    /* the move dropped, or posted and answered: the server's camera counts again. The
       answer's own swap comes before, and tells its move (`applySpec`) */
    function settled() {
      if (entry.moves === move) entry.isMoving = false;
    }
    clearTimeout(entry.timer);
    entry.timer = setTimeout(function () {
      if (entry.isDeleted || !entry.spec.enabled) {
        settled();
        return;
      }
      htmx.ajax("post", "/_composeui/widget/" + entry.id, {
        source: entry.element,
        values: {
          event: "camera",
          move: move,
          position: camera.position.join(","),
          focal_point: camera.focal_point.join(","),
          view_up: camera.view_up.join(",")
        },
        swap: "none"
      }).then(settled, settled);
    }, POST_DELAY);
  }
  /* the points of a face or of a segment of a part: a quad's 4 for either of its halves */
  /** @param {MeshPart} part @param {MeshCounts} counts @param {number} face
      @returns {number[]} */
  function pointsOf(part, counts, face) {
    var triangles = counts[0], quads = counts[3];
    if (face >= triangles) {
      return Array.from(part.segments.subarray((face - triangles) * 2, (face - triangles) * 2 + 2));
    }
    var found = Array.from(part.triangles.subarray(face * 3, face * 3 + 3));
    if (face < triangles - 2 * quads) return found;
    var other = face < triangles - quads ? face + quads : face - quads;
    return found.concat(Array.from(part.triangles.subarray(other * 3, other * 3 + 3)));
  }
  /* what the image shows at a place of the page: the nearest face, or a line cell in front of
     it or on it. The see-through cells only where nothing opaque stands behind them: the user
     sees through them. Null beside the mesh, or while the image is not what the JSON says */
  /** @param {MeshEntry} entry @param {number} clientX @param {number} clientY
      @returns {MeshHit | null} */
  function hitAt(entry, clientX, clientY) {
    if (entry.version === null || entry.version !== entry.drawn.version || entry.scene.isLost()) {
      return null; // no image, or not the JSON's
    }
    var ray = entry.scene.rayAt(clientX, clientY);
    return nearestHit(entry, ray, true) || nearestHit(entry, ray, false);
  }
  /* the nearest face of `shown`, some parts with their place and look; at the depth Infinity:
     none. The other cells come last: a group's face wins at the same depth, as it is drawn */
  /**
   * @param {any} points a Float32Array
   * @param {{part: MeshPart, index: number, look: MeshPartSpec}[]} shown @param {SceneRay} ray
   */
  function nearestFace(points, shown, ray) {
    var found = {part: -1, face: -1, depth: Infinity, toward: ray.toward};
    shown.forEach(function (item) {
      var face = scenes.nearestTriangle(points, item.part.triangles, ray);
      if (face === null ||
          face.depth > found.depth * (item.look.group ? 1 : 1 - SAME_DEPTH)) return;
      found = {part: item.index, face: face.index, depth: face.depth, toward: ray.toward};
    });
    return found;
  }
  /* the nearest hit among the opaque parts, or among the see-through ones */
  /** @param {MeshEntry} entry @param {SceneRay} ray @param {boolean} isOpaque
      @returns {MeshHit | null} */
  function nearestHit(entry, ray, isOpaque) {
    /** @type {Float32Array} where the deformation moved them */
    var points = /** @type {ScenePoints} */ (entry.points).values;
    var shown = entry.parts.map(function (part, index) {
      return {part: part, index: index, look: /** @type {MeshPartSpec} */ (
        entry.drawn.parts[index])};
    }).filter(function (item) { return (item.look.opacity === 1) === isOpaque; });
    var found = nearestFace(points, shown, ray);
    // on a face that slants, the line's place can be farther than the pointer's
    var farthest = found.depth * (1 + LINE_SLANT * LINE_REACH * ray.pixel);
    var reach = Infinity;
    var line = found;
    shown.forEach(function (item) {
      var near = scenes.nearestSegment(
        points, item.part.segments, ray, LINE_REACH, farthest
      );
      if (near === null || near.distance >= reach) return;
      reach = near.distance;
      line = {
        part: item.index, face: item.part.triangles.length / 3 + near.index, depth: near.depth,
        toward: near.toward
      };
    });
    // a line behind the face drawn at its own place is hidden
    if (line !== found && line.depth <= (1 + SAME_DEPTH) *
        nearestFace(points, shown, Object.assign({}, ray, {toward: line.toward})).depth) {
      found = line;
    }
    if (found.part === -1) return null;
    var place = along(ray.from, found.depth, found.toward);
    /** @param {number} point */
    function away(point) {
      return Math.hypot.apply(null, along(pointAt(points, point), -1, place));
    }
    var corners = pointsOf(
      /** @type {MeshPart} */ (entry.parts[found.part]),
      /** @type {MeshCounts} */ (/** @type {MeshCounts[]} */ (entry.counts)[found.part]),
      found.face
    );
    return {
      part: found.part, face: found.face, depth: found.depth,
      point: corners.reduce(function (a, b) { return away(b) < away(a) ? b : a; })
    };
  }
  /* what names a hit to the server: its place, and the version of the image */
  /** @param {MeshEntry} entry @param {MeshHit} hit */
  function namedHit(entry, hit) {
    return {
      version: /** @type {string} */ (entry.version), part: hit.part, face: hit.face,
      point: hit.point
    };
  }
  /* the text of what is under the pointer, whose values the server has with all their digits; null
     beside the mesh. An empty one (204) is for an image that the view no longer shows */
  /** @param {MeshEntry} entry @param {number} clientX @param {number} clientY
      @param {AbortSignal} signal @returns {Promise<string> | null} */
  function textAt(entry, clientX, clientY, signal) {
    var hit = hitAt(entry, clientX, clientY);
    if (hit === null) return null;
    var query = new URLSearchParams();
    Object.entries(namedHit(entry, hit)).forEach(function (item) {
      query.set(item[0], String(item[1]));
    });
    query.set("field", entry.field === null ? "" : entry.field.version);
    return window.ComposeUI.fetch(
      "/_composeui/widget/" + entry.id + "/mesh-text?" + query, signal
    ).then(function (response) { return response.ok ? response.text() : ""; });
  }
  /* the user clicked the image, or pressed Enter: posted at once, with the version of the image,
     which the server compares with its own */
  /** @param {MeshEntry} entry @param {number} clientX @param {number} clientY */
  function click(entry, clientX, clientY) {
    var hit = hitAt(entry, clientX, clientY);
    if (hit === null) return;
    htmx.ajax("post", "/_composeui/widget/" + entry.id, {
      source: entry.element,
      values: Object.assign({event: "click"}, namedHit(entry, hit)),
      swap: "none"
    });
  }
  /* a new element of the widget, or the first: the canvas goes into it, and it takes keys */
  /** @param {MeshEntry} entry @param {HTMLElement} element */
  function adopt(entry, element) {
    entry.element = element;
    entry.ownLegend = /** @type {HTMLElement} */ (element.closest("figure"))
      .querySelector("[data-mesh-legend]");
  }
  /** @param {MeshEntry} entry @param {string} text the element's JSON */
  function applySpec(entry, text) {
    /** @type {MeshSpec} */
    var spec = JSON.parse(text);
    want(entry.loads.geometry, spec);
    want(entry.loads.field, spec.field);
    want(entry.loads.deformation, spec.deformation);
    clearTimeout(entry.askTimer);
    entry.askTimer = undefined;
    entry.asks = 0;
    entry.text = text;
    entry.spec = spec;
    // while disabled, no move of the user's: one under way ends here, and its camera is not posted,
    // even when the view is enabled again before the post
    entry.scene.setEnabled(spec.enabled);
    if (!spec.enabled) {
      clearTimeout(entry.timer);
      entry.isMoving = false;
      entry.camera = []; // the camera shown is the user's: `showCamera` sets the server's
    }
    // the answer to the last move: its camera is the one that the app made of it
    if (spec.move === entry.moves) entry.isMoving = false;
    // a camera that code set; not the user's own, which comes back in each swap. While the
    // user's move is not posted yet, the server's camera is older: the move wins, and its
    // post sets the server's. A disabled view drops the post: the server's camera wins.
    // A fit is the camera that it gives at the canvas's width; a drag in progress keeps the
    // user's camera too, which its end posts. `show` sets it, with the image that it is for.
    var isMoving = (entry.isMoving || entry.scene.isMoving() && spec.fit !== null) && spec.enabled;
    entry.isCameraDue = entry.camera === null || !isMoving;
    if (entry.camera === null) showCamera(entry); // the first: a move before the image starts there
    entry.scene.showAxes(spec.axes ? spec.axis_colors : null);
    loadValues(entry);
    show(entry);
  }
  /** @param {HTMLElement} element @param {string} id */
  function create(element, id) {
    var text = /** @type {string} */ (element.dataset.mesh);
    /** @type {MeshSpec} */
    var spec = JSON.parse(text);
    var scene = scenes.create(element, {
      ambient: spec.light.ambient, lamp: /** @type {SceneVector} */ (spec.light.position)
    }, {
      // theirs from here on, at any size, also over the next image's
      moveStarted: function () { entry.isFitted = entry.isCameraDue = false; },
      moved: function () {
        if (entry.spec.enabled) cameraMoved(entry); // else the server's camera shows already
      },
      clicked: function (clientX, clientY) { click(entry, clientX, clientY); },
      textAt: function (clientX, clientY, signal) {
        return textAt(entry, clientX, clientY, signal);
      },
      // a fitted camera fits the new width; the user's camera stays, also while it moves
      resized: function () {
        if (entry.isFitted && entry.drawn.fit !== null) setCamera(entry, specCamera(entry));
      }
    });
    /** @type {MeshEntry} */
    var entry = {
      id: id, element: element, scene: scene, spec: spec, drawn: spec, text: "", parts: [],
      version: null, camera: null, timer: undefined, moves: spec.move, isMoving: false,
      isFitted: false, isCameraDue: false, middle: [0, 0, 0], counts: null, field: null,
      colored: null, table: null,
      base: null, points: null, moved: null, deformation: null, undeformed: null,
      loads: {
        geometry: newLoad("mesh", readGeometry), field: newLoad("mesh-field", readFloats),
        deformation: newLoad("mesh-deformation", readFloats)
      },
      askTimer: undefined, asks: 0, legend: null, ownLegend: null, isDeleted: false
    };
    adopt(entry, element);
    entry.legend = entry.ownLegend; // from the start: no image that it could contradict
    paint(entry); // the background alone
    applySpec(entry, text);
    return entry;
  }
  /** @param {MeshEntry} entry */
  function remove(entry) {
    entry.isDeleted = true;
    loadsOf(entry).forEach(function (load) { load.request = null; });
    entry.scene.remove(); // before the timer's clear: a drag that it ends starts a post's timer
    clearTimeout(entry.timer);
    clearTimeout(entry.askTimer);
    entry.askTimer = undefined;
    if (entry.table !== null) entry.table.dispose();
    meshes.delete(entry.id);
  }
  /* the meshes shown: new ones drawn, swapped ones given their canvas, gone ones deleted */
  function syncMeshes() {
    /** @type {Set<string>} */
    var shown = new Set();
    document.querySelectorAll("[data-mesh]").forEach(function (element) {
      if (!(element instanceof HTMLElement)) return;
      var id = /** @type {string} */ (element.dataset.widget);
      var entry = meshes.get(id);
      shown.add(id);
      if (entry === undefined) {
        if (element.clientWidth === 0) return; // drawn once shown
        if (!scenes.isAvailable()) {
          showDescription(element);
          return;
        }
        try {
          meshes.set(id, create(element, id));
        } catch (error) {
          showDescription(element);
        }
      } else if (entry.element !== element) {
        adopt(entry, element);
        entry.scene.moveInto(element);
        applySpec(entry, /** @type {string} */ (element.dataset.mesh));
      } else {
        loadValues(entry); // again after a failure
        showBusy(entry);
      }
    });
    meshes.forEach(function (entry, id) {
      if (!shown.has(id) || !entry.element.isConnected) remove(entry);
    });
  }
  /* the file's name: the title's letters, digits, spaces, "-" and "_", the other characters
     as "_", as Qt names it (`image_name` in `chartimage.py`) */
  /** @param {string} title */
  function imageName(title) {
    return (title.replace(/[^\p{L}\p{N} _-]/gu, "_").trim() || "mesh") + ".png";
  }
  /* the view's image: the canvas drawn again at `IMAGE_SCALE` times its size, in the light theme
     whatever the page's (a figure for a document), under the title and over the field's legend */
  /** @param {MeshEntry} entry */
  function saveImage(entry) {
    var image = entry.drawn.image; // the image drawn now, whatever comes before the file
    var stage = document.createElement("div");
    stage.dataset.theme = "composeui";
    stage.style.cssText = "position: fixed; left: -100000px; top: 0;" +
      " background-color: var(--color-base-100); color: var(--color-base-content)";
    document.body.appendChild(stage);
    var style = getComputedStyle(stage);
    var background = rgbOf(style.backgroundColor);
    var ink = "rgb(" + rgbOf(style.color).join(",") + ")";
    stage.remove();
    dress(entry, background);
    entry.scene.capture(IMAGE_SCALE, function (picture, smoothing) {
      composeImage(picture, smoothing, image, background, ink).toBlob(function (blob) {
        window.ComposeUI.saveFile(/** @type {Blob} */ (blob), imageName(image.title));
      });
    });
    paint(entry); // the page's colors again, before the browser shows a frame
  }
  /**
   * @param {HTMLCanvasElement} picture @param {number} smoothing how many of its pixels, across,
   *   make a pixel of the image
   * @param {MeshImageSpec} spec
   * @param {number[]} background @param {string} ink
   */
  function composeImage(picture, smoothing, spec, background, ink) {
    var width = Math.round(picture.width / smoothing);
    var height = Math.round(picture.height / smoothing);
    var titleHeight = spec.title === "" ? 0 : IMAGE_TITLE_HEIGHT * IMAGE_SCALE;
    var legendHeight = spec.legend === null ? 0 : IMAGE_LEGEND_HEIGHT * IMAGE_SCALE;
    var canvas = document.createElement("canvas");
    canvas.width = width;
    canvas.height = titleHeight + height + legendHeight;
    var context = /** @type {CanvasRenderingContext2D} */ (canvas.getContext("2d"));
    context.fillStyle = "rgb(" + background.join(",") + ")";
    context.fillRect(0, 0, canvas.width, canvas.height);
    context.fillStyle = ink;
    context.textBaseline = "middle";
    if (titleHeight > 0) {
      context.font = "600 " + 16 * IMAGE_SCALE + "px system-ui, sans-serif";
      context.fillText(spec.title, 0, titleHeight / 2);
    }
    context.drawImage(picture, 0, titleHeight, width, height);
    if (spec.legend !== null) {
      drawLegend(context, spec.legend, titleHeight + height, width, ink);
    }
    return canvas;
  }
  /* the legend as the page shows it: centered under the mesh (a card centers what a figure
     holds), the title, a bar of the colors, the ticks under it, the bar inset by half the
     widest tick, so that the end ticks stay inside */
  /**
   * @param {CanvasRenderingContext2D} context
   * @param {NonNullable<MeshImageSpec["legend"]>} legend
   * @param {number} top @param {number} width @param {string} ink
   */
  function drawLegend(context, legend, top, width, ink) {
    var scale = IMAGE_SCALE;
    var tickFont = 12 * scale + "px system-ui, sans-serif";
    context.font = tickFont;
    var inset = legend.marks.reduce(function (widest, mark) {
      return Math.max(widest, context.measureText(mark[1]).width);
    }, 0) / 2;
    var legendWidth = Math.min(width, IMAGE_LEGEND_WIDTH * scale);
    var legendLeft = (width - legendWidth) / 2;
    var barLeft = legendLeft + inset;
    var barWidth = legendWidth - 2 * inset;
    var barTop = top + 34 * scale;
    var barHeight = 16 * scale;
    context.font = "600 " + 14 * scale + "px system-ui, sans-serif";
    context.textAlign = "left";
    context.fillText(legend.title, legendLeft, top + 20 * scale);
    // two stops at one place make a sharp edge, between two bands
    var gradient = context.createLinearGradient(barLeft, 0, barLeft + barWidth, 0);
    legend.stops.forEach(function (stop) { gradient.addColorStop(stop[0], stop[1]); });
    context.fillStyle = gradient;
    context.fillRect(barLeft, barTop, barWidth, barHeight);
    context.fillStyle = ink;
    context.font = tickFont;
    context.textAlign = "center";
    legend.marks.forEach(function (mark) {
      context.fillText(mark[1], barLeft + mark[0] * barWidth, barTop + barHeight + 12 * scale);
    });
  }
  document.addEventListener("click", function (event) {
    var button = /** @type {Element} */ (event.target).closest("[data-mesh-png]");
    if (!(button instanceof HTMLElement)) return;
    var figure = /** @type {HTMLElement} */ (button.closest("figure"));
    var element = figure.querySelector("[data-mesh]");
    if (!(element instanceof HTMLElement)) return;
    var entry = meshes.get(/** @type {string} */ (element.dataset.widget));
    // none before the mesh is drawn: nothing to save yet
    if (entry !== undefined) saveImage(entry);
  });
  /* the theme changed: the background and the parts' colors follow it */
  function repaintMeshes() {
    meshes.forEach(function (entry) { paint(entry); });
  }
  window.matchMedia("(prefers-color-scheme: dark)").addEventListener("change", repaintMeshes);
  window.ComposeUI.meshes = {sync: syncMeshes, repaint: repaintMeshes};
})();
