/* mesh views (see `WebMeshRenderer`): vtk.js draws each `[data-mesh]` element from its JSON
   and from the surfaces that the session's route gives at the JSON's version. A field's
   positions on its color scale come from a route of their own, at a version of their own. The page loads
   this script and vtk.js only once it shows its first mesh, from a swap too (see `page.js`),
   which then calls `sync` at each change of the page.

   A render window lives as long as its widget is on the page, whatever swaps its element: a
   new element of the same widget gets the old one's canvas, and the surfaces are fetched
   again only when their version changes. A browser keeps about 16 WebGL contexts: the
   window of a widget that left the page is deleted, its context freed. */
(function () {
  /* a failed fetch of a version is asked again at later changes of the page, a few times */
  var MAX_FAILURES = 5;
  /* the user's moves post the camera once they stop for this long, in milliseconds */
  var POST_DELAY = 150;
  /* what an arrow key turns, in degrees, and what + and - zoom by */
  var ROTATE_STEP = 10;
  var ZOOM_STEP = 1.25;
  /* how far a group's faces come forward, in the units of VTK's polygon offset, as on Qt
     (`qmesh.py`): they lie on the faces of the other cells, and would flicker through them */
  var GROUP_OFFSET = -2;
  /* the lightness of a background past which it is light, as on Qt */
  var LIGHT = 128;
  /* how many pixels of a saved image a pixel of the page gives, as on Qt: sharp in a document */
  var IMAGE_SCALE = 2;
  /* the heights of the image's title and legend, in the page's pixels */
  var IMAGE_TITLE_HEIGHT = 28;
  var IMAGE_LEGEND_HEIGHT = 72;
  /* the legend's width at most, as on the page (`WebMeshRenderer`) */
  var IMAGE_LEGEND_WIDTH = 512;
  /** @type {Map<string, MeshEntry>} each widget's render window, by widget id */
  var meshes = new Map();
  /** @type {boolean | null} whether the browser draws WebGL, once asked */
  var hasWebGL = null;
  var vtkMapper = vtk.Rendering.Core.vtkMapper;
  /* lines in front of the faces they lie on; process-wide in vtk.js, as in VTK */
  vtkMapper.setResolveCoincidentTopologyToPolygonOffset();

  function webGLAvailable() {
    if (hasWebGL === null) {
      var canvas = document.createElement("canvas");
      var context = canvas.getContext("webgl2") || canvas.getContext("webgl");
      hasWebGL = context !== null;
      loseContext(canvas);
    }
    return hasWebGL;
  }
  /** @param {HTMLCanvasElement} canvas */
  function loseContext(canvas) {
    var context = canvas.getContext("webgl2") || canvas.getContext("webgl");
    var extension = context === null ? null : context.getExtension("WEBGL_lose_context");
    if (extension !== null) extension.loseContext();
  }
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
  /** @param {Uint32Array} indices @param {number} size */
  function cellArray(indices, size) {
    var count = indices.length / size;
    var cells = new Uint32Array(count * (size + 1));
    for (var cell = 0, at = 0; cell < count; cell++) {
      cells[at++] = size;
      for (var corner = 0; corner < size; corner++) {
        cells[at++] = /** @type {number} */ (indices[cell * size + corner]);
      }
    }
    return cells;
  }
  /**
   * @param {MeshEntry} entry @param {any} points @param {Uint32Array} indices
   * @param {number} size 3 for triangles, 2 for lines
   */
  function addActor(entry, points, indices, size) {
    var data = vtk.Common.DataModel.vtkPolyData.newInstance();
    data.setPoints(points);
    (size === 3 ? data.getPolys() : data.getLines()).setData(cellArray(indices, size));
    var mapper = vtkMapper.newInstance();
    mapper.setInputData(data);
    var actor = vtk.Rendering.Core.vtkActor.newInstance();
    actor.setMapper(mapper);
    entry.renderer.addActor(actor);
    return actor;
  }
  /** @param {MeshEntry} entry */
  function removeParts(entry) {
    entry.colored = null; // new actors: without the field's values
    entry.parts.forEach(function (part) {
      [part.faces, part.edges, part.lines].forEach(function (actor) {
        if (actor !== null) {
          entry.renderer.removeActor(actor);
          actor.getMapper().delete();
          actor.delete();
        }
      });
    });
    entry.parts = [];
  }
  /* the surfaces: a header's length, the header, the points, then each part's arrays (see
     `_geometry` in `graphics.py`) */
  /** @param {MeshEntry} entry @param {ArrayBuffer} buffer */
  function showGeometry(entry, buffer) {
    var headerLength = new DataView(buffer).getUint32(0, true);
    /** @type {MeshGeometryHeader} */
    var header = JSON.parse(new TextDecoder().decode(new Uint8Array(buffer, 4, headerLength)));
    var offset = 4 + headerLength;
    /** @param {number} length */
    function take(length) {
      var array = new Uint32Array(buffer, offset, length);
      offset += length * 4;
      return array;
    }
    entry.counts = header.parts;
    var points = vtk.Common.Core.vtkPoints.newInstance();
    points.setData(new Float32Array(buffer, offset, header.points * 3), 3);
    offset += header.points * 12;
    removeParts(entry);
    entry.parts = header.parts.map(function (counts, index) {
      var triangles = take(counts[0] * 3);
      take(counts[0]); // each triangle's cell: for picking, not drawn
      var edges = take(counts[1] * 2);
      var segments = take(counts[2] * 2);
      var part = {
        faces: addActor(entry, points, triangles, 3),
        edges: counts[1] > 0 ? addActor(entry, points, edges, 2) : null,
        lines: counts[2] > 0 ? addActor(entry, points, segments, 2) : null
      };
      part.faces.getProperty().setInterpolationToFlat();
      var look = entry.spec.parts[index];
      if (look !== undefined && look.group) {
        part.faces.getMapper().setRelativeCoincidentTopologyPolygonOffsetParameters(
          GROUP_OFFSET, GROUP_OFFSET
        );
        // and its lines as far, still in front of its faces, as Qt's one actor draws both
        [part.edges, part.lines].forEach(function (actor) {
          if (actor !== null) {
            actor.getMapper().setRelativeCoincidentTopologyLineOffsetParameters(
              GROUP_OFFSET, GROUP_OFFSET
            );
          }
        });
      }
      return part;
    });
    // before the frame: vtk.js doesn't reset the clipping range on render, and the range of
    // the empty scene would draw back faces over front ones (technical guide, "The mesh view")
    entry.renderer.resetCameraClippingRange();
    paint(entry);
  }
  /* the parts' colors, opacity and edges, and the background, from the spec and the theme,
     or from `look`, an image's */
  /**
   * @param {MeshEntry} entry
   * @param {{background: number[], lineScale: number}} [look]
   */
  function paint(entry, look) {
    var spec = entry.spec;
    var background = look === undefined ? backgroundOf(entry.element) : look.background;
    var lineScale = look === undefined ? 1 : look.lineScale;
    var lineWidth = spec.line_width * lineScale;
    var isDark = (Math.max.apply(null, background) + Math.min.apply(null, background)) / 2 <
      LIGHT;
    entry.renderer.setBackground(background.map(function (value) { return value / 255; }));
    // the field's values and table set again only when what they are made of changes: a swap
    // of the fragment, such as a camera's post answered, would send them to the GPU again
    var colored = JSON.stringify([
      entry.version, spec.version, spec.field, entry.field === null ? null : entry.field.version,
      isDark, spec.parts.map(function (look) { return look.group; })
    ]);
    var table = colored === entry.colored ? undefined : fieldTable(entry, isDark);
    entry.colored = colored;
    entry.parts.forEach(function (part, index) {
      var look = spec.parts[index];
      if (look === undefined) return; // another version on its way, with its own parts
      if (table !== undefined) colorByField(entry, part, index, look.group ? table : null);
      var color = rgb(look.colors[isDark ? 1 : 0]);
      part.faces.getProperty().setColor(color);
      part.faces.getProperty().setOpacity(look.opacity);
      if (part.lines !== null) {
        part.lines.getProperty().setColor(color);
        part.lines.getProperty().setOpacity(look.opacity);
        part.lines.getProperty().setLineWidth(lineWidth);
      }
      if (part.edges !== null) {
        part.edges.getProperty().setColor(rgb(spec.edge_color));
        part.edges.getProperty().setLineWidth(spec.edge_width * lineScale);
        part.edges.setVisibility(look.edges);
      }
    });
    entry.window.getRenderWindow().render();
  }
  /* the field's colors from 0 to 1, and the grey of no value; null while the field shown is
     not drawn: none, or its positions or the surfaces at their versions not here yet */
  /** @param {MeshEntry} entry @param {boolean} isDark */
  function fieldTable(entry, isDark) {
    var field = entry.spec.field;
    if (field === null || entry.field === null || entry.field.version !== field.version ||
        entry.version !== entry.spec.version) return null;
    var table = vtk.Common.Core.vtkLookupTable.newInstance();
    // before the table, which sets the special colors from it
    table.setNanColor.apply(table, rgb(field.nan_colors[isDark ? 1 : 0]).concat([1]));
    table.setTable(field.table.map(function (color) {
      return rgb(color).map(function (value) { return Math.round(value * 255); }).concat([255]);
    }));
    table.setMappingRange(0, 1);
    return table;
  }
  /** @param {any} mapper @param {any} table @param {Float32Array} values @param {boolean} onPoints */
  function setScalars(mapper, table, values, onPoints) {
    var data = mapper.getInputData();
    var array = vtk.Common.Core.vtkDataArray.newInstance({
      name: "field", values: values, numberOfComponents: 1
    });
    (onPoints ? data.getPointData() : data.getCellData()).setScalars(array);
    (onPoints ? data.getCellData() : data.getPointData()).setScalars(null);
    mapper.setLookupTable(table);
    mapper.setUseLookupTableScalarRange(true);
    mapper.setColorModeToMapScalars();
    // the positions interpolated across a face, then colored, as on Qt: not the corners'
    // colors blended, which would muddy them
    mapper.setInterpolateScalarsBeforeMapping(true);
    if (onPoints) mapper.setScalarModeToUsePointData();
    else mapper.setScalarModeToUseCellData();
    mapper.setScalarVisibility(true);
  }
  /* a part's faces and lines in the field's colors with `table`, or in the part's own color */
  /** @param {MeshEntry} entry @param {MeshPart} part @param {number} index @param {any} table */
  function colorByField(entry, part, index, table) {
    var actors = [part.faces, part.lines];
    if (table === null || entry.field === null) {
      actors.forEach(function (actor) {
        if (actor !== null) actor.getMapper().setScalarVisibility(false);
      });
      return;
    }
    var positions = entry.field.positions;
    var onPoints = /** @type {MeshFieldSpec} */ (entry.spec.field).on === "points";
    var counts = /** @type {[number, number, number][]} */ (entry.counts);
    // one per cell: each part's triangles, then its segments, part after part
    var start = 0;
    for (var before = 0; before < index; before++) {
      start += /** @type {[number, number, number]} */ (counts[before])[0] +
        /** @type {[number, number, number]} */ (counts[before])[2];
    }
    var own = /** @type {[number, number, number]} */ (counts[index]);
    setScalars(part.faces.getMapper(), table,
      onPoints ? positions : positions.subarray(start, start + own[0]), onPoints);
    if (part.lines !== null) {
      setScalars(part.lines.getMapper(), table,
        onPoints ? positions : positions.subarray(start + own[0], start + own[0] + own[2]),
        onPoints);
    }
  }
  /* the field's positions at the spec's version, fetched when it changes */
  /** @param {MeshEntry} entry */
  function loadField(entry) {
    var field = entry.spec.field;
    if (field === null) {
      entry.fieldLoading = null;
      entry.field = null;
      return;
    }
    var version = field.version;
    if (entry.field !== null && entry.field.version === version) return;
    if (version === entry.fieldLoading || entry.fieldFailures >= MAX_FAILURES) return;
    entry.fieldLoading = version;
    window.ComposeUI.fetch("/_composeui/widget/" + entry.id + "/mesh-field?version=" +
      encodeURIComponent(version)).then(function (response) {
      if (!response.ok) throw new Error("Field unavailable");
      return response.arrayBuffer();
    }).then(function (buffer) {
      // a later version asked since, or the widget left the page: dropped
      if (entry.fieldLoading !== version) return;
      entry.fieldLoading = null;
      entry.fieldFailures = 0;
      entry.field = {version: version, positions: new Float32Array(buffer)};
      paint(entry);
    }).catch(function () {
      if (entry.fieldLoading !== version) return;
      entry.fieldLoading = null;
      entry.fieldFailures += 1;
    });
  }
  /** @param {MeshCameraSpec} camera @returns {number[]} */
  function cameraValues(camera) {
    return camera.position.concat(camera.focal_point, camera.view_up);
  }
  /** @param {MeshEntry} entry @param {MeshCameraSpec} camera */
  function setCamera(entry, camera) {
    var vtkCamera = entry.renderer.getActiveCamera();
    vtkCamera.setViewAngle(entry.spec.view_angle);
    vtkCamera.setFocalPoint.apply(vtkCamera, camera.focal_point);
    vtkCamera.setPosition.apply(vtkCamera, camera.position);
    vtkCamera.setViewUp.apply(vtkCamera, camera.view_up);
    entry.renderer.resetCameraClippingRange();
    entry.camera = cameraValues(camera);
  }
  /* the user moved the camera: posted once they stop */
  /** @param {MeshEntry} entry */
  function cameraMoved(entry) {
    var vtkCamera = entry.renderer.getActiveCamera();
    /** @type {MeshCameraSpec} */
    var camera = {
      position: vtkCamera.getPosition(),
      focal_point: vtkCamera.getFocalPoint(),
      view_up: vtkCamera.getViewUp()
    };
    entry.camera = cameraValues(camera);
    var move = ++entry.moves;
    entry.isMoving = true;
    /* the move posted, or dropped: the server's camera counts again */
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
          position: camera.position.join(","),
          focal_point: camera.focal_point.join(","),
          view_up: camera.view_up.join(",")
        },
        swap: "none"
      }).then(settled, settled);
    }, POST_DELAY);
  }
  /** @param {MeshEntry} entry */
  function load(entry) {
    var version = entry.spec.version;
    if (version === null) {
      // also when no version was shown yet: a load still on its way is dropped
      entry.loading = null;
      removeParts(entry);
      entry.version = null;
      entry.element.setAttribute("aria-busy", "false");
      entry.window.getRenderWindow().render();
      return;
    }
    if (version === entry.version || version === entry.loading) return;
    if (entry.failures >= MAX_FAILURES) return;
    entry.loading = version;
    entry.element.setAttribute("aria-busy", "true");
    window.ComposeUI.fetch(
      "/_composeui/widget/" + entry.id + "/mesh?version=" + encodeURIComponent(version)
    ).then(function (response) {
      if (!response.ok) throw new Error("Mesh unavailable");
      return response.arrayBuffer();
    }).then(function (buffer) {
      // a later version asked since, or the widget left the page: dropped
      if (entry.loading !== version) return;
      entry.loading = null;
      entry.failures = 0;
      entry.version = version;
      showGeometry(entry, buffer);
      entry.element.setAttribute("aria-busy", "false");
    }).catch(function () {
      if (entry.loading !== version) return;
      entry.loading = null;
      entry.failures += 1;
      // asked again at a later change of the page, which sets it busy again
      entry.element.setAttribute("aria-busy", "false");
    });
  }
  /* a new element of the widget, or the first: the canvas goes into it, and it takes keys */
  /** @param {MeshEntry} entry @param {HTMLElement} element */
  function adopt(entry, element) {
    entry.element = element;
    element.appendChild(entry.container);
    element.setAttribute("aria-busy", String(entry.loading !== null));
    element.addEventListener("keydown", function (event) {
      if (!entry.spec.enabled) return;
      var vtkCamera = entry.renderer.getActiveCamera();
      if (event.key === "+" || event.key === "=") vtkCamera.dolly(ZOOM_STEP);
      else if (event.key === "-") vtkCamera.dolly(1 / ZOOM_STEP);
      else if (event.key === "ArrowLeft") vtkCamera.azimuth(ROTATE_STEP);
      else if (event.key === "ArrowRight") vtkCamera.azimuth(-ROTATE_STEP);
      else if (event.key === "ArrowUp") vtkCamera.elevation(-ROTATE_STEP);
      else if (event.key === "ArrowDown") vtkCamera.elevation(ROTATE_STEP);
      else return;
      event.preventDefault();
      vtkCamera.orthogonalizeViewUp();
      entry.renderer.resetCameraClippingRange();
      entry.window.getRenderWindow().render();
      cameraMoved(entry);
    });
  }
  /** @param {MeshEntry} entry @param {string} text the element's JSON */
  function applySpec(entry, text) {
    /** @type {MeshSpec} */
    var spec = JSON.parse(text);
    if (spec.version !== entry.spec.version) entry.failures = 0;
    if ((spec.field === null ? null : spec.field.version) !==
        (entry.spec.field === null ? null : entry.spec.field.version)) entry.fieldFailures = 0;
    entry.text = text;
    entry.spec = spec;
    // the user's moves off while disabled; the keys check the spec
    entry.container.style.pointerEvents = spec.enabled ? "" : "none";
    // a camera that code set; not the user's own, which comes back in each swap. While the
    // user's move is not posted yet, the server's camera is older: the move wins, and its
    // post sets the server's. A disabled view drops the post: the server's camera wins.
    var values = cameraValues(spec.camera);
    var isMoving = entry.isMoving && spec.enabled;
    if (entry.camera === null || !isMoving && values.some(function (value, index) {
      return value !== /** @type {number[]} */ (entry.camera)[index];
    })) setCamera(entry, spec.camera);
    paint(entry);
    load(entry);
    loadField(entry);
  }
  /** @param {HTMLElement} element @param {string} id */
  function create(element, id) {
    var text = /** @type {string} */ (element.dataset.mesh);
    var container = document.createElement("div");
    container.style.position = "absolute";
    container.style.inset = "0";
    var view = vtk.Rendering.Misc.vtkGenericRenderWindow.newInstance({
      listenWindowResize: false
    });
    view.setContainer(container);
    // the element takes the focus and the keys, not vtk.js's own container
    container.removeAttribute("tabindex");
    var style = view.getInteractor().getInteractorStyle();
    // vtk.js's keys would change the view without the server knowing, as on Qt
    style.handleKeyPress = style.handleKeyDown = style.handleKeyUp = function () {};
    /** @type {MeshEntry} */
    var entry = {
      id: id, element: element, container: container, window: view,
      renderer: view.getRenderer(), spec: JSON.parse(text), text: "", parts: [],
      version: null, loading: null, failures: 0, camera: null, timer: undefined, moves: 0,
      isMoving: false, counts: null, field: null, fieldLoading: null, fieldFailures: 0,
      colored: null,
      observer: new ResizeObserver(function () {
        if (container.clientWidth > 0 && container.clientHeight > 0) view.resize();
      }),
      isDeleted: false
    };
    style.onEndInteractionEvent(function () { cameraMoved(entry); });
    // a click gives the element the focus, which vtk.js's handling of the pointer keeps away
    container.addEventListener("pointerdown", function () {
      entry.element.focus({preventScroll: true});
    });
    adopt(entry, element);
    view.resize();
    entry.observer.observe(container);
    applySpec(entry, text);
    return entry;
  }
  /** @param {MeshEntry} entry */
  function remove(entry) {
    entry.isDeleted = true;
    entry.loading = null;
    entry.fieldLoading = null;
    clearTimeout(entry.timer);
    entry.observer.disconnect();
    var canvas = entry.container.querySelector("canvas");
    removeParts(entry);
    entry.window.delete();
    // now, not when the page's memory is collected: the browser keeps few contexts
    if (canvas !== null) loseContext(canvas);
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
        if (!webGLAvailable()) {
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
        applySpec(entry, /** @type {string} */ (element.dataset.mesh));
      } else {
        load(entry); // again after a failure
        loadField(entry);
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
  /* the view's image: the canvas drawn again at `IMAGE_SCALE` times its size, in the light
     theme whatever the page's (a figure for a document), under the title and over the
     field's legend. vtk.js draws it, and the page again, in the click's task: the browser
     shows no frame between them, and no other event comes between them. */
  /** @param {MeshEntry} entry */
  function saveImage(entry) {
    var name = imageName(entry.spec.image.title);
    var stage = document.createElement("div");
    stage.dataset.theme = "composeui";
    stage.style.cssText = "position: fixed; left: -100000px; top: 0;" +
      " background-color: var(--color-base-100); color: var(--color-base-content)";
    document.body.appendChild(stage);
    var style = getComputedStyle(stage);
    var background = rgbOf(style.backgroundColor);
    var ink = "rgb(" + rgbOf(style.color).join(",") + ")";
    stage.remove();
    var renderWindow = entry.window.getRenderWindow();
    // the canvas has a pixel per device pixel: twice the page's pixels on a HiDPI screen.
    // The image has `IMAGE_SCALE` per page's pixel whatever the screen, as on Qt: its texts
    // and its edges, drawn on the capture's canvas, are sized in them
    var scale = IMAGE_SCALE / window.devicePixelRatio;
    paint(entry, {background: background, lineScale: IMAGE_SCALE});
    /** @type {Promise<string>} */
    var captured = renderWindow.captureImages("image/png", {scale: scale})[0];
    // now: vtk.js would draw on its own later, and a repaint before then (a swap, a field
    // loaded, the theme) would give the page's colors. The draw captures at once, and the
    // page's colors come back in the promise's callback, before any other event.
    renderWindow.render();
    captured.then(function (url) {
      paint(entry);
      var picture = new Image();
      picture.onload = function () {
        var canvas = composeImage(picture, entry.spec.image, background, ink);
        canvas.toBlob(function (blob) {
          window.ComposeUI.saveFile(/** @type {Blob} */ (blob), name);
        });
      };
      picture.src = url;
    });
  }
  /**
   * @param {HTMLImageElement} picture @param {MeshImageSpec} spec
   * @param {number[]} background @param {string} ink
   */
  function composeImage(picture, spec, background, ink) {
    var titleHeight = spec.title === "" ? 0 : IMAGE_TITLE_HEIGHT * IMAGE_SCALE;
    var legendHeight = spec.legend === null ? 0 : IMAGE_LEGEND_HEIGHT * IMAGE_SCALE;
    var canvas = document.createElement("canvas");
    canvas.width = picture.width;
    canvas.height = titleHeight + picture.height + legendHeight;
    var context = /** @type {CanvasRenderingContext2D} */ (canvas.getContext("2d"));
    context.fillStyle = "rgb(" + background.join(",") + ")";
    context.fillRect(0, 0, canvas.width, canvas.height);
    context.fillStyle = ink;
    context.textBaseline = "middle";
    if (titleHeight > 0) {
      context.font = "600 " + 16 * IMAGE_SCALE + "px system-ui, sans-serif";
      context.fillText(spec.title, 0, titleHeight / 2);
    }
    context.drawImage(picture, 0, titleHeight);
    if (spec.legend !== null) {
      drawLegend(context, spec.legend, titleHeight + picture.height, picture.width, ink);
    }
    return canvas;
  }
  /* the legend as the page shows it: the title, a bar of the colors, the ticks under it,
     the bar inset by half the widest tick, so that the end ticks stay inside */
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
    var barLeft = inset;
    var barWidth = Math.min(width, IMAGE_LEGEND_WIDTH * scale) - 2 * inset;
    var barTop = top + 34 * scale;
    var barHeight = 16 * scale;
    context.font = "600 " + 14 * scale + "px system-ui, sans-serif";
    context.textAlign = "left";
    context.fillText(legend.title, 0, top + 20 * scale);
    // evenly spaced, as CSS's linear-gradient spaces them
    var gradient = context.createLinearGradient(barLeft, 0, barLeft + barWidth, 0);
    var last = Math.max(1, legend.colors.length - 1);
    legend.colors.forEach(function (color, index) {
      gradient.addColorStop(index / last, color);
    });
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
