/* a 3D scene in a canvas, which `meshes.js` or a package's script fills: three.js draws it,
   and this script alone calls three.js. A scene holds faces, lines and dots over shared points,
   one camera, one lamp that
   turns with it, the user's gestures and keys, the axes in the corner, the text at the mouse
   and the image that the user saves. It knows neither the server nor what the faces mean: it
   tells its owner through `SceneEvents`.

   three.js draws only when asked: once per change, and once per frame during a gesture.

   A browser keeps about 16 WebGL contexts: `remove` frees the scene's at once. */
(function () {
  /* what an arrow key turns, in degrees, and what + and - zoom by */
  var ROTATE_STEP = 10;
  var ZOOM_STEP = 1.25;
  /* what a drag across the whole canvas turns, in degrees, and what a turn of the wheel zooms
     by, or a drag with Shift and Ctrl over a twentieth of the height */
  var DRAG_TURN = 200;
  var WHEEL_ZOOM = Math.exp(0.1);
  var DRAG_ZOOM = 1.1;
  /* how long the wheel rests before its next turn counts as another one's first, in ms */
  var WHEEL_REST = 200;
  /* how far two fingers go before they zoom, turn or pan, in pixels, or as a share of the
     canvas's diagonal: the first of the three that they do, until one leaves */
  var FINGERS_DISTANCE = 15;
  var FINGERS_SHARE = 0.01;
  /* the width and height of the axes in the corner, in the page's pixels */
  var AXES_SIZE = 96;
  /* what a drag on the axes turns, in degrees per pixel, and how far the pointer goes before
     a press, on the axes or the scene, is a drag, in pixels: `MESH_DRAG_DISTANCE` on Qt */
  var AXES_TURN = 2;
  var DRAG_DISTANCE = 3;
  /* how long the pointer rests before the text of the place shows, in ms, and how far from the
     pointer the text is, in pixels: `MESH_REST_DELAY` and `MESH_HOVER_GAP` on Qt */
  var REST_DELAY = 150;
  var HOVER_GAP = 12;
  /* how much farther than its place the faces are drawn, in the units of WebGL's polygon offset:
     the lines on them then win. Half a line's width is added: its pixels stand that far from it.
     The faces that others lie on go farther still */
  var FACE_OFFSET = 1;
  var UNDER_OFFSET = 2;
  /* how near to the vertical a camera looks straight down or up, in degrees */
  var STEEP = 0.1;
  /* past this cosine, two ways are the same */
  var ALONG = 0.99999;
  /* what is up in the views along an axis, unless the scene has a vertical of its own */
  /** @type {SceneVertical} */
  var Z_UP = {up: [0, 0, 1], back: [0, 1, 0]};
  /* the nearest depth drawn, as a share of the farthest: with less, the depths of a graphics
     card no longer tell two faces apart */
  var NEAREST = 1e-3;
  /* the renderers that draw with the processor, by their names: Chromium's SwiftShader, Mesa's
     llvmpipe and softpipe, Windows's Basic Render Driver, and Apple's Software Renderer */
  var SOFTWARE = /swiftshader|llvmpipe|softpipe|basic render|software/i;
  /* without a graphics card, how many pixels the scene at rest is drawn with, across a pixel of
     the page or of a saved image: the browser shrinks them, which smooths the edges */
  var REST_PIXELS = 2;
  /* the pixels that such a canvas is enlarged to at most: each takes 8 bytes, and as many again
     in a saved image */
  var MAX_PIXELS = 16e6;
  /* how much farther than needed a fitted camera stands: the edges stay off the canvas's */
  var FIT_MARGIN = 1.05;
  /* the value of no value in a color table, far under any place from 0 to 1 */
  var NO_VALUE = -1e6;
  /* the lightness of a background past which it is light, as on Qt */
  var LIGHT = 128;
  /* how many pixels of a saved image a pixel of the page gives, as on Qt: sharp in a document */
  var IMAGE_SCALE = 2;
  /* the height of a saved image's title, in the page's pixels */
  var IMAGE_TITLE_HEIGHT = 28;
  /** @type {boolean | null} whether the browser draws WebGL, once asked */
  var hasWebGL = null;
  /* whether the processor draws, without a graphics card. A name that the browser hides or
     that `SOFTWARE` doesn't know counts as a card's */
  var isSoftware = false;
  /* how large a canvas the browser draws, in pixels, across and down */
  var maxSize = 0;
  /* the colors are the screen's, as given: no light is computed in another color space */
  THREE.ColorManagement.enabled = false;

  /* the color of a face or a line: its own, or its value's in the table. The table is read at
     whole texels: a place at the edge of a band has the band above's color, as in the legend */
  var COLOR = [
    "uniform vec3 color;",
    "uniform float opacity;",
    "uniform float ambient;",
    "uniform vec3 lamp;",
    "uniform bool isColored;",
    "uniform bool isLit;",
    "uniform sampler2D table;",
    "uniform vec3 noValue;",
    "varying float place;",
    "varying vec3 seen;",
    "vec3 ownColor() {",
    "  if (!isColored) return color;",
    "  if (place < -0.001) return noValue;",
    "  int count = textureSize(table, 0).x;",
    "  int texel = int(floor(clamp(place, 0.0, 1.0) * float(count) + 1e-4));",
    "  return texelFetch(table, ivec2(min(texel, count - 1), 0), 0).rgb;",
    "}",
    "vec4 lit(vec3 side) {",
    "  float light = isLit ? ambient + (1.0 - ambient) * max(0.0, dot(side, lamp)) : 1.0;",
    "  return vec4(ownColor() * light, opacity);",
    "}"
  ].join("\n");
  var FACE_VERTEX = [
    "attribute float value;",
    "varying float place;",
    "varying vec3 seen;",
    "varying vec3 side;",
    "void main() {",
    "  place = value;",
    "  vec4 at = modelViewMatrix * vec4(position, 1.0);",
    "  seen = at.xyz;",
    "  side = normalMatrix * normal;",
    "  gl_Position = projectionMatrix * at;",
    "}"
  ].join("\n");
  /* faces lit from either side: the slope of the place on the screen gives the side that the
     camera sees. A flat face has this side, and a smooth one that of its points' normals, turned
     to the camera's side of the face */
  var FACE_FRAGMENT = COLOR + [
    "",
    "uniform bool isSmooth;",
    "varying vec3 side;",
    "void main() {",
    "  vec3 flatSide = normalize(cross(dFdx(seen), dFdy(seen)));",
    "  vec3 smoothSide = dot(side, flatSide) < 0.0 ? -side : side;",
    "  bool hasSide = isSmooth && dot(side, side) > 0.0;",
    "  gl_FragColor = lit(hasSide ? normalize(smoothSide) : flatSide);",
    "}"
  ].join("\n");
  /* a disk of `width` pixels that faces the camera, as near as the front of a ball of its size:
     the lines and the faces that leave it toward the camera, up to 45 degrees, don't cut it */
  var DOT_VERTEX = [
    "attribute float value;",
    "uniform vec2 pixel;",
    "uniform float width;",
    "varying float place;",
    "varying vec3 seen;",
    "void main() {",
    "  place = value;",
    "  vec4 at = modelViewMatrix * vec4(position, 1.0);",
    "  seen = at.xyz;",
    "  gl_Position = projectionMatrix * at;",
    "  float radius = 0.5 * width * pixel.y * gl_Position.w / projectionMatrix[1][1];",
    "  vec4 front = projectionMatrix * vec4(at.xy, at.z + radius, 1.0);",
    "  gl_Position.z = max(-1.0, front.z / front.w) * gl_Position.w;", // not before the nearest
    "  gl_PointSize = width;",
    "}"
  ].join("\n");
  var DOT_FRAGMENT = COLOR + [
    "",
    "void main() {",
    "  if (distance(gl_PointCoord, vec2(0.5)) > 0.5) discard;",
    "  gl_FragColor = vec4(ownColor(), opacity);",
    "}"
  ].join("\n");
  /* a browser draws a line one pixel wide whatever is asked. A wider one is drawn several times,
     `width` pixels apart in all, moved across, then up: a line of any slope has its width */
  var LINE_VERTEX = [
    "attribute float value;",
    "attribute vec3 displacement;",
    "uniform vec2 pixel;",
    "uniform float width;",
    "varying float place;",
    "varying vec3 seen;",
    "varying float moved;",
    "void main() {",
    "  place = value;",
    "  moved = displacement == vec3(0.0) ? 0.0 : 1.0;",
    "  vec4 at = modelViewMatrix * vec4(position, 1.0);",
    "  seen = at.xyz;",
    "  gl_Position = projectionMatrix * at;",
    "  int count = int(ceil(width));",
    "  if (count > 1) {",
    "    int middle = (count - 1) / 2;",
    "    float gap = (width - 1.0) / float(count - 1);",
    "    vec2 shift = vec2(float(gl_InstanceID - middle) * gap, 0.0);",
    "    if (gl_InstanceID >= count) {", // once at the middle, which both ways go through
    "      int step = gl_InstanceID - count;",
    "      shift = vec2(0.0, float(step + (step >= middle ? 1 : 0) - middle) * gap);",
    "    }",
    "    gl_Position.xy += shift * pixel * gl_Position.w;",
    "  }",
    "}"
  ].join("\n");
  /* a line's side is the one that looks most at the camera */
  var LINE_FRAGMENT = COLOR + [
    "",
    "uniform bool isMovedOnly;",
    "varying float moved;",
    "void main() {",
    "  if (isMovedOnly && moved == 0.0) discard;",
    "  vec3 way = dFdx(seen);",
    "  if (way.x == 0.0) way = dFdy(seen);",
    "  way = normalize(way);",
    "  gl_FragColor = lit(normalize(cross(vec3(way.y, -way.x, 0.0), way)));",
    "}"
  ].join("\n");

  /** @type {Record<SceneDrawn["kind"], [string, string]>} */
  var SHADERS = {
    faces: [FACE_VERTEX, FACE_FRAGMENT], lines: [LINE_VERTEX, LINE_FRAGMENT],
    dots: [DOT_VERTEX, DOT_FRAGMENT]
  };

  /** @returns {boolean} */
  function isAvailable() {
    if (hasWebGL === null) {
      var canvas = document.createElement("canvas");
      var context = canvas.getContext("webgl2");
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
    var context = canvas.getContext("webgl2");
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
  /* whether a background, from 0 to 255 per channel, is a dark theme's */
  /** @param {number[]} background @returns {boolean} */
  function isDark(background) {
    return (Math.max.apply(null, background) + Math.min.apply(null, background)) / 2 < LIGHT;
  }
  /** the element's background, which the theme sets
   * @param {HTMLElement} element @returns {number[]} */
  function backgroundOf(element) {
    return rgbOf(getComputedStyle(element).backgroundColor);
  }

  /** @param {SceneVector} a @param {SceneVector} b @returns {number} */
  function dot(a, b) { return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]; }
  /** @param {SceneVector} a @param {SceneVector} b @returns {SceneVector} */
  function cross(a, b) {
    return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
  }
  /* `from` moved by `share` of `way` */
  /** @param {SceneVector} from @param {number} share @param {SceneVector} way
      @returns {SceneVector} */
  function along(from, share, way) {
    return [from[0] + share * way[0], from[1] + share * way[1], from[2] + share * way[2]];
  }
  /** @param {SceneVector} vector @returns {SceneVector} */
  function unit(vector) {
    var length = Math.hypot(vector[0], vector[1], vector[2]) || 1;
    return [vector[0] / length, vector[1] / length, vector[2] / length];
  }
  /* `vector` turned around `axis`, of length 1, by `degrees` */
  /** @param {SceneVector} vector @param {SceneVector} axis @param {number} degrees
      @returns {SceneVector} */
  function turned(vector, axis, degrees) {
    var angle = degrees * Math.PI / 180;
    var cosine = Math.cos(angle);
    return along(
      along(along([0, 0, 0], cosine, vector), Math.sin(angle), cross(axis, vector)),
      (1 - cosine) * dot(axis, vector), axis
    );
  }
  /* the camera's sight, right and up, of length 1 and square to each other */
  /** @param {SceneCamera} camera */
  function frameOf(camera) {
    var sight = unit(along(camera.focalPoint, -1, camera.position));
    var right = unit(cross(sight, camera.viewUp));
    return {sight: sight, right: right, up: cross(right, sight)};
  }
  /** @param {SceneCamera} camera @returns {number} */
  function distanceOf(camera) {
    var way = along(camera.position, -1, camera.focalPoint);
    return Math.hypot(way[0], way[1], way[2]);
  }
  /* the camera turned around what it looks at, to its right and up, its up then square to its
     sight */
  /** @param {SceneCamera} camera @param {number} right @param {number} up in degrees
      @returns {SceneCamera} */
  function orbited(camera, right, up) {
    var way = along(camera.position, -1, camera.focalPoint);
    way = turned(way, unit(camera.viewUp), right);
    var moved = {
      position: along(camera.focalPoint, 1, way), focalPoint: camera.focalPoint,
      viewUp: camera.viewUp
    };
    var across = along([0, 0, 0], -1, frameOf(moved).right);
    moved.position = along(camera.focalPoint, 1, turned(way, across, up));
    return squared(moved);
  }
  /** @param {SceneCamera} camera @returns {SceneCamera} */
  function squared(camera) {
    return {
      position: camera.position, focalPoint: camera.focalPoint, viewUp: frameOf(camera).up
    };
  }
  /* the camera turned around its sight */
  /** @param {SceneCamera} camera @param {number} degrees @returns {SceneCamera} */
  function rolled(camera, degrees) {
    return squared({
      position: camera.position, focalPoint: camera.focalPoint,
      viewUp: turned(camera.viewUp, frameOf(camera).sight, degrees)
    });
  }
  /* the camera `zoom` times nearer to what it looks at */
  /** @param {SceneCamera} camera @param {number} zoom @returns {SceneCamera} */
  function neared(camera, zoom) {
    var way = along(camera.position, -1, camera.focalPoint);
    return {
      position: along(camera.focalPoint, 1 / zoom, way), focalPoint: camera.focalPoint,
      viewUp: camera.viewUp
    };
  }
  /* the camera moved with what it looks at, in units of the scene */
  /** @param {SceneCamera} camera @param {number} right @param {number} up
      @returns {SceneCamera} */
  function panned(camera, right, up) {
    var frame = frameOf(camera);
    var way = along(along([0, 0, 0], right, frame.right), up, frame.up);
    return {
      position: along(camera.position, 1, way), focalPoint: along(camera.focalPoint, 1, way),
      viewUp: camera.viewUp
    };
  }
  /* the first of `ups` that isn't along `way`, where it would tell no side */
  /** @param {SceneVector} way @param {SceneVector[]} ups @returns {SceneVector} */
  function upright(way, ups) {
    return ups.find(function (up) {
      return Math.abs(dot(unit(way), unit(up))) < ALONG;
    }) || /** @type {SceneVector} */ (ups[0]);
  }
  /* as `orbited`, around the vertical, which stays upright on the screen: a camera that leans
     stands up first. It stops above and below */
  /** @param {SceneCamera} camera @param {number} right @param {number} upward in degrees
      @param {SceneVertical} vertical @returns {SceneCamera} */
  function orbitedUpright(camera, right, upward, vertical) {
    var up = vertical.up;
    var way = along(camera.position, -1, camera.focalPoint);
    var height = Math.asin(Math.min(1, Math.max(-1, dot(unit(way), up)))) * 180 / Math.PI;
    var standing = {
      position: camera.position, focalPoint: camera.focalPoint,
      // from right above or below, the vertical is a point: the camera's own up tells its right
      viewUp: Math.abs(height) > 90 - STEEP ? upright(way, [camera.viewUp, vertical.back]) : up
    };
    var across = along([0, 0, 0], -1, frameOf(standing).right);
    upward = Math.min(90 - height, Math.max(-90 - height, upward));
    /** @param {SceneVector} vector */
    function moved(vector) { return turned(turned(vector, across, upward), up, right); }
    return {
      position: along(camera.focalPoint, 1, moved(way)), focalPoint: camera.focalPoint,
      viewUp: moved(frameOf(standing).up)
    };
  }
  /* `next`, moved without a turn so that `pivot` shows where `camera` shows it */
  /** @param {SceneCamera} camera @param {SceneCamera} next @param {SceneVector} pivot
      @returns {SceneCamera} */
  function heldAt(camera, next, pivot) {
    var before = frameOf(camera);
    var after = frameOf(next);
    var way = along(pivot, -1, camera.position);
    var position = along(along(along(pivot, -dot(way, before.sight), after.sight),
      -dot(way, before.right), after.right), -dot(way, before.up), after.up);
    return {
      position: position,
      focalPoint: along(next.focalPoint, 1, along(position, -1, next.position)),
      viewUp: next.viewUp
    };
  }
  /* the camera on the side of `sign` of `axis` (0 to 2), as far from what it looks at */
  /** @param {SceneCamera} camera @param {number} axis @param {number} sign
      @param {SceneVertical} vertical @returns {SceneCamera} */
  function seenAlong(camera, axis, sign, vertical) {
    /** @type {SceneVector} */
    var way = [0, 0, 0];
    way[axis] = 1;
    return {
      position: along(camera.focalPoint, sign * distanceOf(camera), way),
      focalPoint: camera.focalPoint,
      viewUp: upright(way, [vertical.up, vertical.back])
    };
  }

  /* the nearest of `triangles` that the ray crosses, from either side; null: none. Each one in
     turn (Moller and Trumbore): 5 to 12 ms for 420,000, once per click or rest of the mouse, and no
     index to keep */
  /**
   * @param {any} points a Float32Array @param {any} triangles a Uint32Array: without its type,
   *   which would ask for a check at each of their numbers
   * @param {SceneRay} ray @returns {{index: number, depth: number} | null}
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
  /* the segment nearest to the pointer on the screen, at most `reach` pixels from it and not
     behind the depth `farthest`, with the way from the camera to its place; null: none */
  /**
   * @param {any} points a Float32Array @param {any} segments a Uint32Array
   * @param {SceneRay} ray @param {number} reach @param {number} farthest
   * @returns {{index: number, depth: number, distance: number, toward: SceneVector} | null}
   */
  function nearestSegment(points, segments, ray, reach, farthest) {
    /* how far an end stands from the pointer, to the right and up, at its depth, and this depth */
    /** @param {number} point @returns {SceneVector} */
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
      if (!(distance <= reach)) continue;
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
  /** @param {any} points a Float32Array @param {number} point @returns {SceneVector} */
  function pointAt(points, point) {
    return [points[point * 3], points[point * 3 + 1], points[point * 3 + 2]];
  }

  /* points that faces and lines share: three.js sends them once to the graphics card */
  /** @param {Float32Array} values x, y and z of each @returns {ScenePoints} */
  function newPoints(values) {
    var attribute = new THREE.BufferAttribute(values, 3);
    /** @type {ScenePoints} */
    var points = {
      values: values, attribute: attribute, box: null,
      set: function (moved) {
        points.values = attribute.array = moved;
        attribute.needsUpdate = true;
        points.box = null;
      }
    };
    return points;
  }
  /* the smallest box of the points, along x, y and z: their lowest place, then their highest */
  /** @param {ScenePoints} points @returns {[SceneVector, SceneVector]} */
  function boxOf(points) {
    if (points.box !== null) return points.box;
    /** @type {SceneVector} */
    var low = [Infinity, Infinity, Infinity];
    /** @type {SceneVector} */
    var high = [-Infinity, -Infinity, -Infinity];
    /** @type {any} without its type, which would ask for a check at each number */
    var values = points.values;
    for (var at = 0; at < values.length; at += 3) {
      for (var axis = 0; axis < 3; axis++) {
        var value = values[at + axis];
        if (value < low[/** @type {0} */ (axis)]) low[axis] = value;
        if (value > high[/** @type {0} */ (axis)]) high[axis] = value;
      }
    }
    return points.box = [low, high];
  }
  /* values that shapes can share: one per point, or one per corner of each triangle or segment */
  /** @param {Float32Array} values @returns {SceneValues} */
  function newValues(values) { return new THREE.BufferAttribute(values, 1); }
  /* the colors of places from 0 to 1, each on an equal part of it, as 0 to 1 per channel */
  /** @param {number[][]} colors @returns {SceneTable} */
  function newTable(colors) {
    var texels = new Uint8Array(colors.length * 4);
    colors.forEach(function (color, index) {
      texels.set(color.map(function (value) { return Math.round(value * 255); }), index * 4);
      texels[index * 4 + 3] = 255;
    });
    var texture = new THREE.DataTexture(texels, colors.length, 1, THREE.RGBAFormat);
    texture.needsUpdate = true;
    return texture;
  }

  /**
   * @param {HTMLElement} element where the scene goes
   * @param {SceneSettings} settings @param {Partial<SceneEvents>} given
   * @returns {Scene3D}
   */
  function create(element, settings, given) {
    /** @type {SceneEvents} */
    var events = Object.assign({
      moveStarted: function () {}, moved: function () {}, clicked: function () {},
      textAt: function () { return null; }, resized: function () {}
    }, given);
    // it also tells whether the processor draws
    if (!isAvailable()) throw new Error("This browser can't draw in 3D");
    var container = document.createElement("div");
    container.style.position = "absolute";
    container.style.inset = "0";
    container.style.touchAction = "none"; // the fingers move the camera, not the page
    container.style.userSelect = "none";
    // a canvas without antialiasing when the processor draws: a frame of a large mesh then takes
    // a third of the time. A context keeps for life what it is made with
    var renderer = new THREE.WebGLRenderer({
      antialias: !isSoftware, alpha: true, powerPreference: "high-performance",
      stencil: true // for the see-through lines
    });
    renderer.outputColorSpace = THREE.LinearSRGBColorSpace; // the colors as given
    // one over the other as they were added: three.js would sort them by their depth
    renderer.sortObjects = false;
    /** @type {HTMLCanvasElement} */
    var canvas = renderer.domElement;
    canvas.style.display = "block";
    canvas.style.width = canvas.style.height = "100%";
    container.appendChild(canvas);
    var hoverText = document.createElement("div");
    hoverText.className = "pointer-events-none absolute z-10 w-max max-w-full " +
      "whitespace-pre-wrap rounded-field border border-base-300 bg-base-100 p-2 text-xs shadow";
    hoverText.setAttribute("role", "status"); // a screen reader says it, after Enter too
    hoverText.hidden = true;
    container.append(hoverText);
    element.appendChild(container);

    var world = new THREE.Scene();
    world.matrixWorldAutoUpdate = false; // nothing of it moves but the camera
    var eye = new THREE.PerspectiveCamera();
    /* what every face and line is drawn with */
    var shared = {
      ambient: {value: settings.ambient},
      lamp: {value: new THREE.Vector3().fromArray(settings.lamp).normalize()},
      pixel: {value: new THREE.Vector2()} // a pixel of the canvas, from -1 to 1 across it
    };
    var emptyTable = newTable([[0, 0, 0]]);
    /** @type {SceneDrawn[]} */
    var shapes = [];
    /* each array of indices, normals or displacements as three.js takes it: once on the graphics
       card for all its shapes */
    /** @type {WeakMap<Uint32Array | Float32Array | Int8Array | Int16Array, any>} */
    var attributes = new WeakMap();
    /** @type {SceneCamera} */
    var camera = {position: [0, 0, 1], focalPoint: [0, 0, 0], viewUp: [0, 1, 0]};
    var viewAngle = 30;
    /* what stays upright as the user turns the camera; null: nothing does */
    /** @type {SceneVertical | null} */
    var vertical = null;
    /** @type {HTMLElement | null} what a script lays over the canvas, once it asks */
    var overlay = null;
    var background = new THREE.Color();
    /* how many pixels the canvas draws across a pixel of the screen: more than 1 to smooth the
       scene at rest without a graphics card, on a screen that isn't HiDPI */
    var scale = 1;
    /* the draw of a move, at the browser's next frame */
    var frame = 0;
    var isRemoved = false;
    var isCaptured = false; // whether the draw is a saved image's
    var isEnabled = true;
    /* the presses that hold the scene or its axes, by the pointer's id */
    /** @type {Map<number, PointerEvent>} */
    var held = new Map();
    /* the press that is no drag yet: a click, if its release comes first */
    /** @type {PointerEvent | null} */
    var still = null;
    /* what the pointers held do, from where they were last */
    /** @type {SceneDrag | null} */
    var drag = null;
    /* the wheel's last turn, and the size of its first since it rested: a device's unit */
    var wheel = {time: -Infinity, unit: 1};
    /** @type {SceneAxes | null} */
    var axes = null;
    /* the text of what is under the pointer; where the pointer rests, another object for each
       rest: null off the scene or during a press; the wait before the text is asked for, then
       its request */
    var hover = {
      place: /** @type {ScenePlace | null} */ (null),
      timer: /** @type {number | undefined} */ (undefined),
      request: /** @type {AbortController | null} */ (null)
    };

    /* whether the browser took the canvas's graphics back, until it gives them back */
    function isLost() { return /** @type {boolean} */ (renderer.getContext().isContextLost()); }

    /* ---- what is drawn ---- */

    /** @param {Uint32Array | Float32Array | Int8Array | Int16Array} values
        @param {number} size how many per item */
    function attributeOf(values, size) {
      var attribute = attributes.get(values);
      if (attribute === undefined) {
        // small whole numbers stand for -1 to 1
        var isShort = values instanceof Int8Array || values instanceof Int16Array;
        attribute = new THREE.BufferAttribute(values, size, isShort);
        attributes.set(values, attribute);
      }
      return attribute;
    }
    /* three.js deletes what is on the graphics card only for the whole of a geometry, and only
       for one that it drew. So a shape gets another geometry when what it is made of changes,
       just before it is drawn, and the last one goes, but for what another still uses */
    /** @param {any} geometry @param {(attribute: any) => void} use */
    function eachAttribute(geometry, use) {
      Object.values(geometry.attributes).forEach(use);
      if (geometry.index !== null) use(geometry.index);
    }
    /** @param {any} geometry */
    function keep(geometry) {
      eachAttribute(geometry, function (attribute) {
        attribute.users = (attribute.users || 0) + 1;
      });
    }
    /** @param {any} geometry */
    function discard(geometry) {
      eachAttribute(geometry, function (attribute) { attribute.users -= 1; });
      Object.keys(geometry.attributes).forEach(function (name) {
        if (geometry.attributes[name].users > 0) geometry.deleteAttribute(name);
      });
      if (geometry.index !== null && geometry.index.users > 0) geometry.setIndex(null);
      geometry.dispose();
      renderer.resetState(); // it would hold the last geometry drawn until the next one
    }
    /**
     * @param {ScenePoints} points @param {Uint32Array} indices
     * @param {SceneDrawn["kind"]} kind
     * @param {Float32Array | Int8Array | Int16Array | null} normals of the points, of smooth faces
     * @returns {SceneShape}
     */
    function addShape(points, indices, kind, normals) {
      var isLines = kind === "lines";
      var uniforms = Object.assign({
        color: {value: new THREE.Vector3(1, 1, 1)}, opacity: {value: 1},
        isColored: {value: false}, isLit: {value: true}, table: {value: emptyTable},
        noValue: {value: new THREE.Vector3()}, width: {value: 1}, isMovedOnly: {value: false},
        isSmooth: {value: false}
      }, shared);
      var material = new THREE.ShaderMaterial({
        uniforms: uniforms, vertexShader: SHADERS[kind][0], fragmentShader: SHADERS[kind][1],
        side: THREE.DoubleSide, polygonOffset: kind === "faces"
      });
      /* a point of its own at each corner, and the points that they were copied from: two faces
         that share a point show their own values. Null while the shape shares its points */
      /** @type {{attribute: any, from: Float32Array} | null} */
      var corners = null;
      /** @type {any} */
      var displacement = null;
      /** @type {SceneColoring | null} */
      var coloring = null;
      var drawn = isLines ? new THREE.LineSegments(newGeometry(), material) :
        kind === "dots" ? new THREE.Points(newGeometry(), material) :
        new THREE.Mesh(newGeometry(), material);
      drawn.frustumCulled = false; // it would need each shape's sphere, for shapes all in sight
      world.add(drawn);
      var isArranged = false; // whether its geometry is made of what the shape is now
      function newGeometry() {
        return isLines ? new THREE.InstancedBufferGeometry() : new THREE.BufferGeometry();
      }
      function arrange() {
        var last = drawn.geometry;
        var geometry = drawn.geometry = newGeometry();
        geometry.setAttribute("position", corners === null ? points.attribute : corners.attribute);
        if (corners === null) geometry.setIndex(attributeOf(indices, 1));
        // a point of its own at each corner has no normal: its face is flat
        uniforms.isSmooth.value = false;
        if (normals !== null && corners === null) {
          uniforms.isSmooth.value = true;
          geometry.setAttribute("normal", attributeOf(normals, 3));
        }
        if (displacement !== null) geometry.setAttribute("displacement", displacement);
        if (coloring !== null) geometry.setAttribute("value", coloring.values);
        keep(geometry);
        discard(last);
        isArranged = true;
      }
      /** @param {any} to a Float32Array: without its type, which would ask for a check at each
          number */
      function copyCorners(to) {
        /** @type {any} */
        var values = points.values;
        for (var corner = 0, at = 0; corner < indices.length; corner++) {
          var point = /** @type {number} */ (indices[corner]) * 3;
          to[at++] = values[point];
          to[at++] = values[point + 1];
          to[at++] = values[point + 2];
        }
        return to;
      }
      /** @type {SceneDrawn} */
      var shape = {
        points: points, indices: indices, isUnder: false, width: 1, kind: kind, look: "",
        isVisible: function () { return drawn.visible; },
        setVisible: function (isVisible) { drawn.visible = isVisible; },
        setColor: function (color, opacity) {
          shape.look = color.concat(opacity).join();
          uniforms.color.value.fromArray(color);
          uniforms.opacity.value = opacity;
          material.transparent = opacity < 1;
          material.depthWrite = opacity === 1; // what is behind shows through
          // a wide line is drawn several times over itself: each pixel takes its color once
          material.stencilWrite = isLines && opacity < 1;
          material.stencilFunc = THREE.NotEqualStencilFunc;
          material.stencilZPass = THREE.ReplaceStencilOp;
        },
        setLit: function (isLit) { uniforms.isLit.value = isLit; },
        setMovedOnly: function (moves) {
          displacement = attributeOf(moves, 3);
          uniforms.isMovedOnly.value = true;
          isArranged = false;
        },
        setValues: function (next) {
          if (next === null && coloring === null) return;
          coloring = next;
          uniforms.isColored.value = next !== null;
          uniforms.table.value = next === null ? emptyTable : next.table;
          if (next === null || !next.isPerCorner) corners = null;
          else if (corners === null) {
            corners = {
              attribute: new THREE.BufferAttribute(
                copyCorners(new Float32Array(indices.length * 3)), 3),
              from: points.values
            };
          }
          isArranged = false;
        },
        setNoValue: function (color) { uniforms.noValue.value.fromArray(color); },
        prepare: function (offset) {
          if (!drawn.visible) return;
          if (!isArranged) arrange();
          if (corners !== null && corners.from !== points.values) { // the points moved since
            copyCorners(corners.attribute.array);
            corners.attribute.needsUpdate = true;
            corners.from = points.values;
          }
          // the lines of one color mark the same: two groups' edges are one where they meet
          if (material.stencilWrite) material.stencilRef = lookOf(shape) % 255 + 1;
          if (isLines) {
            var width = Math.max(1, shape.width * scale);
            uniforms.width.value = width;
            drawn.geometry.instanceCount = 2 * Math.ceil(width) - 1;
          } else if (kind === "dots") uniforms.width.value = Math.max(1, shape.width * scale);
          else {
            material.polygonOffsetFactor = offset + (shape.isUnder ? UNDER_OFFSET : 0);
            material.polygonOffsetUnits = material.polygonOffsetFactor;
          }
        },
        remove: function () {
          world.remove(drawn);
          discard(drawn.geometry);
          material.dispose();
          shapes.splice(shapes.indexOf(shape), 1);
        }
      };
      shapes.push(shape);
      return shape;
    }
    /* the place of the first shape with the color and the opacity of this one */
    /** @param {SceneDrawn} shape @returns {number} */
    function lookOf(shape) {
      return shapes.findIndex(function (other) { return other.look === shape.look; });
    }
    /** @param {ScenePoints} points @param {Uint32Array} triangles
        @param {Float32Array | Int8Array | Int16Array} [normals] @returns {SceneShape} */
    function addFaces(points, triangles, normals) {
      return addShape(points, triangles, "faces", normals || null);
    }
    /** @param {ScenePoints} points @param {Uint32Array} segments @returns {SceneShape} */
    function addLines(points, segments) {
      return addShape(points, segments, "lines", null);
    }
    /** @param {ScenePoints} points @param {Uint32Array} places @returns {SceneShape} */
    function addDots(points, places) {
      return addShape(points, places, "dots", null);
    }

    /* ---- drawing ---- */

    /* the nearest and the farthest depths of what shows. The places in front of the nearest are
       not drawn: none of the scene's is there, but very near to the camera or behind it */
    /** @returns {[number, number]} */
    function depths() {
      var sight = frameOf(camera).sight;
      var near = Infinity;
      var far = -Infinity;
      new Set(shapes.filter(function (shape) { return shape.isVisible(); }).map(
        function (shape) { return shape.points; }
      )).forEach(function (points) {
        var box = boxOf(points);
        if (box[0][0] > box[1][0]) return; // no point
        for (var corner = 0; corner < 8; corner++) {
          var depth = dot(along([
            (corner & 1 ? box[1] : box[0])[0], (corner & 2 ? box[1] : box[0])[1],
            (corner & 4 ? box[1] : box[0])[2]
          ], -1, camera.position), sight);
          near = Math.min(near, depth);
          far = Math.max(far, depth);
        }
      });
      if (!(far > 0)) return [NEAREST, 1]; // nothing in front of the camera
      var margin = 0.01 * (far - near) + 1e-3 * far; // a flat scene has a depth too
      far += margin;
      return [Math.max(near - margin, NEAREST * far), far];
    }
    /* draws now, in place of the draw that waits for a frame */
    function draw() {
      cancelAnimationFrame(frame);
      frame = 0;
      if (isLost()) return; // drawn once the browser gives the graphics back
      var width = canvas.width;
      var height = canvas.height;
      shared.pixel.value.set(2 / width, 2 / height);
      var widest = shapes.reduce(function (widest, shape) {
        return shape.kind === "lines" && shape.isVisible() ?
          Math.max(widest, shape.width * scale) : widest;
      }, 1);
      shapes.forEach(function (shape) { shape.prepare(FACE_OFFSET + widest / 2); });
      var range = depths();
      eye.fov = viewAngle;
      eye.aspect = container.clientWidth > 0 && container.clientHeight > 0 ?
        container.clientWidth / container.clientHeight : width / height;
      eye.near = range[0];
      eye.far = range[1];
      eye.updateProjectionMatrix();
      eye.position.fromArray(camera.position);
      eye.up.fromArray(camera.viewUp);
      eye.lookAt(camera.focalPoint[0], camera.focalPoint[1], camera.focalPoint[2]);
      renderer.setClearColor(background, 1); // a context given back has lost it
      renderer.render(world, eye);
      if (!isCaptured && events.drawn) events.drawn();
    }
    /* draws at the browser's next frame: once for all the moves of the pointer until then */
    function drawSoon() {
      if (frame === 0) frame = requestAnimationFrame(draw);
    }
    /* the canvas's size: its pixels on the screen, times the scale. Gives whether it changed:
       the browser then clears the canvas, which is to draw in the same task */
    /** @returns {boolean} */
    function fitCanvas() {
      var box = container.getBoundingClientRect();
      var ratio = window.devicePixelRatio || 1;
      var width = Math.floor(box.width * ratio);
      var height = Math.floor(box.height * ratio);
      if (width === 0 || height === 0) return false; // not shown: its size stays for when it is
      // the screen's own pixels while the user holds the scene: the frames follow their move. At
      // rest, no more than `REST_PIXELS` times these on a page zoomed out, which has fewer
      scale = held.size > 0 ? 1 : restScale(width, height, REST_PIXELS / Math.max(1, ratio));
      width = Math.floor(width * scale);
      height = Math.floor(height * scale);
      if (canvas.width === width && canvas.height === height) return false;
      renderer.setSize(width, height, false);
      return true;
    }

    /* ---- the camera ---- */

    /** @param {SceneCamera} next */
    function setCamera(next) {
      camera = next;
      if (axes !== null) drawAxes(axes, camera);
      restAgain();
    }
    /* the camera turned by the user, around the vertical if the scene has one, and around what it
       looks at, or the place that the script gave at the start of the drag */
    /** @param {number} right @param {number} up in degrees @returns {SceneCamera} */
    function turnedBy(right, up) {
      var next = vertical === null ? orbited(camera, right, up) :
        orbitedUpright(camera, right, up, vertical);
      return drag === null || drag.pivot === null ? next : heldAt(camera, next, drag.pivot);
    }
    /* a whole move of the user's, such as a key's or a turn of the wheel. During a drag, it is a
       part of it */
    /** @param {SceneCamera} next */
    function moveOnce(next) {
      events.moveStarted();
      setCamera(next);
      if (drag === null) events.moved();
    }

    /* ---- the pointers ---- */

    /** @param {PointerEvent} event @returns {{x: number, y: number}} */
    function spotOf(event) {
      var box = container.getBoundingClientRect();
      return {x: event.clientX - box.left, y: event.clientY - box.top};
    }
    /* what the left button does with the keys held, as VTK's trackball, and the middle one if the
       scene takes it. Nothing leans a scene with a vertical */
    /** @param {PointerEvent} press @returns {SceneDrag["kind"] | null} */
    function kindOf(press) {
      if (press.pointerType !== "mouse") return "turn";
      if ((press.buttons & 1) === 0) { // another button moves nothing
        return settings.hasMiddlePan && (press.buttons & 4) !== 0 ? "pan" : null;
      }
      if (press.shiftKey) return press.ctrlKey || press.altKey ? "zoom" : "pan";
      return (press.ctrlKey || press.altKey) && vertical === null ? "roll" : "turn";
    }
    /* whether the pointer is still where it was pressed, but for a hand's tremble */
    /** @param {PointerEvent} press @param {PointerEvent} event */
    function isNear(press, event) {
      return Math.hypot(event.clientX - press.clientX, event.clientY - press.clientY) <
        DRAG_DISTANCE;
    }
    /* a pointer pressed on the scene or its axes */
    /** @param {PointerEvent} press */
    function startHold(press) {
      held.set(press.pointerId, press);
      if (fitCanvas()) draw();
    }
    /* the press is no click: the user moves the camera from where the pointers are. A press of a
       button that moves nothing starts no move: the camera stays the app's */
    /** @param {PointerEvent[]} pointers where each one held is now */
    function startDrag(pointers) {
      still = null;
      var first = pointers[0];
      if (first === undefined) return;
      var kind = pointers.length > 1 ? "fingers" : kindOf(first);
      if (kind === null) return;
      if (drag === null) events.moveStarted();
      var spots = new Map(pointers.map(function (pointer) {
        return /** @type {[number, {x: number, y: number}]} */ (
          [pointer.pointerId, spotOf(pointer)]);
      }));
      drag = {
        kind: kind, spots: spots, starts: new Map(spots), fingers: null,
        pivot: kind === "turn" && events.pivotAt ?
          events.pivotAt(first.clientX, first.clientY) : null,
        last: {distance: 1, angle: 0, x: 0, y: 0}
      };
    }
    /* the pointers left, or their view disabled: the move ends, with the camera as it is */
    function endDrag() {
      if (drag === null) return;
      drag = null;
      events.moved(); // also where it started: the user's camera, which no longer fits
    }
    /* a pointer released, lost or canceled: the drag ends with the last one, or goes on with the
       finger left. It draws the move that waits for a frame, at the size of the scene at rest */
    /** @param {number} pointer */
    function endHold(pointer) {
      if (!held.delete(pointer)) return;
      still = null;
      if (held.size === 0) endDrag();
      else if (drag !== null && drag.kind !== "axes") startDrag(Array.from(held.values()));
      if (fitCanvas() || frame !== 0) draw();
    }
    /** @param {PointerEvent} event */
    function movePointer(event) {
      if (drag === null || drag.kind === "axes") return;
      var last = drag.spots.get(event.pointerId);
      if (last === undefined) return;
      var spot = spotOf(event);
      drag.spots.set(event.pointerId, spot);
      var right = spot.x - last.x;
      var down = spot.y - last.y;
      var width = container.clientWidth;
      var height = container.clientHeight;
      if (drag.kind === "fingers") moveFingers(drag);
      else if (right === 0 && down === 0) return;
      else if (drag.kind === "turn") {
        setCamera(turnedBy(-DRAG_TURN * right / width, DRAG_TURN * down / height));
      } else if (drag.kind === "pan") panBy(right, down);
      else if (drag.kind === "zoom") {
        setCamera(neared(camera, Math.pow(DRAG_ZOOM, -20 * down / height)));
      } else {
        var angle = Math.atan2(height / 2 - spot.y, spot.x - width / 2) -
          Math.atan2(height / 2 - last.y, last.x - width / 2);
        setCamera(rolled(camera, angle * 180 / Math.PI));
      }
      drawSoon();
    }
    /* the scene follows the pointer, at the depth of what the camera looks at */
    /** @param {number} right @param {number} down in the page's pixels */
    function panBy(right, down) {
      var size = pixelSize() * distanceOf(camera);
      setCamera(panned(camera, -right * size, down * size));
    }
    /* two fingers zoom, turn or pan: the first that they do. More do nothing */
    /** @param {SceneDrag} fingers */
    function moveFingers(fingers) {
      if (fingers.spots.size !== 2) return;
      var start = pairOf(Array.from(fingers.starts.values()));
      var now = pairOf(Array.from(fingers.spots.values()));
      var turn = now.angle - start.angle;
      turn -= 360 * Math.round(turn / 360); // the short way round
      var away = Math.hypot(now.x - start.x, now.y - start.y);
      if (fingers.fingers === null) {
        var apart = Math.abs(now.distance - start.distance);
        var around = now.distance * Math.PI * Math.abs(turn) / 360;
        var least = Math.max(FINGERS_DISTANCE,
          FINGERS_SHARE * Math.hypot(container.clientWidth, container.clientHeight));
        if (apart > least && apart > around && apart > away) fingers.fingers = "zoom";
        else if (around > least && around > away && vertical === null) fingers.fingers = "roll";
        else if (away > least) fingers.fingers = "pan";
        else return;
        fingers.last = start;
      }
      var last = fingers.last;
      fingers.last = now;
      if (fingers.fingers === "zoom") {
        setCamera(neared(camera, now.distance / Math.max(1, last.distance)));
      } else if (fingers.fingers === "pan") panBy(now.x - last.x, now.y - last.y);
      else setCamera(rolled(camera, now.angle - last.angle));
    }
    /* how far two fingers are from each other, the angle from one to the other, and their
       middle. Of anything else, nothing: `moveFingers` takes two */
    /** @param {{x: number, y: number}[]} spots @returns {SceneDrag["last"]} */
    function pairOf(spots) {
      var a = /** @type {{x: number, y: number}} */ (spots[0]);
      var b = /** @type {{x: number, y: number}} */ (spots[1]);
      return {
        distance: Math.max(1, Math.hypot(b.x - a.x, b.y - a.y)),
        angle: Math.atan2(a.y - b.y, b.x - a.x) * 180 / Math.PI,
        x: (a.x + b.x) / 2, y: (a.y + b.y) / 2
      };
    }
    /* a press on the scene. One on the axes with the left button is theirs, which starts its own
       hold once dragged (`pressAxes`): a click on a dot draws once */
    container.addEventListener("pointerdown", function (press) {
      rest(null);
      element.focus({preventScroll: true});
      if (press.button > 2) return;
      var isOnAxes = axes !== null && axes.svg.contains(/** @type {Element} */ (press.target));
      if (isOnAxes && press.button === 0) return;
      container.setPointerCapture(press.pointerId);
      var isFirst = held.size === 0;
      startHold(press);
      if (isFirst) still = press;
      else if (drag === null || drag.kind !== "axes") {
        startDrag(Array.from(held.values())); // a second finger: no click any more
      }
    });
    container.addEventListener("pointermove", function (event) {
      var isMouse = event.pointerType === "mouse";
      if (event.buttons === 0 && event.pointerType !== "touch") {
        // a release that the page didn't get, such as out of the window
        endHold(event.pointerId);
        restAt(event);
        return;
      }
      if (!held.has(event.pointerId)) return;
      held.set(event.pointerId, event); // where it is, for the next finger's press or release
      if (still !== null) {
        // the mesh turns from 3 pixels on, from where the press was: it doesn't lag behind. A
        // second button comes as a move of the first one's pointer
        if (event.pointerId !== still.pointerId ||
            event.buttons === still.buttons && isNear(still, event)) return;
        startDrag([event.buttons === still.buttons ? still : event]);
      } else if (isMouse && drag === null && kindOf(event) !== null) {
        startDrag([event]); // the left button, pressed while another one is
      } else if (isMouse && drag !== null && drag.kind !== "axes" && kindOf(event) === null) {
        endDrag(); // the left button, released while another one is pressed
      } else if (isMouse && drag !== null && drag.kind !== "axes" && drag.kind !== "pan" &&
          (event.buttons & 1) === 0) {
        // released while the middle one is pressed, which pans. A pan goes on: the first decides
        startDrag([event]);
      }
      movePointer(event);
    });
    container.addEventListener("pointerleave", function (event) {
      if (event.pointerType !== "touch") rest(null);
    });
    container.addEventListener("contextmenu", function (event) { event.preventDefault(); });
    container.addEventListener("mousedown", function (event) {
      // else the browser scrolls the page with the middle button
      if (event.button === 1 && settings.hasMiddlePan) event.preventDefault();
    });
    container.addEventListener("wheel", function (event) {
      event.preventDefault(); // the page doesn't scroll too
      // a mouse's turn is 100 pixels or 3 lines, and a touchpad sends many small ones
      var turn = event.deltaY / /** @type {number} */ ([100, 3, 1][event.deltaMode]);
      if (turn === 0) return;
      // one zoom per notch, whatever a notch gives on this mouse
      if (event.timeStamp - wheel.time > WHEEL_REST) {
        wheel.unit = Math.abs(turn) >= 0.3 ? Math.abs(turn) : 1;
      }
      wheel.time = event.timeStamp;
      // a zoom while a button is held: no click any more
      if (still !== null) startDrag([still]);
      moveOnce(neared(camera, Math.pow(WHEEL_ZOOM, -turn / wheel.unit)));
      drawSoon();
    }, {passive: false});
    /* on the page, after the handlers of the scene and the axes: a swap that moved the canvas
       loses the pointer, and the release then comes elsewhere */
    /** @param {PointerEvent} release */
    function releasePointer(release) {
      var press = still;
      var isClick = release.type === "pointerup" && press !== null && press.button === 0 &&
        press.pointerId === release.pointerId && isNear(press, release);
      var wasHeld = held.has(release.pointerId);
      endHold(release.pointerId);
      if (isClick) events.clicked(release.clientX, release.clientY);
      // the mouse rests again, where its click or its drag ended. A finger has no rest: its tap
      // shows the text
      if (isClick || wasHeld && release.pointerType !== "touch") rest(placeOf(release));
    }
    document.addEventListener("pointerup", releasePointer);
    document.addEventListener("pointercancel", releasePointer);

    /* ---- the keys ---- */

    /** @param {KeyboardEvent} event */
    function pressKey(event) {
      if (!isEnabled) return;
      if (event.key === "Enter") {
        event.preventDefault();
        // nothing is searched during a drag, of the scene or of its axes
        if (held.size > 0 || axes !== null && axes.release !== null) return;
        var box = container.getBoundingClientRect();
        events.clicked(box.left + box.width / 2, box.top + box.height / 2);
        rest({x: box.width / 2, y: box.height / 2, isAimed: true});
        return;
      }
      if (event.key === "+" || event.key === "=") moveOnce(squared(neared(camera, ZOOM_STEP)));
      else if (event.key === "-") moveOnce(squared(neared(camera, 1 / ZOOM_STEP)));
      else if (event.key === "ArrowLeft") moveOnce(turnedBy(ROTATE_STEP, 0));
      else if (event.key === "ArrowRight") moveOnce(turnedBy(-ROTATE_STEP, 0));
      else if (event.key === "ArrowUp") moveOnce(turnedBy(0, -ROTATE_STEP));
      else if (event.key === "ArrowDown") moveOnce(turnedBy(0, ROTATE_STEP));
      else return;
      event.preventDefault();
      draw();
    }
    /* `next` holds the scene and takes its keys: the first element, or one that a swap brought in
       its place */
    /** @param {HTMLElement} next */
    function moveInto(next) {
      element = next;
      if (container.parentElement !== next) next.appendChild(container);
      next.addEventListener("keydown", pressKey);
      next.addEventListener("blur", function () {
        // once a swap under way, which takes the focus too, has given the scene its new element
        setTimeout(function () {
          if (hover.place !== null && hover.place.isAimed && element === next) rest(null);
        });
      });
    }

    /* ---- the text at the mouse ---- */

    /* the pointer is at another place, or the image changed under it: no text, until it has
       rested there. Null: off the scene, or holding it, where nothing is searched */
    /** @param {ScenePlace | null} place */
    function rest(place) {
      clearTimeout(hover.timer);
      // one of the few that the browser sends at once: a click must not wait for it
      if (hover.request !== null) hover.request.abort();
      hover.request = null;
      hover.place = place;
      hoverText.hidden = true;
      if (place !== null) hover.timer = setTimeout(function () { tell(place); }, REST_DELAY);
    }
    /* the image, or what the text says of it, changed: the text comes again */
    function restAgain() {
      if (hover.place !== null) rest(Object.assign({}, hover.place));
    }
    /** @param {PointerEvent} event */
    function restAt(event) {
      var place = placeOf(event);
      var last = hover.place;
      if (place !== null && last !== null &&
          Math.hypot(place.x - last.x, place.y - last.y) < DRAG_DISTANCE) return;
      rest(place);
    }
    /* where the pointer is on the scene, in the container's pixels; null off it, or on its axes */
    /** @param {PointerEvent} event @returns {ScenePlace | null} */
    function placeOf(event) {
      var over = document.elementFromPoint(event.clientX, event.clientY);
      if (!container.contains(over) || axes !== null && axes.svg.contains(over)) return null;
      return Object.assign(spotOf(event), {isAimed: event.pointerType === "touch"});
    }
    /* asks for the text of `place`, and shows it. `rest` cancels the request once the pointer
       left, or the image changed: its answer never shows */
    /** @param {ScenePlace} place */
    function tell(place) {
      var box = container.getBoundingClientRect();
      var request = new AbortController();
      var text = events.textAt(box.left + place.x, box.top + place.y, request.signal);
      if (text === null) return;
      hover.request = request;
      text.then(function (said) {
        // read whole just before the cancel, which then comes too late to stop it
        if (said === "" || request.signal.aborted) return;
        hoverText.hidden = false;
        hoverText.textContent = said;
        hoverText.style.left = beside(place.x, hoverText.offsetWidth, container.clientWidth);
        hoverText.style.top = beside(place.y, hoverText.offsetHeight, container.clientHeight);
      }, function () {}); // no server, or canceled: no text
    }

    /* ---- the places ---- */

    /* the height of a pixel of the page at the depth 1 */
    function pixelSize() {
      return 2 * Math.tan(viewAngle * Math.PI / 360) / container.clientHeight;
    }
    /* the line from the camera through a place of the page */
    /** @param {number} clientX @param {number} clientY @returns {SceneRay} */
    function rayAt(clientX, clientY) {
      var box = container.getBoundingClientRect();
      var seen = frameOf(camera);
      var pixel = pixelSize();
      var across = (clientX - box.left - container.clientWidth / 2) * pixel;
      var upward = (container.clientHeight / 2 - clientY + box.top) * pixel;
      return {
        from: camera.position, sight: seen.sight, right: seen.right, up: seen.up, pixel: pixel,
        near: depths()[0],
        toward: along(along(seen.sight, across, seen.right), upward, seen.up)
      };
    }

    /* where a point of the scene shows, in the container's pixels; null behind the camera */
    /** @param {SceneVector} point @returns {SceneSpot | null} */
    function spotAt(point) {
      var seen = frameOf(camera);
      var way = along(point, -1, camera.position);
      var depth = dot(way, seen.sight);
      if (!(depth > 0)) return null;
      var pixel = pixelSize() * depth;
      return {
        x: container.clientWidth / 2 + dot(way, seen.right) / pixel,
        y: container.clientHeight / 2 - dot(way, seen.up) / pixel, depth: depth
      };
    }
    /* the place of a script's own elements over the canvas, such as labels. It takes no pointer */
    /** @returns {HTMLElement} */
    function overlayOf() {
      if (overlay === null) {
        overlay = document.createElement("div");
        overlay.style.cssText = "position: absolute; inset: 0; overflow: hidden;" +
          " pointer-events: none";
        canvas.after(overlay); // under the text at the mouse and the axes
      }
      return overlay;
    }

    /* ---- the axes ---- */

    /* a press on the axes: a drag turns the camera, as the arrow keys do, and a click on a dot
       without a drag looks from it. Either is a move of the user's, told once it ends */
    /** @param {SceneAxes} own @param {PointerEvent} press */
    function pressAxes(own, press) {
      var end = /** @type {Element} */ (press.target).closest("[data-axis]");
      var last = press;
      var isDragging = false;
      var listening = new AbortController(); // this press's own listeners: they go at its end
      if (own.release !== null) own.release(); // another finger's
      own.svg.setPointerCapture(press.pointerId);
      /** @param {PointerEvent} event */
      function move(event) {
        if (event.pointerId !== press.pointerId) return;
        // a hand's tremble in a click is not a drag
        if (!isDragging) {
          if (isNear(press, event)) return;
          isDragging = true;
          startHold(press);
          events.moveStarted();
          drag = {
            kind: "axes", spots: new Map(), starts: new Map(), fingers: null, pivot: null,
            last: {distance: 1, angle: 0, x: 0, y: 0}
          };
        }
        setCamera(turnedBy((last.clientX - event.clientX) * AXES_TURN,
          (event.clientY - last.clientY) * AXES_TURN));
        last = event;
        drawSoon();
      }
      /* a release, the pointer lost (canceled), or the axes hidden. The loss also follows a
         release, and the browser sends none for the hidden axes' SVG: the drag ends once */
      /** @param {boolean} isRelease */
      function finish(isRelease) {
        if (listening.signal.aborted) return;
        listening.abort();
        own.release = null;
        if (isDragging) endDrag();
        else if (isRelease && end !== null && isEnabled) {
          moveOnce(seenAlong(camera, Number(end.getAttribute("data-axis")),
            Number(end.getAttribute("data-sign")), vertical || Z_UP));
          draw();
        }
      }
      own.release = function () { finish(false); };
      own.svg.addEventListener("pointermove", move, {signal: listening.signal});
      own.svg.addEventListener("pointerup", function (event) {
        if (event.pointerId === press.pointerId) finish(true);
      }, {signal: listening.signal});
      own.svg.addEventListener("lostpointercapture", function (event) {
        if (event.pointerId === press.pointerId) finish(false);
      }, {signal: listening.signal});
    }
    /* the axes in the top right corner, in these colors, or none */
    /** @param {string[] | null} colors */
    function showAxes(colors) {
      if (colors === null) {
        if (axes === null) return;
        // the turn of a drag stays the user's: told, not taken back by the next swap
        if (axes.release !== null) axes.release();
        axes.svg.remove();
        axes = null;
        return;
      }
      if (axes !== null) return;
      var own = axes = makeAxes(colors);
      own.svg.addEventListener("pointerdown", function (event) {
        if (event.button !== 0) return;
        event.preventDefault();
        pressAxes(own, event);
      });
      container.appendChild(own.svg);
      drawAxes(own, camera);
    }

    /* ---- the image ---- */

    /* the scene drawn `pixels` times as large as on the page, on `background`, then given to
       `use` as a canvas, with how many of its pixels, across, make a pixel of the image: more
       than 1 to smooth it without a graphics card. All in one task: the page shows no frame of
       it, and no change comes in between. Nothing without graphics to draw it with */
    /**
     * @param {number} pixels @param {(picture: HTMLCanvasElement, smoothing: number) => void} use
     */
    function capture(pixels, use) {
      if (isLost()) return;
      var width = container.clientWidth * pixels;
      var height = container.clientHeight * pixels;
      if (width === 0 || height === 0) return;
      var smoothing = restScale(width, height, REST_PIXELS);
      renderer.setSize(Math.round(width * smoothing), Math.round(height * smoothing), false);
      scale = pixels * smoothing; // the lines' widths are in the page's pixels
      try {
        isCaptured = true; // no draw of the page's: what lies over the canvas stays as it is
        draw();
        use(canvas, smoothing);
      } finally {
        isCaptured = false;
        fitCanvas();
      }
    }

    /* the file of the scene: drawn again at `IMAGE_SCALE` times its size, in the light theme
       whatever the page's (a figure for a document), under its title. Then the page's colors
       again, in the same task */
    /** @param {SceneImage} image */
    function saveImage(image) {
      if (isRemoved) return;
      var stage = document.createElement("div");
      stage.dataset.theme = "composeui";
      stage.style.cssText = "position: fixed; left: -100000px; top: 0;" +
        " background-color: var(--color-base-100); color: var(--color-base-content)";
      document.body.appendChild(stage);
      var style = getComputedStyle(stage);
      var background = rgbOf(style.backgroundColor);
      var ink = "rgb(" + rgbOf(style.color).join(",") + ")";
      stage.remove();
      try {
        image.dress(background);
        capture(IMAGE_SCALE, function (picture, smoothing) {
          composeImage(picture, smoothing, image, background, ink).toBlob(function (blob) {
            window.ComposeUI.saveFile(
              /** @type {Blob} */ (blob), imageName(image.title, image.name));
          });
        });
      } finally {
        image.dress(backgroundOf(/** @type {HTMLElement} */ (container.parentElement)));
        draw();
      }
    }
    /* the camera from the side of `direction`, at the distance that shows every shape: `center`
       is in the middle of the canvas, that of their box by default */
    /** @param {SceneFit} fit @returns {SceneCamera} */
    function fitted(fit) {
      var shown = shownPoints();
      var center = fit.center || middleOf(shown);
      var way = unit(fit.direction);
      var ups = vertical || Z_UP;
      var viewUp = upright(way, [fit.viewUp, ups.back, ups.up]);
      var seen = frameOf({position: along(center, 1, way), focalPoint: center, viewUp: viewUp});
      var upward = Math.tan(fit.angle * Math.PI / 360);
      var across = upward * (container.clientWidth / container.clientHeight || 1);
      var right = seen.right;
      var up = seen.up;
      var distance = 0;
      // plain numbers: an array per point takes seconds for millions
      shown.forEach(function (marks, points) {
        /** @type {any} */
        var values = points.values;
        for (var place = 0; place < marks.length; place++) {
          if (marks[place] === 0) continue;
          var x = values[place * 3] - center[0];
          var y = values[place * 3 + 1] - center[1];
          var z = values[place * 3 + 2] - center[2];
          var least = x * way[0] + y * way[1] + z * way[2] + Math.max(
            Math.abs(x * right[0] + y * right[1] + z * right[2]) / across,
            Math.abs(x * up[0] + y * up[1] + z * up[2]) / upward
          );
          if (least > distance) distance = least; // not a number: no place to show
        }
      });
      return {
        position: along(center, distance * FIT_MARGIN || 1, way), focalPoint: center,
        viewUp: viewUp
      };
    }
    /* which points the visible shapes use, 1 for each: others can share them, and be hidden */
    /** @returns {Map<ScenePoints, Uint8Array>} */
    function shownPoints() {
      /** @type {Map<ScenePoints, Uint8Array>} */
      var shown = new Map();
      shapes.forEach(function (shape) {
        if (!shape.isVisible()) return;
        /** @type {any} */
        var marks = shown.get(shape.points) || new Uint8Array(shape.points.values.length / 3);
        shown.set(shape.points, marks);
        /** @type {any} */
        var indices = shape.indices;
        for (var at = 0; at < indices.length; at++) marks[indices[at]] = 1;
      });
      return shown;
    }

    /* ---- its life ---- */

    /* the browser takes a WebGL context back, such as while the computer sleeps, then gives it
       back empty. three.js hears both first, and sends all that is drawn again at the next
       draw */
    canvas.addEventListener("webglcontextlost", restAgain);
    canvas.addEventListener("webglcontextrestored", function () {
      if (isRemoved) loseContext(canvas); // `remove` could not, without a context
      else {
        draw();
        restAgain();
      }
    });
    var observer = new ResizeObserver(function () {
      restAgain();
      if (container.clientWidth === 0 || container.clientHeight === 0) return;
      events.resized();
      fitCanvas();
      draw(); // now: the new size emptied the canvas
    });
    moveInto(element);
    fitCanvas();
    observer.observe(container);
    /* a function of its own: two scenes can share the script's */
    function follow() { if (events.themed) events.themed(); }
    themed.add(follow);

    return {
      container: container,
      addFaces: addFaces,
      addLines: addLines,
      addDots: addDots,
      draw: draw,
      setBackground: function (color) {
        background.setRGB(color[0], color[1], color[2]);
      },
      camera: function () { return camera; },
      setCamera: function (next, angle) {
        viewAngle = angle;
        setCamera(next);
      },
      setVertical: function (next) {
        vertical = next === null ? null : {up: unit(next.up), back: unit(next.back)};
        // a roll under way would lean the scene. Two fingers do nothing more until they leave
        if (vertical !== null && drag !== null &&
            (drag.kind === "roll" || drag.fingers === "roll")) endDrag();
      },
      isMoving: function () { return drag !== null; },
      isLost: isLost,
      rayAt: rayAt,
      spotAt: spotAt,
      overlay: overlayOf,
      restAgain: restAgain,
      moveInto: moveInto,
      showAxes: showAxes,
      saveImage: saveImage,
      fitted: fitted,
      setEnabled: function (enabled) {
        isEnabled = enabled;
        container.style.pointerEvents = enabled ? "" : "none";
        if (enabled) return;
        // the user's drag ends here, on the axes or the scene
        if (axes !== null && axes.release !== null) axes.release();
        Array.from(held.keys()).forEach(endHold);
        rest(null);
      },
      remove: function () {
        showAxes(null); // it ends a drag, which tells its move
        isRemoved = true;
        rest(null);
        cancelAnimationFrame(frame);
        observer.disconnect();
        themed.delete(follow);
        document.removeEventListener("pointerup", releasePointer);
        document.removeEventListener("pointercancel", releasePointer);
        shapes.slice().forEach(function (shape) { shape.remove(); });
        renderer.dispose();
        // now, not when the page's memory is collected: the browser keeps few contexts
        loseContext(canvas);
        container.remove();
      }
    };
  }
  /* the middle of the box of the points marked; the origin without any */
  /** @param {Map<ScenePoints, Uint8Array>} shown @returns {SceneVector} */
  function middleOf(shown) {
    /** @type {SceneVector} */
    var low = [Infinity, Infinity, Infinity];
    /** @type {SceneVector} */
    var high = [-Infinity, -Infinity, -Infinity];
    shown.forEach(function (marks, points) {
      /** @type {any} */
      var values = points.values;
      for (var place = 0; place < marks.length; place++) {
        if (marks[place] === 0) continue;
        for (var axis of /** @type {(0 | 1 | 2)[]} */ ([0, 1, 2])) {
          var value = values[place * 3 + axis];
          // compared, which leaves out what is no number
          if (value < low[axis]) low[axis] = value;
          if (value > high[axis]) high[axis] = value;
        }
      }
    });
    return low[0] > high[0] ? [0, 0, 0] : along(along([0, 0, 0], 0.5, low), 0.5, high);
  }
  /* the file's name: the title's letters, digits, spaces, "-" and "_", the other characters
     as "_", as Qt names it (`image_name` in `chartimage.py`) */
  /** @param {string} title @param {string} name without a title */
  function imageName(title, name) {
    return (title.replace(/[^\p{L}\p{N} _-]/gu, "_").trim() || name) + ".png";
  }
  /**
   * @param {HTMLCanvasElement} picture @param {number} smoothing how many of its pixels, across,
   *   make a pixel of the image
   * @param {SceneImage} image
   * @param {number[]} background @param {string} ink
   */
  function composeImage(picture, smoothing, image, background, ink) {
    var width = Math.round(picture.width / smoothing);
    var height = Math.round(picture.height / smoothing);
    var titleHeight = image.title === "" ? 0 : IMAGE_TITLE_HEIGHT * IMAGE_SCALE;
    var canvas = document.createElement("canvas");
    canvas.width = width;
    canvas.height = titleHeight + height +
      (image.under ? image.under.height * IMAGE_SCALE : 0);
    var context = /** @type {CanvasRenderingContext2D} */ (canvas.getContext("2d"));
    context.fillStyle = "rgb(" + background.join(",") + ")";
    context.fillRect(0, 0, canvas.width, canvas.height);
    context.fillStyle = ink;
    context.textBaseline = "middle";
    if (titleHeight > 0) {
      context.font = "600 " + 16 * IMAGE_SCALE + "px system-ui, sans-serif";
      context.fillText(image.title, 0, titleHeight / 2);
    }
    context.drawImage(picture, 0, titleHeight, width, height);
    if (image.over) {
      context.save();
      context.beginPath();
      context.rect(0, titleHeight, width, height);
      context.clip();
      context.translate(0, titleHeight);
      context.scale(IMAGE_SCALE, IMAGE_SCALE);
      image.over(context);
      context.restore();
    }
    if (image.under) {
      image.under.draw(context, titleHeight + height, width, ink, IMAGE_SCALE);
    }
    return canvas;
  }
  /* where the text of this size starts, past the pointer, or before it at the far edge */
  /** @param {number} at @param {number} size @param {number} room @returns {string} */
  function beside(at, size, room) {
    var past = at + HOVER_GAP;
    return Math.max(0, past + size > room ? at - HOVER_GAP - size : past) + "px";
  }

  /* the axes: SVG over the canvas, drawn again at each change of the camera. A dot per end of an
     axis, the plus ones lettered, nearer ones over farther ones. The image that the user saves is
     the canvas alone: no axes in it */
  /** @param {string[]} colors @returns {SceneAxes} */
  function makeAxes(colors) {
    var svg = svgElement("svg", {
      width: AXES_SIZE, height: AXES_SIZE, "aria-hidden": "true",
      style: "position: absolute; top: 4px; right: 4px; overflow: visible"
    });
    /** @type {SVGElement[]} */
    var lines = [];
    /** @type {SVGElement[]} */
    var dots = [];
    colors.forEach(function (color, axis) {
      lines.push(svg.appendChild(svgElement("line", {
        x1: AXES_SIZE / 2, y1: AXES_SIZE / 2, stroke: color, "stroke-width": 2
      })));
      [1, -1].forEach(function (sign) {
        var end = svgElement("g", {"data-axis": axis, "data-sign": sign, style: "cursor: pointer"});
        end.appendChild(svgElement("circle", sign > 0 ? {r: 9, fill: color} : {
          r: 6.5, fill: color, "fill-opacity": 0.35, stroke: color, "stroke-opacity": 0.7
        }));
        if (sign > 0) {
          var letter = end.appendChild(svgElement("text", {
            "text-anchor": "middle", "dominant-baseline": "central", fill: "#000",
            "font-size": 11, "font-weight": "bold", "font-family": "system-ui, sans-serif"
          }));
          letter.textContent = "XYZ".charAt(axis);
        }
        dots.push(svg.appendChild(end));
      });
    });
    return {svg: svg, lines: lines, dots: dots, release: null};
  }
  /**
   * @param {string} name
   * @param {Record<string, string | number>} attributes
   * @returns {SVGElement}
   */
  function svgElement(name, attributes) {
    var made = document.createElementNS("http://www.w3.org/2000/svg", name);
    Object.keys(attributes).forEach(function (key) {
      made.setAttribute(key, String(attributes[key]));
    });
    return made;
  }
  /* each end of an axis where the camera sees it: right and up on the screen, and towards
     the viewer for the order of the dots */
  /** @param {SceneAxes} axes @param {SceneCamera} camera */
  function drawAxes(axes, camera) {
    var seen = frameOf(camera);
    var center = AXES_SIZE / 2;
    var radius = AXES_SIZE / 2 - 12;
    var ends = axes.dots.map(function (end) {
      var axis = Number(end.getAttribute("data-axis"));
      var sign = Number(end.getAttribute("data-sign"));
      var x = center + radius * sign * /** @type {number} */ (seen.right[axis]);
      var y = center - radius * sign * /** @type {number} */ (seen.up[axis]);
      end.setAttribute("transform", "translate(" + x + " " + y + ")");
      if (sign > 0) {
        var line = /** @type {SVGElement} */ (axes.lines[axis]);
        line.setAttribute("x2", String(x));
        line.setAttribute("y2", String(y));
      }
      return {end: end, depth: -sign * /** @type {number} */ (seen.sight[axis])};
    });
    // the farther first: the nearer cover them. Left alone in the same order, as the page looks at
    // all that it holds after each change of an element
    ends.sort(function (a, b) { return a.depth - b.depth; });
    var isSame = ends.every(function (item, index) {
      return axes.svg.children[axes.lines.length + index] === item.end;
    });
    if (!isSame) ends.forEach(function (item) { axes.svg.appendChild(item.end); });
  }

  /* what each scene does once the page's theme changed */
  /** @type {Set<() => void>} */
  var themed = new Set();
  function followTheme() {
    themed.forEach(function (follow) {
      // an error of a package's script stops neither the other scenes nor the page's menu
      try { follow(); } catch (error) { console.error(error); }
    });
  }
  window.matchMedia("(prefers-color-scheme: dark)").addEventListener("change", followTheme);

  window.ComposeUI.scenes = {
    isAvailable: isAvailable, create: create, followTheme: followTheme,
    newPoints: newPoints, newValues: newValues, newTable: newTable,
    noValue: NO_VALUE, nearestTriangle: nearestTriangle,
    nearestSegment: nearestSegment, pointAt: pointAt, along: along,
    rgb: rgb, backgroundOf: backgroundOf, isDark: isDark
  };
})();
