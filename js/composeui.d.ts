/* The globals of the page's scripts (`src/composeui/webcore/static`), for `make js-check`:
   the libraries the page loads, what its scripts share, the JSON the server gives them,
   and what they keep on elements. */
import type htmxApi from "./htmx";

/* what the page adds to a request of htmx (see `page.js`) */
declare module "./htmx" {
  interface HtmxRequestCtx {
    /* the element that sent it, also once a swap took it away */
    element: HTMLElement;
    xhr: XMLHttpRequest;
    fetch: (url: string, options: HtmxRequestOptions) => Promise<Response>;
    /* the values of `hx-vals`, and those given to `htmx.ajax` */
    vals?: Record<string, unknown>;
    values?: Record<string, unknown>;
    /* an answer too old to show */
    isDropped?: boolean;
    /* called once htmx is done with its answer */
    onShown?: () => void;
  }
  interface HtmxSwapContext {
    /* the request whose answer it is */
    xhr?: XMLHttpRequest;
  }
}

declare global {
  const htmx: typeof htmxApi;
  /* deck.gl's and three.js's bundles have no declarations: their classes, unchecked */
  const deck: any;
  const THREE: any;

  interface ComposeUI {
    dispatch(target: EventTarget, type: string): void;
    /* one of the app's own addresses, naming the page's version; reloads as htmx would */
    fetch(url: string, signal?: AbortSignal): Promise<Response>;
    /* downloads a file that the page made, such as a chart's image */
    saveFile(blob: Blob, name: string): void;
    /* the event that a request gets once its answer shows, or once it failed */
    ANSWER_SHOWN: string;
    /* the document's event for a part of an answer, before its swap, which it can refuse */
    BEFORE_PART: "composeui:before-part";
    /* posts now, or once the key held down is released, in place of its last post */
    onceReleased(post: () => void): void;
    /* added by `charts.js`; `drawn`: each element drawn, or waiting for a width (null) */
    charts?: { sync(): void; redraw(): void; drawn: Map<HTMLElement, uPlot | null> };
    /* added by `maps.js` */
    maps?: { sync(): void };
    /* added by `scenes.js`, which `loadScenes` loads */
    scenes?: Scenes;
    /* the 3D scenes, once loaded; refused when they can't be */
    loadScenes(): Promise<Scenes>;
    /* added by `meshes.js` */
    meshes?: { sync(): void; repaint(): void };
    /* added by `widgets.js` */
    widgets?: { sync(): void; followTheme(): void; keepViews(): void };
  }
  interface Window {
    ComposeUI: ComposeUI;
  }

  /* what the scripts keep on the elements they handle */
  interface HTMLElement {
    chartObserver?: ResizeObserver;
    chartLegend?: HTMLElement;
    /* of the element of a chart's points: those read (null: it lacks what they start from), and
       until then the element that it replaced */
    chartPoints?: ChartPoints | null;
    chartPointsBefore?: HTMLElement;
    windowTimer?: number;
    widestValue?: number;
  }
  interface XMLHttpRequest {
    /* its number among the page's posts, which the server handles in order */
    composeuiPost?: number;
    /* whether it holds a typed text, which the page sends again before its next post */
    composeuiTyped?: boolean;
    /* whether the user stopped it: its page says nothing of it */
    composeuiCanceled?: boolean;
  }

  /* a part of an answer, which htmx swaps: `main` in place of the element that asked, `oob`
     (`hx-swap-oob`) and `partial` (`<hx-partial>`) elsewhere */
  interface HtmxSwapTask {
    type: "main" | "oob" | "partial";
    fragment: DocumentFragment;
    target: Element;
    swapSpec: { style: string };
  }
  interface DocumentEventMap {
    /* `target`: the element that the fragment replaces; `xhr`: the request whose answer it is */
    "composeui:before-part": CustomEvent<{
      fragment: DocumentFragment;
      target: Element;
      xhr: XMLHttpRequest | null;
    }>;
  }

  /* what turns the points of a chart that the page has into the next ones: the first rows
     dropped, the next ones kept, some of their values changed (a column, a row and its value),
     then rows added */
  interface ChartPointsChange {
    drop: number;
    keep: number;
    set?: [number, number, number | null][];
    add?: (number | null)[][];
  }
  /* the JSON of a chart's points: uPlot's columns, or each series' own x and y, joined in the
     browser; or a change for each of these. Empty when the page has them */
  interface ChartPointsSpec {
    data?: uPlot.AlignedData;
    pairs?: uPlot.AlignedData[];
    changes?: ChartPointsChange[];
    /* whether each series' hovered values show as integers */
    whole?: boolean[];
  }
  /* the points that the page has of a chart, with the number of their last change */
  interface ChartPoints {
    number: number;
    whole: boolean[];
    data: uPlot.AlignedData | undefined;
    pairs: uPlot.AlignedData[] | undefined;
  }
  /* a chart's JSON (`WebChartRenderer._chart_parts`), which `charts.js` gives its points */
  interface ChartAxisSpec {
    label: string;
    unit: string;
    log: boolean;
    /* an x axis of times (`Scale.TIME`), in seconds: how precise they are */
    time?: "day" | "minute" | "second";
    /* how far its stacks of bars reach, which its range takes in */
    stack?: [number, number];
    /* the app's bounds (`Axis.minimum`, `Axis.maximum`), sent only when given */
    minimum?: number;
    maximum?: number;
  }
  /* a line's style (`LineStyle`), by its name in lower case */
  type LineStyleName = "solid" | "dashed" | "dotted" | "dash_dot";
  interface ChartSeriesSpec {
    name: string;
    /* `Series.key`, which a click in the legend posts */
    key: string;
    /* not drawn (`ChartView.hidden_series`): sent only when it is */
    hidden?: boolean;
    kind: "line" | "scatter" | "bar" | "histogram";
    color: string | null;
    fill: boolean;
    fill_color: string | null;
    step: boolean;
    /* a line's own style; null: solid, dashed past the series' colors */
    style: LineStyleName | null;
    /* the page's alone, from the points: its hovered values show as integers */
    whole?: boolean;
    /* on the second y axis, `y2`: sent only when it is */
    on_y2?: boolean;
    /* a stacked bar series': where each of its bars starts, by its points sent */
    bases?: number[];
    /* a bar's, in the group at its x */
    offset: number;
    width: number;
    /* a histogram's: where each of its bins ends, by its points sent, each starting at its x */
    ends?: number[];
    /* a histogram's that overlays others: how opaque its bins are, sent only then */
    opacity?: number;
  }
  interface ChartLineSpec {
    value: number;
    label: string;
    vertical: boolean;
    color: string | null;
    style: LineStyleName;
    /* a horizontal one at a y of the second y axis: sent only when it is */
    on_y2?: boolean;
  }
  interface ChartSpec {
    title: string;
    x: ChartAxisSpec;
    y: ChartAxisSpec;
    /* the second y axis, at the right, when something is on it */
    y2?: ChartAxisSpec;
    series: ChartSeriesSpec[];
    lines: ChartLineSpec[];
    /* the page's alone, from the points: uPlot's columns, or each series' own x and y */
    data?: uPlot.AlignedData;
    pairs?: uPlot.AlignedData[];
    /* the page's alone, from the points: the rows of each series that `joinPoints` had to order,
       in the order of its data; undefined for another */
    orders?: (number[] | undefined)[];
    categories?: string[];
    /* with bars: the room between two of their x */
    bar_step?: number;
    /* bars alone, lying along the y axis at the bottom, the x down the left side */
    horizontal?: boolean;
  }
  /* a chart's uPlot scales: the second y's while something is on it (a type, not an
     interface: uPlot's `Scales` takes it, which has an index signature) */
  type ChartScales = {
    x: uPlot.Scale;
    y: uPlot.Scale;
    y2?: uPlot.Scale;
  };
  type ChartRange = [number, number];
  /* the part a chart shows: the range of each axis, null while it fits the data */
  interface ChartRegion {
    x: ChartRange | null;
    y: ChartRange | null;
    /* the second y axis' range, as the y's in proportion: the page's alone */
    y2: ChartRange | null;
  }
  /* a figure's `data-chart-region` (`_WebRegionRenderer`), its number counting the regions
     that the app set */
  interface ChartRegionSpec {
    number: number;
    x: ChartRange | null;
    y: ChartRange | null;
  }
  /* what a chart swapped out leaves to the one drawn in its place */
  interface ChartLeft {
    number: number;
    region: ChartRegion;
    /* the second y axis' scale and bounds, as JSON: others fit it again */
    y2Axis: string;
  }
  /* a chart drawn: its element, which a swap of the same version changes, the spec it was
     drawn from, whose points such a swap replaces, and the part it shows */
  interface ChartPlace {
    element: HTMLElement;
    /* the element of the points drawn; null for a heatmap */
    points: HTMLElement | null;
    spec: ChartSpec | HeatmapSpec;
    region: ChartRegion;
    /* the region before the drag moving it, else the same: the one that the server knows */
    settled: ChartRegion;
    /* the number of the app's last region that it showed */
    number: number;
  }
  /* a heatmap's JSON (`WebHeatmapRenderer.heatmap_json`) */
  interface HeatmapLabelsSpec {
    /* where its cells start and end, one more than them */
    edges: number[];
    texts: string[];
    /* names, each at its index: sent only then */
    named?: boolean;
  }
  interface HeatmapSpec {
    heatmap: true;
    title: string;
    x: ChartAxisSpec;
    y: ChartAxisSpec;
    columns: HeatmapLabelsSpec;
    rows: HeatmapLabelsSpec;
    /* the titles of the x axis, the y axis and the values */
    titles: [string, string, string];
    /* by row: each cell's color, null when empty, and its value's text */
    colors: (string | null)[][];
    texts: string[][];
    /* the colors of the values written in the cells: sent only when they are */
    inks?: (string | null)[][];
  }

  /* a map's JSON (`WebMapRenderer.to_html`) */
  interface MapSpec {
    /* counts the app's changes of the center and the zoom: a move of the user sends it back */
    number: number;
    latitude: number;
    longitude: number;
    zoom: number | null;
    span: [number, number];
    /* the number of each part of the map, in its `[data-map-part]`, that this JSON goes with */
    parts: Record<MapPart, number>;
    /* every point's opacity, from 0 to 1 */
    opacity: number;
    /* each area's color, as #rrggbb; null: all in the color of a map without values */
    area_colors: string[] | null;
    /* each area's plain text on hover, "" for none; null: no area has one */
    area_texts: string[] | null;
    /* every area's opacity, from 0 to 1 */
    area_opacity: number;
    /* the address of the tiles, with {z}, {x} and {y} for a tile; null: the map has none */
    tiles: string | null;
    /* whether the map draws the countries without tiles, from the file of the page's `data-countries` */
    countries: boolean;
    enabled: boolean;
  }
  /* the countries that a map draws: their land, and the lines of their coasts and borders */
  interface MapCountries {
    polygons: [number, number][][][];
    borders: [number, number][][];
  }
  type MapPart = "outlines" | "places" | "marks";
  /* the outline of each area of a map: its polygons, or the number of a hexagon, in a grid of
     `columns` hexagons round the world */
  interface MapOutlines {
    columns: number;
    areas: (number | [number, number][][][])[];
  }
  /* what the points of a map look like, by their index */
  interface MapMarks {
    /* each point's color, as #rrggbb; null: all in the color of a map without values */
    colors: string[] | null;
    /* each point's radius, in pixels; null: all of 3 pixels */
    radii: number[] | null;
    /* each point's plain text on hover, "" for none; null: no point has one */
    texts: string[] | null;
  }
  /* a polygon of a map's area, with the index of its area */
  interface MapPiece {
    index: number;
    polygon: [number, number][][];
  }
  /* the indexes of the points and the areas selected, in a map's `[data-map-selected]` */
  interface MapSelected {
    points: number[];
    areas: number[];
  }
  /* a map drawn, whose element the next swap can replace */
  interface DrawnMap {
    moveInto: (element: HTMLElement) => void;
    /* mark the points and the areas that the page's `[data-map-selected]` names */
    showSelected: () => void;
    close: () => void;
  }
  interface MapState {
    latitude: number;
    longitude: number;
    zoom: number;
  }

  /* a mesh view's JSON (`WebMeshRenderer.to_html`) */
  interface MeshCameraSpec {
    position: number[];
    focal_point: number[];
    view_up: number[];
  }
  /* what the script fits at its canvas's width (`MeshFit`): the camera's side, and for each
     corner of the box of the cells drawn, how far it stands toward the camera, and the
     distances past it that fit it in a square view's width and in the view's height */
  interface MeshFitSpec {
    focal_point: number[];
    direction: number[];
    view_up: number[];
    spans: [number, number, number][];
  }
  interface MeshPartSpec {
    /* in the light theme, then the dark one, as #rrggbb */
    colors: [string, string];
    opacity: number;
    edges: boolean;
    /* a group's, or the whole mesh's; not the other cells' */
    group: boolean;
  }
  /* the field shown: its positions' version, which its route gives, where they are, the
     scale's colors from 0 to 1, and the grey of no value in the light theme, then the dark one */
  interface MeshFieldSpec {
    version: string;
    on: "points" | "cells" | "corners";
    table: string[];
    nan_colors: [string, string];
  }
  /* the deformation shown: its values' version, which its route gives, and what they are
     multiplied by */
  interface MeshDeformationSpec {
    version: string;
    scale: number;
  }
  /* how the mesh before its deformation is drawn, while one moves the points: in grey, in the
     light theme, then the dark one */
  interface MeshUndeformedSpec {
    shape: "edges" | "surface";
    opacity: number;
    colors: [string, string];
  }
  interface MeshSpec {
    /* the geometry's, which the route gives; null without a mesh */
    version: string | null;
    parts: MeshPartSpec[];
    field: MeshFieldSpec | null;
    deformation: MeshDeformationSpec | null;
    undeformed: MeshUndeformedSpec | null;
    edge_color: string;
    edge_width: number;
    line_width: number;
    /* the view's own camera, or null: the script fits `fit` */
    camera: MeshCameraSpec | null;
    fit: MeshFitSpec | null;
    /* the page's last move of the camera that `camera` answers, by its number */
    move: number;
    view_angle: number;
    /* the share of each color that every face shows, and where the lamp stands, as VTK's
       camera light places it */
    light: {ambient: number; position: number[]};
    enabled: boolean;
    /* whether the axes show in the corner (`orientation_axes`) */
    axes: boolean;
    /* the colors of the x, y and z axes */
    axis_colors: string[];
    /* what the view's image shows besides the mesh */
    image: MeshImageSpec;
  }
  /* a mesh view's title, and its field's legend: null without one */
  interface MeshImageSpec {
    title: string;
    legend: {title: string; stops: [number, string][]; marks: [number, string][]} | null;
  }
  /* the header of a mesh view's geometry (`_geometry` in `graphics.py`): the count of points,
     and each part's counts of triangles, edges, segments and quads. A quad is two triangles,
     its first halves after the other triangles, then its second ones (`MeshSurface`) */
  type MeshCounts = [number, number, number, number];
  interface MeshGeometryHeader {
    points: number;
    middle: SceneVector;
    parts: MeshCounts[];
  }
  /* a 3D scene (`scenes.js`). No name here is three.js's: a script that fills a scene doesn't
     know what draws it */
  type SceneVector = [number, number, number];
  interface Scenes {
    /* whether the browser draws in 3D; `create` throws without */
    isAvailable(): boolean;
    /* tells each scene that the theme changed: the page's menu calls it */
    followTheme(): void;
    create(element: HTMLElement, settings: SceneSettings,
      events: Partial<SceneEvents>): Scene3D;
    newPoints(values: Float32Array): ScenePoints;
    newValues(values: Float32Array): SceneValues;
    newTable(colors: number[][]): SceneTable;
    /* the place of no value, in a shape's values */
    noValue: number;
    nearestTriangle(points: Float32Array, triangles: Uint32Array, ray: SceneRay):
      {index: number; depth: number} | null;
    nearestSegment(points: Float32Array, segments: Uint32Array, ray: SceneRay, reach: number,
      farthest: number):
      {index: number; depth: number; distance: number; toward: SceneVector} | null;
    pointAt(points: Float32Array, point: number): SceneVector;
    along(from: SceneVector, share: number, way: SceneVector): SceneVector;
    /* a color as #rrggbb, from 0 to 1 per channel */
    rgb(color: string): number[];
    /* an element's own background color, which a class such as `bg-base-100` takes from the
       theme, from 0 to 255 per channel: black without one. And whether it is a dark theme's */
    backgroundOf(element: HTMLElement): number[];
    isDark(background: number[]): boolean;
  }
  interface SceneCamera {
    position: SceneVector;
    focalPoint: SceneVector;
    viewUp: SceneVector;
  }
  /* a line from the camera through a point of the screen. Of `toward`, the part along the
     sight is 1: a point `depth` times it from `from` stands at this depth */
  interface SceneRay {
    from: SceneVector;
    toward: SceneVector;
    /* the camera's sight, right and up, of length 1 */
    sight: SceneVector;
    right: SceneVector;
    up: SceneVector;
    /* the depth that the image starts at, and a pixel's size at the depth 1 */
    near: number;
    pixel: number;
  }
  interface SceneSettings {
    /* the share of each color that every face shows, and where the lamp stands from the camera */
    ambient: number;
    lamp: SceneVector;
    /* whether the middle button pans, which does nothing else */
    hasMiddlePan?: boolean;
  }
  /* what stays upright: `up`, and what is up in a view along it */
  interface SceneVertical {
    up: SceneVector;
    back: SceneVector;
  }
  /* a place of a scene's container, in its pixels, and how far from the camera */
  interface SceneSpot {
    x: number;
    y: number;
    depth: number;
  }
  /* what a scene tells the script that fills it */
  interface SceneEvents {
    /* the user moves the camera from here on */
    moveStarted(): void;
    /* their move ended, or a whole one was made: a key, a turn of the wheel, a click on an axis */
    moved(): void;
    /* a click in place, or Enter: at the middle */
    clicked(clientX: number, clientY: number): void;
    /* the text of a place where the pointer rests; null for none */
    textAt(clientX: number, clientY: number, signal: AbortSignal): Promise<string> | null;
    /* before the draw at a new size */
    resized(): void;
    /* the page's theme changed: give the scene its colors, then draw */
    themed?(): void;
    /* the scene shows another image: what lies over it follows (`spotAt`) */
    drawn?(): void;
    /* the point that a drag from here turns the camera around; null for what it looks at */
    pivotAt?(clientX: number, clientY: number): SceneVector | null;
  }
  /* points that the shapes of one scene share; `set` moves them all */
  interface ScenePoints {
    values: Float32Array;
    attribute: any;
    /* the lowest and the highest places, once asked for */
    box: [SceneVector, SceneVector] | null;
    set(moved: Float32Array): void;
  }
  interface SceneTable {
    dispose(): void;
  }
  /* from 0 to 1, or `noValue`. Shapes can share them */
  interface SceneValues {
    array: Float32Array;
  }
  interface SceneColoring {
    values: SceneValues;
    /* one per corner of each triangle or segment, or one per point */
    isPerCorner: boolean;
    table: SceneTable;
  }
  /* faces or lines of a scene. A change shows at the next draw */
  interface SceneShape {
    /* whether other faces lie on these ones, and hide them */
    isUnder: boolean;
    /* a line's or a dot's, in the canvas's pixels at its plain size */
    width: number;
    isVisible(): boolean;
    setVisible(isVisible: boolean): void;
    setColor(color: number[], opacity: number): void;
    /* whether the lamp lights it */
    setLit(isLit: boolean): void;
    /* hides the lines between two points that don't move */
    setMovedOnly(displacement: Float32Array): void;
    /* the values' colors, or its own again (null) */
    setValues(coloring: SceneColoring | null): void;
    /* the color of no value */
    setNoValue(color: number[]): void;
    remove(): void;
  }
  /* what the scene alone knows of a shape */
  interface SceneDrawn extends SceneShape {
    points: ScenePoints;
    indices: Uint32Array;
    kind: "faces" | "lines" | "dots";
    look: string; // its color and its opacity
    /* just before a draw */
    prepare(offset: number): void;
  }
  /* what the pointers held do */
  interface SceneDrag {
    kind: "turn" | "pan" | "zoom" | "roll" | "fingers" | "axes";
    /* where each pointer is, and where it was at first */
    spots: Map<number, {x: number; y: number}>;
    starts: Map<number, {x: number; y: number}>;
    /* what two fingers do, once they went far enough, and how they stood last */
    fingers: "zoom" | "roll" | "pan" | null;
    last: {distance: number; angle: number; x: number; y: number};
    /* what a turn goes around; null for what the camera looks at */
    pivot: SceneVector | null;
  }
  /* the axes in the corner, and what ends the press on them, while one lasts */
  interface SceneAxes {
    svg: SVGElement;
    lines: SVGElement[];
    dots: SVGElement[];
    release: (() => void) | null;
  }
  /* where the pointer rests on a scene, in its container's pixels; or where Enter or a finger
     aimed, whose text goes with the focus */
  interface ScenePlace {
    x: number;
    y: number;
    isAimed: boolean;
  }
  /* a saved image, always in the light theme */
  interface SceneImage {
    /* over the scene, and the file's name; `name` without one */
    title: string;
    name: string;
    /* gives the scene its colors on this background, from 0 to 255 per channel: the image's,
       then that of the scene's element */
    dress(background: number[]): void;
    /* draws over the scene, in the container's pixels, as `spotAt` gives them */
    over?(context: CanvasRenderingContext2D): void;
    /* what the image shows under the scene, `height` of the page's pixels high. It is drawn from
       `top`, in the image's pixels: `scale` for each of the page's */
    under?: {height: number; draw(context: CanvasRenderingContext2D, top: number, width: number,
      ink: string, scale: number): void} | null;
  }
  interface SceneFit {
    /* from the scene to the camera */
    direction: SceneVector;
    viewUp: SceneVector;
    /* the height's, in degrees */
    angle: number;
    /* what the camera looks at: the middle of the shapes' box by default */
    center?: SceneVector;
  }
  interface Scene3D {
    /* holds the canvas, moved into each new element of the widget */
    container: HTMLElement;
    /* flat faces, or smooth ones with a normal per point: x, y and z from -1 to 1, or whole
       numbers that stand for them. They look at either side of the face */
    addFaces(points: ScenePoints, triangles: Uint32Array,
      normals?: Float32Array | Int8Array | Int16Array): SceneShape;
    addLines(points: ScenePoints, segments: Uint32Array): SceneShape;
    /* a disk at each of these places of `points`, `width` pixels wide, over the lines */
    addDots(points: ScenePoints, places: Uint32Array): SceneShape;
    draw(): void;
    /* red, green and blue from 0 to 1 */
    setBackground(color: number[]): void;
    camera(): SceneCamera;
    /* shown at the next draw; the angle is the height's, in degrees */
    setCamera(camera: SceneCamera, angle: number): void;
    /* keeps this upright as the user turns the camera, which then never leans, and in a view from
       an axis of the corner. Null, the default: the camera turns freely, with z up from an axis */
    setVertical(vertical: SceneVertical | null): void;
    /* whether a drag of the user's lasts */
    isMoving(): boolean;
    isLost(): boolean;
    rayAt(clientX: number, clientY: number): SceneRay;
    spotAt(point: SceneVector): SceneSpot | null;
    /* an element over the canvas for the script's own, such as labels, that takes no pointer */
    overlay(): HTMLElement;
    /* what the text at the mouse says changed: it comes again */
    restAgain(): void;
    moveInto(element: HTMLElement): void;
    showAxes(colors: string[] | null): void;
    /* downloads the scene as an image */
    saveImage(image: SceneImage): void;
    /* the camera that shows every visible shape from a side, at the canvas's size */
    fitted(fit: SceneFit): SceneCamera;
    setEnabled(isEnabled: boolean): void;
    remove(): void;
  }
  /* what `meshes.js` keeps of each widget */
  interface MeshPart {
    faces: SceneShape;
    edges: SceneShape | null;
    lines: SceneShape | null;
    /* the points of its triangles, of its edges and of its segments, among the geometry's */
    triangles: Uint32Array;
    outline: Uint32Array;
    segments: Uint32Array;
  }
  /* the surfaces, as read from their route's body */
  interface MeshGeometry {
    counts: MeshCounts[];
    /* where the points are counted from: the origin, but for a mesh far from it */
    middle: SceneVector;
    /* the points, as x, y, z */
    base: Float32Array;
    parts: {triangles: Uint32Array; edges: Uint32Array; segments: Uint32Array}[];
  }
  /* a face or a segment of the image under the pointer: its part's place, its own among the
     part's triangles, then its segments, and the nearest of its points, among the geometry's */
  interface MeshHit {
    part: number;
    face: number;
    point: number;
    depth: number;
  }
  /* what one of a mesh's routes gives, at the version that the page's JSON names */
  interface MeshLoad<T> {
    route: string;
    /* reads a body; it throws on one that can't be read */
    read: (buffer: ArrayBuffer) => T;
    version: string | null;
    /* what came at this version, until the image takes it */
    values: T | null;
    /* the request on its way, compared by identity: the answer of another one is dropped */
    request: object | null;
    failures: number;
    /* whether the server answered that it shows another version: not asked again */
    isOutdated: boolean;
  }
  interface MeshEntry {
    id: string;
    element: HTMLElement;
    scene: Scene3D;
    /* where the scene's origin is in the mesh's coordinates: its geometry's `middle` */
    middle: SceneVector;
    spec: MeshSpec;
    /* the JSON that the image shows: an earlier one while what `spec` names is on its way */
    drawn: MeshSpec;
    /* what `spec` names, fetched apart */
    loads: {
      geometry: MeshLoad<MeshGeometry>;
      field: MeshLoad<Float32Array>;
      deformation: MeshLoad<Float32Array>;
    };
    /* asks for the view once the server shows another version than `spec`: set until the
       answer */
    askTimer: number | undefined;
    /* how many times it did for `spec` */
    asks: number;
    /* the legend shown, of the image drawn, and the element's own: null without one */
    legend: HTMLElement | null;
    ownLegend: HTMLElement | null;
    /* the element's JSON that `spec` comes from */
    text: string;
    parts: MeshPart[];
    /* the geometry's version shown */
    version: string | null;
    /* the camera last set or moved, as its 9 numbers */
    camera: number[] | null;
    timer: number | undefined;
    /* the user's moves so far, and whether the last one is not posted yet */
    moves: number;
    isMoving: boolean;
    /* whether the camera is the spec's fit, which a new size fits again: not since a move */
    isFitted: boolean;
    /* whether the next image shows its JSON's camera: not once the user moved theirs */
    isCameraDue: boolean;
    /* each part's counts of the geometry shown, from its header */
    counts: MeshCounts[] | null;
    /* the field's positions shown, at their version */
    field: {version: string; positions: Float32Array} | null;
    /* what the parts' field values and table were last set from; null: not set */
    colored: string | null;
    table: SceneTable | null;
    /* the geometry's points, the points that the parts share, and what they were last moved
       from: null for the geometry's own */
    base: Float32Array | null;
    points: ScenePoints | null;
    moved: string | null;
    /* the deformation's values shown, at their version */
    deformation: {version: string; displacement: Float32Array} | null;
    /* the mesh before its deformation, with what it was made of: null while not drawn */
    undeformed: {
      kind: "edges" | "surface";
      /* null until the shapes have it */
      displacement: Float32Array | null;
      shapes: SceneShape[];
      /* those of them, lines, that show only where the deformation moves them */
      movedOnly: SceneShape[];
    } | null;
    isDeleted: boolean;
  }
}
