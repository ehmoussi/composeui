/* mesh views (see `WebMeshRenderer`): vtk.js draws each `[data-mesh]` element from its JSON
   and from the surfaces that the session's route gives at the JSON's version. A field's
   positions on its color scale come from a route of their own, at a version of their own, and
   so does how far a deformation moves each point: the script moves the points by it times the
   JSON's scale, so that a change of the scale fetches nothing. The page loads
   this script and vtk.js only once it shows its first mesh, from a swap too (see `page.js`),
   which then calls `sync` at each change of the page.

   The view goes from one whole image to the next: the surfaces, the field, the deformation,
   the title and the legend of the last one stay (`drawn`) until those of the new JSON are all
   here, or can't be fetched, then the script draws once (`show`).

   A render window lives as long as its widget is on the page, whatever swaps its element: a
   new element of the same widget gets the old one's canvas, and the surfaces are fetched
   again only when their version changes. A browser keeps about 16 WebGL contexts: the
   window of a widget that left the page is deleted, its context freed. */
(function () {
  /* a failed fetch of a version is asked again at later changes of the page, a few times */
  var MAX_FAILURES = 5;
  /* the server shows another version than the page by the time it is asked for one: the answer
     that brings it is most often on its way. The page asks for the view after this long, in
     milliseconds, such as when another tab of the session changed it */
  var ASK_DELAY = 1000;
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
  /* the width and height of the axes in the corner, in the page's pixels */
  var AXES_SIZE = 96;
  /* what a drag on the axes turns, in degrees per pixel, and how far the pointer goes before
     a press, on the axes or the mesh, is a drag, in pixels: `MESH_DRAG_DISTANCE` on Qt */
  var AXES_TURN = 2;
  var DRAG_DISTANCE = 3;
  /* how far from a line cell the pointer still picks it, in pixels, and how near two depths are
     at the same place, as a share of the depth: `MESH_LINE_REACH` and `MESH_SAME_DEPTH` on Qt */
  var LINE_REACH = 4;
  var SAME_DEPTH = 1e-5;
  /* how much a face slants at most where a line on it is picked beside the line itself, as the
     depth that it goes for a pixel's size on the screen: `MESH_LINE_SLANT` on Qt */
  var LINE_SLANT = 10;
  /* how long the pointer rests before the text of the place shows, in ms, and how far from the
     pointer the text is, in pixels: `MESH_REST_DELAY` and `MESH_HOVER_GAP` on Qt */
  var REST_DELAY = 150;
  var HOVER_GAP = 12;
  /* the renderers that draw with the processor, by their names: Chromium's SwiftShader, Mesa's
     llvmpipe and softpipe, Windows's Basic Render Driver, and Apple's Software Renderer */
  var SOFTWARE = /swiftshader|llvmpipe|softpipe|basic render|software/i;
  /* without a graphics card, how many pixels the mesh at rest is drawn with, across a pixel of
     the page or of a saved image: the browser shrinks them, which smooths the edges */
  var REST_PIXELS = 2;
  /* the pixels that such a canvas is enlarged to at most: each takes 8 bytes, and as many again
     in a saved image */
  var MAX_PIXELS = 16e6;
  /* the most colors of a field's table: vtk.js makes a texture of up to 4094 */
  var MAX_TEXELS = 4080;
  /** @type {Map<string, MeshEntry>} each widget's render window, by widget id */
  var meshes = new Map();
  /** @type {boolean | null} whether the browser draws WebGL, once asked */
  var hasWebGL = null;
  /* whether the processor draws, without a graphics card. A name that the browser hides or
     that `SOFTWARE` doesn't know counts as a card's */
  var isSoftware = false;
  /* how large a canvas the browser draws, in pixels, across and down */
  var maxSize = 0;
  var vtkMapper = vtk.Rendering.Core.vtkMapper;
  /* lines in front of the faces they lie on; process-wide in vtk.js, as in VTK */
  vtkMapper.setResolveCoincidentTopologyToPolygonOffset();
  /* a canvas without antialiasing when the processor draws: a frame of a large mesh then takes a
     third of the time. A context keeps for life what it is made with, and vtk.js makes its own as
     soon as the window is: this one comes first, and vtk.js's request gives it back */
  vtk.Rendering.Core.vtkRenderWindow.registerViewConstructor("WebGL",
    /** @param {any} values */
    function (values) {
      var view = vtk.Rendering.OpenGL.vtkRenderWindow.newInstance(values);
      // the other attributes are vtk.js's own (`get3DContext`)
      if (isSoftware) view.getCanvas().getContext("webgl2", {
        antialias: false, preserveDrawingBuffer: false, depth: true, alpha: true,
        powerPreference: "high-performance"
      });
      return view;
    }
  );

  function webGLAvailable() {
    if (hasWebGL === null) {
      var canvas = document.createElement("canvas");
      var context = canvas.getContext("webgl2") || canvas.getContext("webgl");
      hasWebGL = context !== null;
      if (context !== null) {
        var names = context.getExtension("WEBGL_debug_renderer_info");
        isSoftware = SOFTWARE.test(String(context.getParameter(
          names === null ? context.RENDERER : names.UNMASKED_RENDERER_WEBGL
        )));
        maxSize = context.getParameter(context.MAX_RENDERBUFFER_SIZE);
      }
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
  /** how many times larger to draw a canvas of `width` by `height` pixels that no graphics card
   * smooths: `wanted`, or less for a canvas too large; 1 with a card
   * @param {number} width @param {number} height @param {number} wanted */
  function restScale(width, height, wanted) {
    if (!isSoftware) return 1;
    return Math.max(1, Math.min(
      wanted, maxSize / Math.max(width, height), Math.sqrt(MAX_PIXELS / (width * height))
    ));
  }
  /* the canvas's size: its pixels on the screen, times the entry's scale. Gives whether it
     changed: the browser then clears the canvas, which is to draw in the same task */
  /** @param {MeshEntry} entry @returns {boolean} */
  function sizeCanvas(entry) {
    var box = entry.container.getBoundingClientRect();
    var ratio = window.devicePixelRatio || 1;
    var width = Math.floor(box.width * ratio);
    var height = Math.floor(box.height * ratio);
    if (width === 0 || height === 0) return false; // not shown: its size stays for when it is
    // the screen's own pixels while the user holds the mesh: the frames follow their move. At
    // rest, no more than `REST_PIXELS` times these on a page zoomed out, which has fewer
    entry.scale = entry.held.size > 0 ? 1 :
      restScale(width, height, REST_PIXELS / Math.max(1, ratio));
    return entry.window.getApiSpecificRenderWindow().setSize(
      Math.floor(width * entry.scale), Math.floor(height * entry.scale)
    );
  }
  /* a pointer pressed on the mesh or its axes. Before vtk.js reads the press: it keeps the
     pointer's place in the canvas's pixels, and the mesh would jump if their size changed after */
  /** @param {MeshEntry} entry @param {PointerEvent} press */
  function startHold(entry, press) {
    if (press.button > 2) return; // vtk.js takes the three first buttons only
    if (entry.still !== null) startMove(entry); // a second finger: no click any more
    entry.held.set(press.pointerId, press);
    if (sizeCanvas(entry)) paint(entry); // the lines' widths are in the canvas's pixels
  }
  /* the user moves the camera from here on: theirs stays, at any size. A press in place is no
     move, though vtk.js starts one: the camera stays the app's. A press that vtk.js didn't take,
     such as during the wheel's move, starts none: no end of it would come */
  /** @param {MeshEntry} entry */
  function startMove(entry) {
    var still = entry.still;
    entry.still = null;
    if (still !== null && !still.isTaken) return;
    entry.isFitted = entry.isCameraDue = false;
    entry.isDragging = true;
  }
  /* whether the pointer is still where it was pressed, but for a hand's tremble */
  /** @param {PointerEvent} press @param {PointerEvent} event */
  function isNear(press, event) {
    return Math.hypot(event.clientX - press.clientX, event.clientY - press.clientY) <
      DRAG_DISTANCE;
  }
  /* the pointer released, or its view disabled. vtk.js misses the release when a swap during the
     drag moved the canvas, which loses the pointer: its drag ends here too, which posts the
     camera. After a release that it got, it does nothing */
  /** @param {MeshEntry} entry @param {number} pointer */
  function endHold(entry, pointer) {
    var press = entry.held.get(pointer);
    if (press === undefined) return;
    entry.held.delete(pointer);
    entry.window.getInteractor().handlePointerCancel(press);
    entry.still = null; // after vtk.js's end of the press, which is then no move
    if (sizeCanvas(entry)) paint(entry);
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
    return addActorOf(entry, data);
  }
  /** @param {MeshEntry} entry @param {any} data the actor's `vtkPolyData` */
  function addActorOf(entry, data) {
    var mapper = vtkMapper.newInstance();
    mapper.setInputData(data);
    var actor = vtk.Rendering.Core.vtkActor.newInstance();
    actor.setMapper(mapper);
    actor.getProperty().setAmbient(entry.spec.light.ambient);
    actor.getProperty().setDiffuse(1 - entry.spec.light.ambient);
    entry.renderer.addActor(actor);
    return actor;
  }
  /** @param {MeshEntry} entry @param {any} actor */
  function removeActor(entry, actor) {
    entry.renderer.removeActor(actor);
    actor.getMapper().delete();
    actor.delete();
  }
  /** @param {MeshEntry} entry */
  function removeParts(entry) {
    entry.colored = null; // new actors: without the field's values
    removeUndeformed(entry); // of these parts
    entry.parts.forEach(function (part) {
      [part.faces, part.edges, part.lines].forEach(function (actor) {
        if (actor !== null) removeActor(entry, actor);
      });
    });
    entry.parts = [];
  }
  /** @param {MeshEntry} entry */
  function removeUndeformed(entry) {
    if (entry.undeformed === null) return;
    entry.undeformed.actors.forEach(function (actor) { removeActor(entry, actor); });
    entry.undeformed = null;
  }
  /* the mesh before its deformation, of the groups shown only if any, as the JSON drawn has it:
     nothing without a deformation. It is made of what the page has: the
     geometry's points, and each part's own triangles, edges and segments */
  /** @param {MeshEntry} entry @param {boolean} isDark @param {number} lineScale */
  function showUndeformed(entry, isDark, lineScale) {
    var spec = entry.drawn;
    var look = spec.undeformed;
    // `movePoints` moved them, unless what moves them could not be fetched
    if (look === null || entry.moved === null || spec.deformation === null) {
      removeUndeformed(entry);
      return;
    }
    // the same actors for another scale or opacity: the GPU has theirs
    var shape = look.shape;
    if (entry.undeformed === null || entry.undeformed.shape !== shape) {
      removeUndeformed(entry);
      var points = vtk.Common.Core.vtkPoints.newInstance();
      points.setData(/** @type {Float32Array} */ (entry.base), 3);
      /** @type {any[]} */
      var actors = [];
      entry.parts.forEach(function (part, index) {
        var own = spec.parts[index];
        if (own === undefined || !own.group) return; // the other cells
        if (shape === "surface") {
          var faces = addActor(entry, points, part.triangles, 3);
          faces.getProperty().setInterpolationToFlat();
          actors.push(faces);
        } else if (part.edges !== null) {
          var data = vtk.Common.DataModel.vtkPolyData.newInstance();
          data.setPoints(points);
          data.setLines(part.edges.getMapper().getInputData().getLines()); // no second copy
          actors.push(addActorOf(entry, data));
        }
        if (part.segments.length > 0) actors.push(addActor(entry, points, part.segments, 2));
      });
      actors.forEach(function (actor) { actor.setVisibility(false); });
      entry.undeformed = {shape: shape, actors: actors};
    }
    // hidden at a scale of 0, not removed: an animation goes through it, and the GPU keeps them
    var isMoved = spec.deformation.scale !== 0;
    var isShown = entry.undeformed.actors.map(function (actor) { return actor.getVisibility(); });
    entry.undeformed.actors.forEach(function (actor) { actor.setVisibility(isMoved); });
    // the camera of the app or the user stays: nothing else shows it what came
    if (isShown.indexOf(!isMoved) >= 0) entry.renderer.resetCameraClippingRange();
    var color = rgb(look.colors[isDark ? 1 : 0]);
    var opacity = look.opacity;
    var width = (shape === "edges" ? spec.edge_width : spec.line_width) * lineScale;
    entry.undeformed.actors.forEach(function (actor) {
      actor.getProperty().setColor(color);
      actor.getProperty().setOpacity(opacity);
      actor.getProperty().setLineWidth(width);
      actor.getProperty().setLighting(shape === "surface"); // an edge has no side for the lamp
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
    return {counts: header.parts, base: base, parts: parts};
  }
  /** @param {MeshEntry} entry @param {MeshGeometry} geometry */
  function showGeometry(entry, geometry) {
    entry.counts = geometry.counts;
    var points = vtk.Common.Core.vtkPoints.newInstance();
    entry.base = geometry.base;
    points.setData(entry.base, 3);
    entry.points = points;
    entry.moved = null; // the points where the geometry has them
    removeParts(entry);
    entry.parts = geometry.parts.map(function (arrays, index) {
      var triangles = arrays.triangles;
      var edges = arrays.edges;
      var segments = arrays.segments;
      /** @type {MeshPart} */
      var part = {
        faces: addActor(entry, points, triangles, 3),
        edges: edges.length > 0 ? addActor(entry, points, edges, 2) : null,
        lines: segments.length > 0 ? addActor(entry, points, segments, 2) : null,
        triangles: triangles,
        segments: segments,
        ownCorners: false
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
    // before the frame, which `show` draws: vtk.js doesn't reset the clipping range on render,
    // and the range of the empty scene would draw back faces over front ones (technical guide,
    // "The mesh view on the web")
    entry.renderer.resetCameraClippingRange();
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
    restAgain(entry);
  }
  /* whether the browser took the canvas's graphics back, until it gives them back */
  /** @param {MeshEntry} entry @returns {boolean} */
  function isLost(entry) {
    var context = entry.window.getInteractor().getView().getContext(); // null before a draw
    return context !== null && context.isContextLost();
  }
  /* the next draw goes through, but not without graphics: vtk.js would throw, then draw no more */
  /** @param {MeshEntry} entry */
  function letDraw(entry) {
    entry.window.getInteractor().setEnableRender(!isLost(entry));
  }
  /* a draw of what changed. vtk.js draws at each frame while a gesture lasts, and 0.8 s after
     the wheel, whether the camera moved or not: `create` lets a draw through only after a change
     of the camera, which it hears, or of anything else, which this tells. A `render` called
     without this function draws nothing. During a gesture, the draw comes at the next frame */
  /** @param {MeshEntry} entry */
  function draw(entry) {
    letDraw(entry);
    entry.window.getRenderWindow().render();
  }
  /* the parts' colors, opacity and edges, and the background, from the spec and the theme,
     or from `look`, an image's */
  /**
   * @param {MeshEntry} entry
   * @param {{background: number[], lineScale: number}} [look]
   */
  function paint(entry, look) {
    var spec = entry.drawn;
    var background = look === undefined ? backgroundOf(entry.element) : look.background;
    var lineScale = look === undefined ? entry.scale : look.lineScale;
    var lineWidth = spec.line_width * lineScale;
    var isDark = (Math.max.apply(null, background) + Math.min.apply(null, background)) / 2 <
      LIGHT;
    entry.renderer.setBackground(background.map(function (value) { return value / 255; }));
    movePoints(entry);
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
      if (look === undefined) return; // the last surfaces, after a failed fetch of the JSON's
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
    showUndeformed(entry, isDark, lineScale);
    draw(entry);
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
    entry.points.setData(data, 3); // which tells the parts' mappers
    entry.parts.forEach(function (part) {
      if (part.ownCorners) setOwnCorners(part, data);
    });
    // the moved points may stand past the clipping range of the points before
    entry.renderer.resetCameraClippingRange();
  }
  /* a part's faces and lines with a point of their own at each corner, from the points
     `data`: a field on the cells' corners gives two cells that share a point their own value
     there, which a shared point can't show */
  /** @param {MeshPart} part @param {Float32Array} data */
  function setOwnCorners(part, data) {
    [[part.faces, part.triangles, 3], [part.lines, part.segments, 2]].forEach(function (item) {
      var actor = item[0];
      if (actor === null) return;
      var indices = /** @type {Uint32Array} */ (item[1]);
      var size = /** @type {number} */ (item[2]);
      var corners = new Float32Array(indices.length * 3);
      for (var corner = 0; corner < indices.length; corner++) {
        var point = /** @type {number} */ (indices[corner]) * 3;
        corners[corner * 3] = /** @type {number} */ (data[point]);
        corners[corner * 3 + 1] = /** @type {number} */ (data[point + 1]);
        corners[corner * 3 + 2] = /** @type {number} */ (data[point + 2]);
      }
      var polyData = actor.getMapper().getInputData();
      if (part.ownCorners) {
        polyData.getPoints().setData(corners, 3);
        return;
      }
      var points = vtk.Common.Core.vtkPoints.newInstance();
      points.setData(corners, 3);
      polyData.setPoints(points);
      var sequence = new Uint32Array(indices.length);
      for (var index = 0; index < sequence.length; index++) sequence[index] = index;
      (size === 3 ? polyData.getPolys() : polyData.getLines()).setData(cellArray(sequence, size));
      polyData.modified();
    });
    part.ownCorners = true;
  }
  /* a part's faces and lines on the geometry's points again */
  /** @param {MeshEntry} entry @param {MeshPart} part */
  function shareCorners(entry, part) {
    if (!part.ownCorners) return;
    [[part.faces, part.triangles, 3], [part.lines, part.segments, 2]].forEach(function (item) {
      var actor = item[0];
      if (actor === null) return;
      var size = /** @type {number} */ (item[2]);
      var polyData = actor.getMapper().getInputData();
      polyData.setPoints(entry.points);
      (size === 3 ? polyData.getPolys() : polyData.getLines()).setData(
        cellArray(/** @type {Uint32Array} */ (item[1]), size)
      );
      polyData.modified();
    });
    part.ownCorners = false;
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
  /* the field's colors from 0 to 1, and the grey of no value; null while the field shown is
     not drawn: none, or its positions or the surfaces could not be fetched */
  /** @param {MeshEntry} entry @param {boolean} isDark */
  function fieldTable(entry, isDark) {
    var field = entry.drawn.field;
    if (field === null || entry.field === null || entry.field.version !== field.version ||
        entry.version !== entry.drawn.version) return null;
    var table = vtk.Common.Core.vtkLookupTable.newInstance();
    // before the table, which sets the special colors from it
    table.setNanColor.apply(table, rgb(field.nan_colors[isDark ? 1 : 0]).concat([1]));
    // many texels a color: a GPU rounds a place to about 1/256 of a texel, which would move a
    // value from the edge of a band into the band below
    var repeats = Math.floor(MAX_TEXELS / field.table.length);
    /** @type {number[][]} */
    var colors = [];
    field.table.forEach(function (color) {
      var bytes = rgb(color).map(function (value) { return Math.round(value * 255); }).concat([255]);
      for (var copy = 0; copy < repeats; copy++) colors.push(bytes);
    });
    table.setTable(colors);
    // vtk.js centers the first and the last texels on the ends of the range. From the middle of
    // the first one to the middle of the last one, each color covers its own part of the scale:
    // the edges of bands are where the legend says
    var half = 0.5 / colors.length;
    table.setMappingRange(half, 1 - half);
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
      shareCorners(entry, part);
      actors.forEach(function (actor) {
        if (actor !== null) actor.getMapper().setScalarVisibility(false);
      });
      return;
    }
    var positions = entry.field.positions;
    var on = /** @type {MeshFieldSpec} */ (entry.drawn.field).on;
    if (on === "points") {
      shareCorners(entry, part);
      setScalars(part.faces.getMapper(), table, positions, true);
      if (part.lines !== null) setScalars(part.lines.getMapper(), table, positions, true);
      return;
    }
    // per cell, one per triangle and segment; per corner, 3 per triangle and 2 per segment:
    // each part's triangles, then its segments, part after part
    var perTriangle = on === "corners" ? 3 : 1;
    var perSegment = on === "corners" ? 2 : 1;
    var counts = /** @type {MeshCounts[]} */ (entry.counts);
    var start = 0;
    for (var before = 0; before < index; before++) {
      var other = /** @type {MeshCounts} */ (counts[before]);
      start += other[0] * perTriangle + other[2] * perSegment;
    }
    var own = /** @type {MeshCounts} */ (counts[index]);
    var middle = start + own[0] * perTriangle;
    if (on === "corners") setOwnCorners(part, entry.points.getData());
    else shareCorners(entry, part);
    var onPoints = on === "corners";
    setScalars(part.faces.getMapper(), table, positions.subarray(start, middle), onPoints);
    if (part.lines !== null) {
      setScalars(part.lines.getMapper(), table,
        positions.subarray(middle, middle + own[2] * perSegment), onPoints);
    }
  }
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
    var width = entry.container.clientWidth;
    var height = entry.container.clientHeight;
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
  /** @param {MeshEntry} entry @param {MeshCameraSpec} camera */
  function setCamera(entry, camera) {
    var vtkCamera = entry.renderer.getActiveCamera();
    vtkCamera.setViewAngle(entry.drawn.view_angle);
    vtkCamera.setFocalPoint.apply(vtkCamera, camera.focal_point);
    vtkCamera.setPosition.apply(vtkCamera, camera.position);
    vtkCamera.setViewUp.apply(vtkCamera, camera.view_up);
    entry.renderer.resetCameraClippingRange();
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
    var vtkCamera = entry.renderer.getActiveCamera();
    /** @type {MeshCameraSpec} */
    var camera = {
      position: vtkCamera.getPosition(),
      focal_point: vtkCamera.getFocalPoint(),
      view_up: vtkCamera.getViewUp()
    };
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
  /** @param {MeshVector} a @param {MeshVector} b @returns {number} */
  function dot(a, b) { return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]; }
  /* `from` moved by `share` of `way` */
  /** @param {MeshVector} from @param {number} share @param {MeshVector} way
      @returns {MeshVector} */
  function along(from, share, way) {
    return [from[0] + share * way[0], from[1] + share * way[1], from[2] + share * way[2]];
  }
  /* the line from the camera through `x` and `y`, in the page's pixels from the corner of the
     canvas */
  /** @param {MeshEntry} entry @param {number} x @param {number} y @returns {MeshRay} */
  function rayAt(entry, x, y) {
    var vtkCamera = entry.renderer.getActiveCamera();
    /** @type {MeshVector} */
    var from = vtkCamera.getPosition();
    var sight = /** @type {MeshVector} */ (unit(along(vtkCamera.getFocalPoint(), -1, from)));
    var right = /** @type {MeshVector} */ (unit(cross(sight, vtkCamera.getViewUp())));
    var up = /** @type {MeshVector} */ (cross(right, sight));
    var height = entry.container.clientHeight;
    var pixel = 2 * Math.tan(vtkCamera.getViewAngle() * Math.PI / 360) / height;
    var across = (x - entry.container.clientWidth / 2) * pixel;
    var upward = (height / 2 - y) * pixel;
    return {
      from: from, sight: sight, right: right, up: up, pixel: pixel,
      near: vtkCamera.getClippingRange()[0],
      toward: along(along(sight, across, right), upward, up)
    };
  }
  /* the nearest of `triangles` that the ray crosses, from either side; null: none. Each one in
     turn (Moller and Trumbore): 5 ms for 420,000, once per click or rest of the mouse, and no
     index to keep */
  /**
   * @param {any} points a Float32Array @param {any} triangles a Uint32Array: without its type,
   *   which would ask for a check at each of their numbers
   * @param {MeshRay} ray @returns {{index: number, depth: number} | null}
   */
  function nearestTriangle(points, triangles, ray) {
    var ox = ray.from[0], oy = ray.from[1], oz = ray.from[2];
    var dx = ray.toward[0], dy = ray.toward[1], dz = ray.toward[2];
    var nearest = -1;
    var best = Infinity;
    for (var at = 0; at < triangles.length; at += 3) {
      var a = triangles[at] * 3, b = triangles[at + 1] * 3, c = triangles[at + 2] * 3;
      var ax = points[a], ay = points[a + 1], az = points[a + 2];
      var ux = points[b] - ax, uy = points[b + 1] - ay, uz = points[b + 2] - az;
      var vx = points[c] - ax, vy = points[c + 1] - ay, vz = points[c + 2] - az;
      var px = dy * vz - dz * vy, py = dz * vx - dx * vz, pz = dx * vy - dy * vx;
      var area = ux * px + uy * py + uz * pz;
      if (area === 0) continue; // seen from its side
      var tx = ox - ax, ty = oy - ay, tz = oz - az;
      var u = (tx * px + ty * py + tz * pz) / area;
      if (!(u >= 0 && u <= 1)) continue; // also a point that is not a number
      var qx = ty * uz - tz * uy, qy = tz * ux - tx * uz, qz = tx * uy - ty * ux;
      var v = (dx * qx + dy * qy + dz * qz) / area;
      if (!(v >= 0 && u + v <= 1)) continue;
      var depth = (vx * qx + vy * qy + vz * qz) / area;
      if (depth >= ray.near && depth < best) {
        best = depth;
        nearest = at / 3;
      }
    }
    return nearest === -1 ? null : {index: nearest, depth: best};
  }
  /* the segment nearest to the pointer on the screen, at most `LINE_REACH` pixels from it and
     not behind the depth `farthest`, with the way from the camera to its place; null: none */
  /**
   * @param {any} points a Float32Array @param {any} segments a Uint32Array
   * @param {MeshRay} ray @param {number} farthest
   * @returns {{index: number, depth: number, distance: number, toward: MeshVector} | null}
   */
  function nearestSegment(points, segments, ray, farthest) {
    /* how far an end stands from the pointer, to the right and up, at its depth, and this depth */
    /** @param {number} point @returns {MeshVector} */
    function seen(point) {
      var away = along(pointAt(points, point), -1, ray.from);
      var depth = dot(away, ray.sight);
      var gap = along(away, -depth, ray.toward);
      return [dot(gap, ray.right), dot(gap, ray.up), depth];
    }
    var nearest = null;
    for (var at = 0; at < segments.length; at += 2) {
      var a = seen(segments[at]), b = seen(segments[at + 1]);
      if (a[2] > b[2]) {
        var farther = a;
        a = b;
        b = farther;
      }
      if (!(b[2] >= ray.near)) continue; // behind the camera, or not a number
      // the part in front of it
      if (a[2] < ray.near) a = along(a, (ray.near - a[2]) / (b[2] - a[2]), along(b, -1, a));
      // on the screen, in pixels from the pointer
      var ax = a[0] / a[2] / ray.pixel, ay = a[1] / a[2] / ray.pixel;
      var ex = b[0] / b[2] / ray.pixel - ax, ey = b[1] / b[2] / ray.pixel - ay;
      var length = ex * ex + ey * ey;
      var share = length > 0 ? Math.min(1, Math.max(0, -(ax * ex + ay * ey) / length)) : 0;
      var x = ax + share * ex, y = ay + share * ey;
      var distance = Math.hypot(x, y);
      if (!(distance <= LINE_REACH)) continue;
      var depth = 1 / ((1 - share) / a[2] + share / b[2]);
      if (depth <= farthest && (nearest === null || distance < nearest.distance)) {
        nearest = {
          index: at / 2, depth: depth, distance: distance,
          toward: along(along(ray.toward, x * ray.pixel, ray.right), y * ray.pixel, ray.up)
        };
      }
    }
    return nearest;
  }
  /** @param {any} points a Float32Array @param {number} point @returns {MeshVector} */
  function pointAt(points, point) {
    return [points[point * 3], points[point * 3 + 1], points[point * 3 + 2]];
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
    if (entry.version === null || entry.version !== entry.drawn.version || isLost(entry)) {
      return null; // no image, or not the JSON's
    }
    var box = entry.container.getBoundingClientRect();
    var ray = rayAt(entry, clientX - box.left, clientY - box.top);
    return nearestHit(entry, ray, true) || nearestHit(entry, ray, false);
  }
  /* the nearest face of `shown`, some parts with their place and look; at the depth Infinity:
     none. The other cells come last: a group's face wins at the same depth, as it is drawn */
  /**
   * @param {any} points a Float32Array
   * @param {{part: MeshPart, index: number, look: MeshPartSpec}[]} shown @param {MeshRay} ray
   */
  function nearestFace(points, shown, ray) {
    var found = {part: -1, face: -1, depth: Infinity, toward: ray.toward};
    shown.forEach(function (item) {
      var face = nearestTriangle(points, item.part.triangles, ray);
      if (face === null ||
          face.depth > found.depth * (item.look.group ? 1 : 1 - SAME_DEPTH)) return;
      found = {part: item.index, face: face.index, depth: face.depth, toward: ray.toward};
    });
    return found;
  }
  /* the nearest hit among the opaque parts, or among the see-through ones */
  /** @param {MeshEntry} entry @param {MeshRay} ray @param {boolean} isOpaque
      @returns {MeshHit | null} */
  function nearestHit(entry, ray, isOpaque) {
    /** @type {Float32Array} where the deformation moved them */
    var points = entry.points.getData();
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
      var near = nearestSegment(points, item.part.segments, ray, farthest);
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
  /* the pointer is at another place, or the image changed under it: no text, until it has rested
     there. Null: off the mesh, or holding it, where nothing is searched */
  /** @param {MeshEntry} entry @param {MeshPlace | null} place */
  function rest(entry, place) {
    var hover = entry.hover;
    clearTimeout(hover.timer);
    // one of the few that the browser sends at once: a click must not wait for it
    if (hover.request !== null) hover.request.abort();
    hover.request = null;
    hover.place = place;
    hover.element.hidden = true;
    if (place !== null) {
      hover.timer = setTimeout(function () { tell(entry, place); }, REST_DELAY);
    }
  }
  /* the image, or what the text says of it, changed: the text comes again */
  /** @param {MeshEntry} entry */
  function restAgain(entry) {
    if (entry.hover.place !== null) rest(entry, Object.assign({}, entry.hover.place));
  }
  /* where the pointer is on the mesh, in the container's pixels; null off it, or on its axes */
  /** @param {MeshEntry} entry @param {PointerEvent} event @returns {MeshPlace | null} */
  function placeOf(entry, event) {
    var over = document.elementFromPoint(event.clientX, event.clientY);
    if (!entry.container.contains(over) ||
        entry.axes !== null && entry.axes.svg.contains(over)) return null;
    var box = entry.container.getBoundingClientRect();
    return {
      x: event.clientX - box.left, y: event.clientY - box.top,
      isAimed: event.pointerType === "touch"
    };
  }
  /* asks for the text of `place`, whose values the server has with all their digits, and shows
     it. `rest` cancels the request once the pointer left, or the image changed: its answer never
     shows. An empty one (204) is for an image that the view no longer shows */
  /** @param {MeshEntry} entry @param {MeshPlace} place */
  function tell(entry, place) {
    var box = entry.container.getBoundingClientRect();
    var hit = hitAt(entry, box.left + place.x, box.top + place.y);
    if (hit === null) return;
    var query = new URLSearchParams();
    Object.entries(namedHit(entry, hit)).forEach(function (item) {
      query.set(item[0], String(item[1]));
    });
    query.set("field", entry.field === null ? "" : entry.field.version);
    var request = entry.hover.request = new AbortController();
    window.ComposeUI.fetch(
      "/_composeui/widget/" + entry.id + "/mesh-text?" + query, request.signal
    )
      .then(function (response) { return response.ok ? response.text() : ""; })
      .then(function (text) {
        // read whole just before the cancel, which then comes too late to stop it
        if (text === "" || request.signal.aborted) return;
        var element = entry.hover.element;
        element.hidden = false;
        element.textContent = text;
        element.style.left = beside(place.x, element.offsetWidth, entry.container.clientWidth);
        element.style.top = beside(place.y, element.offsetHeight, entry.container.clientHeight);
      }, function () {}); // no server, or canceled: no text
  }
  /* where the text of this size starts, past the pointer, or before it at the far edge */
  /** @param {number} at @param {number} size @param {number} room @returns {string} */
  function beside(at, size, room) {
    var past = at + HOVER_GAP;
    return Math.max(0, past + size > room ? at - HOVER_GAP - size : past) + "px";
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
  /* the axes in the top right corner (`orientation_axes`): SVG over the canvas, drawn again
     at each change of the camera. A dot per end of an axis, the plus ones lettered, nearer
     ones over farther ones. A click on a dot looks along it from the same distance, +z up, or
     +y up along z, as on Qt: a move of the user's. The image that the view saves draws the
     canvas alone: no axes in it */
  /** @param {MeshEntry} entry @param {boolean} shown */
  function showAxes(entry, shown) {
    if (!shown) {
      if (entry.axes !== null) {
        // the turn of a drag stays the user's: posted, not taken back by the next swap
        if (entry.axes.endDrag !== null) entry.axes.endDrag();
        entry.axes.subscription.unsubscribe();
        entry.axes.svg.remove();
      }
      entry.axes = null;
      return;
    }
    if (entry.axes !== null) return;
    var svg = svgElement("svg", {
      width: AXES_SIZE, height: AXES_SIZE, "aria-hidden": "true",
      style: "position: absolute; top: 4px; right: 4px; overflow: visible"
    });
    /** @type {SVGElement[]} */
    var lines = [];
    /** @type {SVGElement[]} */
    var dots = [];
    entry.spec.axis_colors.forEach(function (color, axis) {
      lines.push(svg.appendChild(svgElement("line", {
        x1: AXES_SIZE / 2, y1: AXES_SIZE / 2, stroke: color, "stroke-width": 2
      })));
      [1, -1].forEach(function (sign) {
        var dot = svgElement("g", {"data-axis": axis, "data-sign": sign, style: "cursor: pointer"});
        dot.appendChild(svgElement("circle", sign > 0 ? {r: 9, fill: color} : {
          r: 6.5, fill: color, "fill-opacity": 0.35, stroke: color, "stroke-opacity": 0.7
        }));
        if (sign > 0) {
          var letter = dot.appendChild(svgElement("text", {
            "text-anchor": "middle", "dominant-baseline": "central", fill: "#000",
            "font-size": 11, "font-weight": "bold", "font-family": "system-ui, sans-serif"
          }));
          letter.textContent = "XYZ".charAt(axis);
        }
        dots.push(svg.appendChild(dot));
      });
    });
    svg.addEventListener("pointerdown", function (event) {
      if (event.button !== 0) return; // the middle button pans on the canvas
      // the axes' own drag, not vtk.js's, which takes the pointer on the canvas around
      event.stopPropagation();
      event.preventDefault();
      dragAxes(entry, svg, event);
    });
    entry.container.appendChild(svg);
    var vtkCamera = entry.renderer.getActiveCamera();
    entry.axes = {
      svg: svg,
      subscription: vtkCamera.onModified(function () { drawAxes(entry, lines, dots); }),
      endDrag: null
    };
    drawAxes(entry, lines, dots);
  }
  /**
   * @param {string} name
   * @param {Record<string, string | number>} attributes
   * @returns {SVGElement}
   */
  function svgElement(name, attributes) {
    var element = document.createElementNS("http://www.w3.org/2000/svg", name);
    Object.keys(attributes).forEach(function (key) {
      element.setAttribute(key, String(attributes[key]));
    });
    return element;
  }
  /* each end of an axis where the camera sees it: right and up on the screen, and towards
     the viewer for the order of the dots */
  /** @param {MeshEntry} entry @param {SVGElement[]} lines @param {SVGElement[]} dots */
  function drawAxes(entry, lines, dots) {
    var vtkCamera = entry.renderer.getActiveCamera();
    var position = vtkCamera.getPosition();
    var focalPoint = vtkCamera.getFocalPoint();
    var toViewer = unit([0, 1, 2].map(function (index) {
      return position[index] - focalPoint[index];
    }));
    var right = unit(cross(vtkCamera.getViewUp(), toViewer));
    var up = cross(toViewer, right);
    var center = AXES_SIZE / 2;
    var radius = AXES_SIZE / 2 - 12;
    var ends = dots.map(function (dot) {
      var axis = Number(dot.getAttribute("data-axis"));
      var sign = Number(dot.getAttribute("data-sign"));
      var x = center + radius * sign * /** @type {number} */ (right[axis]);
      var y = center - radius * sign * /** @type {number} */ (up[axis]);
      dot.setAttribute("transform", "translate(" + x + " " + y + ")");
      if (sign > 0) {
        var line = /** @type {SVGElement} */ (lines[axis]);
        line.setAttribute("x2", String(x));
        line.setAttribute("y2", String(y));
      }
      return {dot: dot, depth: sign * /** @type {number} */ (toViewer[axis])};
    });
    // the farther first: the nearer cover them
    ends.sort(function (a, b) { return a.depth - b.depth; });
    var svg = /** @type {SVGElement} */ (/** @type {SVGElement} */ (dots[0]).parentNode);
    ends.forEach(function (end) { svg.appendChild(end.dot); });
  }
  /** @param {number[]} vector @returns {number[]} */
  function unit(vector) {
    var length = Math.hypot.apply(null, vector) || 1;
    return vector.map(function (value) { return value / length; });
  }
  /** @param {number[]} a @param {number[]} b @returns {number[]} */
  function cross(a, b) {
    var a0 = /** @type {number} */ (a[0]), a1 = /** @type {number} */ (a[1]);
    var a2 = /** @type {number} */ (a[2]), b0 = /** @type {number} */ (b[0]);
    var b1 = /** @type {number} */ (b[1]), b2 = /** @type {number} */ (b[2]);
    return [a1 * b2 - a2 * b1, a2 * b0 - a0 * b2, a0 * b1 - a1 * b0];
  }
  /* a press on the axes: a drag turns the camera, as the arrow keys do, and a click on a dot
     without a drag looks from it. Either is a move of the user's, posted once it ends */
  /** @param {MeshEntry} entry @param {SVGElement} svg @param {PointerEvent} press */
  function dragAxes(entry, svg, press) {
    var dot = /** @type {Element} */ (press.target).closest("[data-axis]");
    var last = [press.clientX, press.clientY];
    var isDragging = false;
    svg.setPointerCapture(press.pointerId);
    /** @param {PointerEvent} event */
    function move(event) {
      var dx = event.clientX - /** @type {number} */ (last[0]);
      var dy = event.clientY - /** @type {number} */ (last[1]);
      // a hand's tremble in a click is not a drag
      if (!isDragging) {
        if (Math.hypot(dx, dy) < DRAG_DISTANCE) return;
        isDragging = true;
        startHold(entry, press);
      }
      entry.isCameraDue = false;
      last = [event.clientX, event.clientY];
      var vtkCamera = entry.renderer.getActiveCamera();
      vtkCamera.azimuth(-dx * AXES_TURN);
      vtkCamera.elevation(dy * AXES_TURN);
      vtkCamera.orthogonalizeViewUp();
      entry.renderer.resetCameraClippingRange();
      draw(entry);
    }
    var hasEnded = false;
    /* a release, the pointer lost (canceled), or the axes hidden. The loss also follows a
       release, and the browser sends none for the hidden axes' SVG: the drag ends once */
    /** @param {boolean} isRelease */
    function end(isRelease) {
      if (hasEnded) return;
      hasEnded = true;
      svg.removeEventListener("pointermove", move);
      if (entry.axes !== null && entry.axes.endDrag === endDrag) entry.axes.endDrag = null;
      if (isDragging) cameraMoved(entry);
      else if (isRelease && dot !== null) {
        lookAlong(entry, Number(dot.getAttribute("data-axis")),
          Number(dot.getAttribute("data-sign")));
      }
    }
    function endDrag() { end(false); }
    /** @type {NonNullable<MeshEntry["axes"]>} */ (entry.axes).endDrag = endDrag;
    svg.addEventListener("pointermove", move);
    svg.addEventListener("pointerup", function () { end(true); }, {once: true});
    svg.addEventListener("lostpointercapture", endDrag, {once: true});
  }
  /* the camera on the side of `sign` of `axis` (0 to 2), as far from what it looks at */
  /** @param {MeshEntry} entry @param {number} axis @param {number} sign */
  function lookAlong(entry, axis, sign) {
    var vtkCamera = entry.renderer.getActiveCamera();
    var focalPoint = vtkCamera.getFocalPoint();
    var position = vtkCamera.getPosition();
    var distance = Math.hypot(position[0] - focalPoint[0], position[1] - focalPoint[1],
      position[2] - focalPoint[2]);
    vtkCamera.setPosition.apply(vtkCamera, focalPoint.map(
      /** @param {number} value @param {number} index */
      function (value, index) { return index === axis ? value + sign * distance : value; }
    ));
    vtkCamera.setViewUp.apply(vtkCamera, axis === 2 ? [0, 1, 0] : [0, 0, 1]);
    entry.renderer.resetCameraClippingRange();
    draw(entry);
    cameraMoved(entry);
  }
  /* a new element of the widget, or the first: the canvas goes into it, and it takes keys */
  /** @param {MeshEntry} entry @param {HTMLElement} element */
  function adopt(entry, element) {
    entry.element = element;
    element.appendChild(entry.container);
    entry.ownLegend = /** @type {HTMLElement} */ (element.closest("figure"))
      .querySelector("[data-mesh-legend]");
    element.addEventListener("blur", function () {
      // once a swap under way, which takes the focus too, has given the entry its new element
      setTimeout(function () {
        var place = entry.hover.place;
        if (place !== null && place.isAimed && entry.element === element) rest(entry, null);
      });
    });
    element.addEventListener("keydown", function (event) {
      if (!entry.spec.enabled) return;
      if (event.key === "Enter") {
        event.preventDefault();
        // nothing is searched during a drag, of the mesh or of its axes
        if (entry.held.size > 0 || entry.axes !== null && entry.axes.endDrag !== null) return;
        var box = entry.container.getBoundingClientRect();
        click(entry, box.left + box.width / 2, box.top + box.height / 2);
        rest(entry, {x: box.width / 2, y: box.height / 2, isAimed: true});
        return;
      }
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
      draw(entry);
      cameraMoved(entry);
    });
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
    // the user's moves off while disabled; the keys check the spec
    entry.container.style.pointerEvents = spec.enabled ? "" : "none";
    if (!spec.enabled) {
      // the user's drag ends here, on the axes or the mesh, and its camera is not posted, even
      // when the view is enabled again before the post
      if (entry.axes !== null && entry.axes.endDrag !== null) entry.axes.endDrag();
      entry.held.forEach(function (_press, pointer) { endHold(entry, pointer); });
      rest(entry, null);
      clearTimeout(entry.timer);
      entry.isMoving = false;
      // after a turn of the wheel, vtk.js tells the move 0.2 s later: the camera shown is not
      // the one kept here, and `showCamera` sets the server's in any case
      entry.camera = [];
    }
    // the answer to the last move: its camera is the one that the app made of it
    if (spec.move === entry.moves) entry.isMoving = false;
    // a camera that code set; not the user's own, which comes back in each swap. While the
    // user's move is not posted yet, the server's camera is older: the move wins, and its
    // post sets the server's. A disabled view drops the post: the server's camera wins.
    // A fit is the camera that it gives at the canvas's width; a drag in progress keeps the
    // user's camera too, which its end posts. `show` sets it, with the image that it is for.
    var isMoving = (entry.isMoving || entry.isDragging && spec.fit !== null) && spec.enabled;
    entry.isCameraDue = entry.camera === null || !isMoving;
    if (entry.camera === null) showCamera(entry); // the first: a move before the image starts there
    showAxes(entry, spec.axes);
    loadValues(entry);
    show(entry);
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
    var interactor = view.getInteractor();
    var style = interactor.getInteractorStyle();
    // vtk.js's keys would change the view without the server knowing, as on Qt
    style.handleKeyPress = style.handleKeyDown = style.handleKeyUp = function () {};
    /** @type {MeshSpec} */
    var spec = JSON.parse(text);
    /** @type {MeshEntry} */
    var entry = {
      id: id, element: element, container: container, window: view,
      renderer: view.getRenderer(), spec: spec, drawn: spec, text: "", parts: [],
      version: null, camera: null, timer: undefined, moves: spec.move, isMoving: false,
      isDragging: false, isFitted: false, isCameraDue: false, counts: null, field: null,
      colored: null, axes: null, base: null, points: null, moved: null, deformation: null,
      undeformed: null,
      loads: {
        geometry: newLoad("mesh", readGeometry), field: newLoad("mesh-field", readFloats),
        deformation: newLoad("mesh-deformation", readFloats)
      },
      askTimer: undefined, asks: 0, legend: null, ownLegend: null,
      observer: new ResizeObserver(function () {
        restAgain(entry);
        if (container.clientWidth === 0 || container.clientHeight === 0) return;
        // a fitted camera fits the new width; the user's camera stays, also while it moves
        if (entry.isFitted && entry.drawn.fit !== null) setCamera(entry, specCamera(entry));
        sizeCanvas(entry);
        paint(entry);
        // while a gesture lasts, `draw` waits for the next frame, and this one would show the
        // canvas that its new size emptied: drawn now, once
        if (interactor.isAnimating() && !isLost(entry)) {
          interactor.getView().traverseAllPasses();
          interactor.setEnableRender(false);
        }
      }),
      held: new Map(), still: null, scale: 1, isDeleted: false,
      hover: {element: document.createElement("div"), place: null, timer: undefined,
        request: null}
    };
    var hover = entry.hover.element;
    hover.className = "pointer-events-none absolute z-10 w-max max-w-full whitespace-pre-wrap " +
      "rounded-field border border-base-300 bg-base-100 p-2 text-xs shadow";
    hover.setAttribute("role", "status"); // a screen reader says it, after Enter too
    hover.hidden = true;
    container.append(hover);
    // in place of vtk.js's light on the camera, which its first draw made
    var light = vtk.Rendering.Core.vtkLight.newInstance();
    light.setLightTypeToCameraLight();
    light.setPosition.apply(light, entry.spec.light.position);
    light.setFocalPoint(0, 0, 0);
    entry.renderer.removeAllLights();
    entry.renderer.addLight(light);
    style.onStartInteractionEvent(function () {
      if (entry.still === null) startMove(entry);
      else entry.still.isTaken = true; // a press, which may stay in place
    });
    style.onEndInteractionEvent(function () {
      if (entry.still !== null && !entry.isDragging) return; // released in place
      entry.isDragging = false;
      if (entry.spec.enabled) cameraMoved(entry); // else the server's camera shows already
    });
    // on the way down to the canvas: before vtk.js's own handler. The axes start their own hold
    // once dragged (`dragAxes`): a click on a dot draws once
    container.addEventListener("pointerdown", function (event) {
      rest(entry, null);
      var isOnAxes = entry.axes !== null &&
        entry.axes.svg.contains(/** @type {Element} */ (event.target));
      if (isOnAxes && event.button === 0) return;
      var isFirst = entry.held.size === 0 && event.button <= 2;
      startHold(entry, event);
      if (isFirst) entry.still = {press: event, isTaken: false};
    }, true);
    // a finger has no rest: its tap shows the text, at its release
    container.addEventListener("pointermove", function (event) {
      if (event.pointerType === "touch" || event.buttons !== 0) return;
      var place = placeOf(entry, event);
      var last = entry.hover.place;
      if (place !== null && last !== null &&
          Math.hypot(place.x - last.x, place.y - last.y) < DRAG_DISTANCE) return;
      rest(entry, place);
    }, true);
    container.addEventListener("pointerleave", function (event) {
      if (event.pointerType !== "touch") rest(entry, null);
    });
    // before vtk.js too: it turns the mesh at the first pixel, which a hand's tremble in a
    // click makes. Its next move goes from the press on: the mesh doesn't lag behind
    container.addEventListener("pointermove", function (event) {
      if (entry.still === null || event.buttons === 0) return;
      var press = entry.still.press;
      if (event.pointerId !== press.pointerId) return;
      // a second button comes as a move of the first one's pointer
      if (event.buttons === press.buttons && isNear(press, event)) event.stopImmediatePropagation();
      else startMove(entry);
    }, true);
    // a zoom while a button is held: no click any more
    container.addEventListener("wheel", function () {
      if (entry.still !== null) startMove(entry);
    }, {capture: true, passive: true});
    // a release that the page didn't get, such as out of the window: as vtk.js sees it. The page
    // gets each release of a finger
    container.addEventListener("pointermove", function (event) {
      if (event.buttons === 0 && event.pointerType !== "touch") endHold(entry, event.pointerId);
    });
    // a click gives the element the focus, which vtk.js's handling of the pointer keeps away
    container.addEventListener("pointerdown", function () {
      entry.element.focus({preventScroll: true});
    });
    // drawn once per change, not at each frame of a gesture (see `draw`)
    entry.renderer.getActiveCamera().onModified(function () {
      letDraw(entry);
      restAgain(entry);
    });
    interactor.onRenderEvent(function () { interactor.setEnableRender(false); });
    /* the browser takes a WebGL context back, such as while the computer sleeps, then gives it
       back empty: vtk.js would draw with what it no longer holds. The surfaces, the shaders and
       the settings are sent again, with the camera, the field and the points as they are */
    var canvas = /** @type {HTMLCanvasElement} */ (container.querySelector("canvas"));
    // no draw let through just before the loss: neither a gesture's next frame, which can come
    // before the event, nor its release, which vtk.js draws without `onAnimation`
    interactor.onAnimation(function () { if (isLost(entry)) interactor.setEnableRender(false); });
    canvas.addEventListener("webglcontextlost", function () {
      if (entry.isDeleted) return;
      interactor.setEnableRender(false);
      restAgain(entry);
    });
    canvas.addEventListener("webglcontextrestored", function () {
      if (entry.isDeleted) {
        loseContext(canvas); // `remove` could not, without a context
        return;
      }
      var glWindow = interactor.getView();
      entry.parts.reduce(function (actors, part) {
        return actors.concat([part.faces, part.edges, part.lines]);
      }, entry.undeformed === null ? [] : entry.undeformed.actors).forEach(function (actor) {
        // vtk.js sends a surface again for new data only, unless its own node lets go of it
        var node = actor === null ? null : glWindow.getViewNodeFor(actor.getMapper());
        if (node) node.releaseGraphicsResources(glWindow);
      });
      glWindow.releaseGraphicsResources();
      glWindow.setInitialized(false); // the context's settings: vtk.js sets them once
      draw(entry);
      restAgain(entry);
    });
    adopt(entry, element);
    entry.legend = entry.ownLegend; // from the start: no image that it could contradict
    sizeCanvas(entry);
    paint(entry); // the background alone
    entry.observer.observe(container);
    applySpec(entry, text);
    return entry;
  }
  /** @param {MeshEntry} entry */
  function remove(entry) {
    entry.isDeleted = true;
    loadsOf(entry).forEach(function (load) { load.request = null; });
    // before the timer's clear: a drag of the axes that it ends starts a post's timer
    showAxes(entry, false);
    rest(entry, null);
    clearTimeout(entry.timer);
    clearTimeout(entry.askTimer);
    entry.askTimer = undefined;
    entry.observer.disconnect();
    var canvas = entry.container.querySelector("canvas");
    removeParts(entry);
    var interactor = entry.window.getInteractor();
    interactor.setEnableRender(false);
    entry.window.delete();
    // a gesture that lasts gets no release any more: vtk.js would ask for a frame after the other,
    // and keep the mesh, for the life of the page. The delete alone leaves the frame already
    // asked for after the wheel, which would call the deleted interactor
    cancelAnimationFrame(interactor.get("animationRequest").animationRequest);
    interactor.delete();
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
  /* the view's image: the canvas drawn again at `IMAGE_SCALE` times its size, or more to smooth
     it without a graphics card, in the light theme whatever the page's (a figure for a document),
     under the title and over the field's legend. vtk.js draws it in the click's task, and the
     page again before the browser shows a frame: in the same task, or at the next frame while a
     gesture lasts. */
  /** @param {MeshEntry} entry */
  function saveImage(entry) {
    if (isLost(entry)) return; // no graphics to draw it with
    var image = entry.drawn.image; // the image drawn now, whatever comes before the file
    var name = imageName(image.title);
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
    // the canvas has a pixel per device pixel, times the entry's scale: twice the page's pixels
    // on a HiDPI screen. Its size first: the device's pixels may have changed since.
    // The image has `IMAGE_SCALE` per page's pixel whatever the screen, as on Qt: its texts
    // and its edges, drawn on the capture's canvas, are sized in them. Without a graphics card,
    // the capture is larger: `composeImage` shrinks it, which smooths it
    sizeCanvas(entry);
    var smoothing = restScale(
      entry.container.clientWidth * IMAGE_SCALE, entry.container.clientHeight * IMAGE_SCALE,
      REST_PIXELS
    );
    var scale = IMAGE_SCALE * smoothing / (window.devicePixelRatio * entry.scale);
    paint(entry, {background: background, lineScale: IMAGE_SCALE * smoothing});
    /** @type {Promise<string>} */
    var captured = renderWindow.captureImages("image/png", {scale: scale})[0];
    // now: vtk.js would draw on its own later, and a repaint before then (a swap, a field
    // loaded, the theme) would give the page's colors. The draw captures at once, and the
    // page's colors come back in the promise's callback, before any other event. The view's own
    // draw, not `draw`, which waits for the next frame while a gesture lasts.
    entry.window.getInteractor().getView().traverseAllPasses();
    captured.then(function (url) {
      paint(entry);
      var picture = new Image();
      picture.onload = function () {
        var canvas = composeImage(picture, smoothing, image, background, ink);
        canvas.toBlob(function (blob) {
          window.ComposeUI.saveFile(/** @type {Blob} */ (blob), name);
        });
      };
      picture.src = url;
    });
  }
  /**
   * @param {HTMLImageElement} picture @param {number} smoothing how many of its pixels, across,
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
  // on the page, after the handlers of the canvas and the axes, which may miss it
  ["pointerup", "pointercancel"].forEach(function (name) {
    document.addEventListener(name, function (event) {
      var release = /** @type {PointerEvent} */ (event);
      meshes.forEach(function (entry) {
        var press = entry.still === null ? null : entry.still.press;
        var isClick = name === "pointerup" && press !== null && press.button === 0 &&
          press.pointerId === release.pointerId && isNear(press, release);
        var wasHeld = entry.held.has(release.pointerId);
        endHold(entry, release.pointerId);
        if (isClick) click(entry, release.clientX, release.clientY);
        // the mouse rests again, where its click or its drag ended
        if (isClick || wasHeld && release.pointerType !== "touch") {
          rest(entry, placeOf(entry, release));
        }
      });
    });
  });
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
