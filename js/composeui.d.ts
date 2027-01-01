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
  /* deck.gl's and vtk.js's bundles have no declarations: their classes, unchecked */
  const deck: any;
  const vtk: any;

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
    parts: MeshCounts[];
  }
  /* what `meshes.js` keeps of each widget */
  interface MeshPart {
    faces: any;
    edges: any | null;
    lines: any | null;
    /* the points of its triangles and of its segments, among the geometry's */
    triangles: Uint32Array;
    segments: Uint32Array;
    /* whether its faces and lines have points of their own, a copy per corner, which a field
       on the cells' corners colors: else they share the geometry's */
    ownCorners: boolean;
  }
  /* the surfaces, as read from their route's body */
  interface MeshGeometry {
    counts: MeshCounts[];
    /* the points, as x, y, z */
    base: Float32Array;
    parts: {triangles: Uint32Array; edges: Uint32Array; segments: Uint32Array}[];
  }
  /* a line from the camera through a point of the screen. Of `toward`, the part along the
     sight is 1: a point `depth` times it from `from` stands at this depth */
  type MeshVector = [number, number, number];
  interface MeshRay {
    from: MeshVector;
    toward: MeshVector;
    /* the camera's sight, right and up, of length 1 */
    sight: MeshVector;
    right: MeshVector;
    up: MeshVector;
    /* the depth that the image starts at, and a pixel's size at the depth 1 */
    near: number;
    pixel: number;
  }
  /* a face or a segment of the image under the pointer: its part's place, its own among the
     part's triangles, then its segments, and the nearest of its points, among the geometry's */
  interface MeshHit {
    part: number;
    face: number;
    point: number;
    depth: number;
  }
  /* where the pointer rests on a mesh, in its container's pixels; or where Enter or a finger
     aimed, whose text goes with the focus */
  interface MeshPlace {
    x: number;
    y: number;
    isAimed: boolean;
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
    /* holds vtk.js's canvas, moved into each new element of the widget */
    container: HTMLElement;
    window: any;
    renderer: any;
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
    /* the user's move started, and hasn't ended: a fit keeps their camera */
    isDragging: boolean;
    /* each part's counts of the geometry shown, from its header */
    counts: MeshCounts[] | null;
    /* the field's positions shown, at their version */
    field: {version: string; positions: Float32Array} | null;
    /* what the parts' field values and table were last set from; null: not set */
    colored: string | null;
    /* the geometry's points, the points that the parts share, and what they were last moved
       from: null for the geometry's own */
    base: Float32Array | null;
    points: any | null;
    moved: string | null;
    /* the deformation's values shown, at their version */
    deformation: {version: string; displacement: Float32Array} | null;
    /* the actors of the mesh before its deformation, and what of the parts they show: null
       while not drawn */
    undeformed: {shape: "edges" | "surface"; actors: any[]} | null;
    /* the axes in the corner, while shown: their SVG, what redraws it with the camera, and
       what ends the user's drag of them, while one lasts */
    axes: {
        svg: SVGElement;
        subscription: {unsubscribe: () => void};
        endDrag: (() => void) | null;
    } | null;
    observer: ResizeObserver;
    /* the presses that hold the mesh or its axes, by the pointer's id */
    held: Map<number, PointerEvent>;
    /* the press that is no drag yet: a click, if its release comes first; and whether vtk.js
       started a move for it */
    still: {press: PointerEvent; isTaken: boolean} | null;
    /* the text of what is under the pointer; where the pointer rests, another object for each
       rest: null off the mesh or during a press; the wait before the text is asked for, then its
       request */
    hover: {
      element: HTMLElement;
      place: MeshPlace | null;
      timer: number | undefined;
      request: AbortController | null;
    };
    /* how many pixels the canvas draws across a pixel of the screen: more than 1 to smooth the
       mesh at rest without a graphics card, on a screen that isn't HiDPI */
    scale: number;
    isDeleted: boolean;
  }
}
