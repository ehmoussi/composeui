/* charts and heatmaps (see `WebChartRenderer`, `WebHeatmapRenderer`): uPlot draws each
   `[data-chart]` element from its JSON. The page loads this script and uPlot only once it
   shows its first chart, from a swap too (see `page.js`), which then calls `sync` at each
   change of the page. A
   chart waits to be drawn until its element has a width (one on a hidden page has
   none), follows its element's size, and is rebuilt when the theme changes: uPlot
   can't recolor a chart. One swapped for an element of the same version (`WebChartRenderer`:
   only its title or its hidden series changed, or its points too) moves into that element
   and takes them, keeping the user's zoom and cursor. When only its points change, their
   element is swapped alone, and the chart takes them (`pointsOf`). One swapped for another version is
   destroyed, leaving the region it shows to the chart drawn in its place. The page keeps that
   region, and posts each one that the user zooms into; a region that the app set since, of
   another number (`data-chart-region`), takes its place. A click in the legend hides or shows
   a series: it is posted, and the server's answer holds what is hidden. */
(function () {
  /** @type {Map<HTMLElement, uPlot | null>} each element drawn, or waiting for a width */
  var charts = new Map();
  /** @type {Map<string, ChartLeft>} what a chart swapped out leaves, by its element's id */
  var chartsLeft = new Map();
  /** @type {WeakMap<uPlot, ChartPlace>} where each chart is, and what it shows */
  var places = new WeakMap();
  /* a CSS color as the canvas takes it: daisyUI's variables, mixed, resolved */
  /** @param {HTMLElement} element @param {string} color */
  function resolveColor(element, color) {
    var probe = document.createElement("span");
    probe.hidden = true;
    probe.style.color = color;
    element.appendChild(probe);
    var resolved = getComputedStyle(probe).color;
    probe.remove();
    return resolved;
  }
  /* the series' colors (`--cui-series-*` of the stylesheet, `chartcolors.SERIES_COLORS`), of
     the light or the dark theme */
  var SERIES_COLORS = 8;
  /**
   * @param {string} unit
   * @param {ChartSeriesSpec} [series] its series, whose values can stop being whole
   * @returns {uPlot.Series.Value}
   */
  function chartValue(unit, series) {
    return function (chart, value) {
      if (value === null || value === undefined) return "-";
      // a count as it is; else its trailing zeros kept: as many digits wherever the cursor is
      var text = series !== undefined && series.whole ? value.toFixed(0) : value.toPrecision(4);
      return text + (unit === "" ? "" : " " + unit);
    };
  }
  /**
   * @param {HTMLElement} element @param {ChartSpec} spec @param {number} width
   * @param {{region: ChartRegion}} place the region to show, whatever the data: its own at
   *   each change of the scales
   * @returns {uPlot.Options & {series: uPlot.Series[], axes: uPlot.Axis[],
   *   scales: ChartScales, hooks: {draw: ((chart: uPlot) => void)[]}}}
   */
  function chartOptions(element, spec, width, place) {
    var ink = resolveColor(element, "var(--color-base-content)");
    var background = resolveColor(element, "var(--color-base-100)");
    var faint = resolveColor(
      element, "color-mix(in oklch, var(--color-base-content) 12%, transparent)"
    );
    /** @param {ChartAxisSpec} side @returns {uPlot.Axis} */
    function axis(side) {
      /** @type {uPlot.Axis} */
      var options = {
        label: side.label,
        stroke: ink,
        grid: { stroke: faint, width: 1 },
        ticks: { stroke: faint, width: 1 },
      };
      // uPlot's own texts of the times
      if (side.time === undefined) options.values = numberTexts(side.log);
      return options;
    }
    var y2 = spec.y2;
    var series = spec.series.map(function (series, index) {
      // its own color, the same in every theme, or the series' of the theme in use
      var color = series.color || resolveColor(
        element, "var(--cui-series-" + (index % SERIES_COLORS) + ")"
      );
      // on its y axis, in its unit
      var side = series.on_y2 && y2 !== undefined ? y2 : spec.y;
      /** @type {uPlot.Series} */
      var options = {
        label: series.name,
        stroke: color,
        scale: yScale(series),
        value: chartValue(side.unit, series),
        show: !series.hidden,
      };
      if (series.kind === "bar" || series.kind === "histogram") {
        var bases = series.bases;
        // stacked: from its base, past the values before it (see `ChartView.stack_bases`)
        var ends = series.ends;
        options.paths = ends === undefined
          ? barPaths(series, bases)
          : binPaths(ends, bases);
        var opacity = series.opacity;
        // a histogram over others: each shows through
        options.fill = opacity === undefined ? color : resolveColor(
          element, "color-mix(in srgb, " + color + " " + opacity * 100 + "%, transparent)"
        );
        // a line of the background between neighbouring bars
        options.stroke = background;
        options.width = 1;
        options.points = { show: false };
      } else if (series.kind === "scatter") {
        // dots alone, ringed with the background: overlapping ones stay apart
        options.paths = function () { return null; };
        options.points = { show: true, size: 8, fill: color, stroke: background, width: 1 };
        options.points.paths = paintDots(isTriangles(series, index), color, background);
      } else {
        /** @type {{parts: LinePart[]}} */
        var drawn = { parts: [] };
        options.width = 2;
        // down to 0, uPlot's own fill, e.g. a shape
        if (series.fill) options.fill = series.fill_color || color;
        options.dash = lineDashes(lineStyle(series, index));
        options.spanGaps = false;
        options.gaps = function (chart, seriesIndex) {
          return drawnGaps(chart, seriesIndex, series.step);
        };
        // its points that the line can't show alone, as dots without a ring
        options.points = {
          show: false, size: LONE_DOT, fill: color, width: 0,
          filter: function (chart, seriesIndex) {
            return orderOf(spec, seriesIndex) === undefined
              ? lonePoints(chart, seriesIndex, series.step) : lonePartRows(drawn.parts);
          },
        };
        options.paths = linePaths(spec, series, drawn);
      }
      return options;
    });
    /** @type {uPlot.Series} */
    var x = { label: spec.x.label, value: chartValue(spec.x.unit) };
    var time = spec.x.time;
    if (time !== undefined) {
      // in UTC, as the times were given (see `Scale.TIME`), as precise as they are
      var format = uPlot.fmtDate(TIME_FORMATS[time]);
      x.value = function (chart, value) {
        return value === null || value === undefined ? "-" : format(utcDate(value));
      };
    }
    var histograms = spec.series
      .map(function (series, index) { return series.kind === "histogram" ? index : -1; })
      .filter(function (index) { return index >= 0; });
    if (histograms.length > 0) {
      // under the cursor, the interval of the first histogram's bin there, else the x
      var shown = /** @type {(chart: uPlot, value: number | null) => string} */ (x.value);
      var startShown = time !== undefined ? shown : /** @type {typeof shown} */ (chartValue(""));
      x.value = function (chart, value) {
        var cursor = spec.horizontal ? chart.cursor.top : chart.cursor.left;
        var at = cursor === undefined || cursor < 0 ? null : valueAtPosition(chart, cursor, "x");
        /** @type {[number, number] | null} */
        var bin = null;
        histograms.forEach(function (index) {
          var isShown = /** @type {uPlot.Series} */ (chart.series[index + 1]).show;
          if (bin === null && at !== null && isShown) bin = binAt(spec, index, at);
        });
        if (bin === null) return shown(chart, value);
        var found = /** @type {[number, number]} */ (bin);
        return startShown(chart, found[0]) + " – " + shown(chart, found[1]);
      };
    }
    if (spec.x.label === "") {
      // no title: the value alone, rather than uPlot's "Value:" before it
      x.label = document.createElement("span");
      x.class = "chart-unnamed";
    }
    // a log scale: uPlot's distribution 3
    /** @type {ChartScales} */
    var scales = {
      x: { time: time !== undefined, distr: spec.x.log ? 3 : 1 }, y: { distr: spec.y.log ? 3 : 1 },
    };
    /** @type {[uPlot.Axis, uPlot.Axis, ...uPlot.Axis[]]} */
    var axes = [axis(spec.x), axis(spec.y)];
    if (spec.horizontal) {
      // the x down the left side, its first value at the top, wide enough for its names;
      // the y along the bottom. uPlot's bars lie along the y then
      scales.x.ori = 1;
      scales.x.dir = -1;
      scales.y.ori = 0;
      axes[0].side = 3;
      axes[0].size = fittedAxisSize;
      axes[1].side = 2;
    } else {
      axes[1].size = numberAxisSize;
    }
    if (y2 !== undefined) {
      scales.y2 = { distr: y2.log ? 3 : 1 };
      // at the right, its ticks without lines: the left axis' lines alone
      var right = axis(y2);
      right.scale = "y2";
      right.side = 1;
      right.size = numberAxisSize;
      right.grid = { show: false };
      axes.push(right);
    }
    var categories = spec.categories;
    if (categories !== undefined) {
      // a category's index stands for its name
      var names = categories;
      /** @param {uPlot} chart @param {number | null | undefined} index */
      var name = function (chart, index) {
        return index === null || index === undefined ? "-" : names[index] || "";
      };
      x.value = name;
      scales.x.range = function () { return [-0.5, names.length - 0.5]; };
      // those in the range shown
      axes[0].splits = function (chart, axisIndex, min, max) {
        return indexesWithin(names.length, min, max);
      };
      axes[0].values = function (chart, splits, axisIndex) {
        return namesWithRoom(chart, axisIndex, splits, names);
      };
      axes[0].grid = { show: false };
    }
    // a log axis' own ticks
    [spec.x, spec.y, y2].forEach(function (side, index) {
      if (side !== undefined && side.log) {
        /** @type {uPlot.Axis} */ (axes[index]).splits = function (chart, axisIndex, min, max) {
          return logTicks(min, max);
        };
      }
    });
    // the bars and the bins stand on 0, on a linear axis that has some, and on a log one from
    // a power of 10 under the lowest shown, as a bar as low as the axis has no height
    /** @type {() => [number, number]} */
    var shownXs;
    [["y", spec.y], ["y2", y2]].forEach(function (pair) {
      var key = /** @type {"y" | "y2"} */ (pair[0]);
      var side = /** @type {ChartAxisSpec | undefined} */ (pair[1]);
      var scale = scales[key];
      var hasBars = spec.series.some(function (series) {
        return (series.kind === "bar" || series.kind === "histogram") && yScale(series) === key;
      });
      if (scale === undefined || side === undefined || !hasBars) return;
      if (side.log) {
        scale.range = function (chart, min, max) {
          if (min === null) return [null, null];
          var lowest = lowestBar(chart, spec, key, shownXs());
          return uPlot.rangeLog(Math.min(min, powerUnder(lowest)), max, 10, true);
        };
        return;
      }
      scale.range = function (chart, min, max) {
        return uPlot.rangeNum(Math.min(0, min), Math.max(0, max), 0.1, true);
      };
    });
    var barStep = spec.bar_step;
    if (barStep !== undefined) {
      if (categories === undefined) {
        var half = barStep / 2;
        // the whole data: half a bar's room past the first and the last x, so that their
        // bars show whole
        scales.x.range = function (chart, min, max) {
          return min === null || max === null ? [-half, half] : [min - half, max + half];
        };
      }
    }
    // the ranges take the reference lines in, as they would points
    /** @type {number[]} */
    var lineXs = [];
    /** @type {number[]} */
    var lineYs = [];
    /** @type {number[]} */
    var lineY2s = [];
    spec.lines.forEach(function (line) {
      (line.vertical ? lineXs : line.on_y2 ? lineY2s : lineYs).push(line.value);
    });
    // and the end of each histogram's last bin
    spec.series.forEach(function (series) {
      var ends = series.ends;
      if (ends !== undefined && ends.length > 0) {
        lineXs.push(/** @type {number} */ (ends[ends.length - 1]));
      }
    });
    // and the stacks of bars, as far as they reach
    if (spec.y.stack !== undefined) lineYs = lineYs.concat(spec.y.stack);
    if (y2 !== undefined && y2.stack !== undefined) lineY2s = lineY2s.concat(y2.stack);
    if (categories === undefined) {
      scales.x.range = rangeWith(rangeFunction(scales.x), lineXs, spec.x.log, false);
      if (barStep !== undefined || spec.series.some(function (series) {
        return series.ends !== undefined && series.ends.length > 0;
      })) {
        scales.x.range = rangeOfLoneX(/** @type {uPlot.Range.Function} */ (scales.x.range));
      }
    }
    scales.y.range = rangeWith(rangeFunction(scales.y), lineYs, spec.y.log, true);
    if (scales.y2 !== undefined && y2 !== undefined) {
      scales.y2.range = rangeWith(rangeFunction(scales.y2), lineY2s, y2.log, true);
    }
    // the app's bounds, over all that
    if (categories === undefined) {
      scales.x.range = rangeBounded(rangeFunction(scales.x), spec.x, false);
    }
    scales.y.range = rangeBounded(rangeFunction(scales.y), spec.y, true);
    if (scales.y2 !== undefined && y2 !== undefined) {
      scales.y2.range = rangeBounded(rangeFunction(scales.y2), y2, true);
    }
    // the region shown, over the bounds; the y ranges fit what the x's shows
    scales.x.range = rangeShown(rangeFunction(scales.x), place, "x", spec.x.log);
    shownXs = keepRange(scales.x);
    reachAcross(spec, scales, shownXs);
    scales.y.range = rangeShown(rangeFunction(scales.y), place, "y", spec.y.log);
    if (scales.y2 !== undefined && y2 !== undefined) {
      scales.y2.range = rangeShown(rangeFunction(scales.y2), place, "y2", y2.log);
    }
    var putEndBack = reachLastPoints(scales);
    return {
      width: width,
      height: element.clientHeight,
      // a time axis' ticks in UTC too
      tzDate: utcDate,
      cursor: {
        dataIdx: heldIndex(spec),
        // no dot at a stacked bar's own value: its bar ends past the values before it
        points: { show: cursorPoint(spec), size: cursorPointSize(spec) },
        // a move within the slop is a click: no zoom (uPlot drags from `dist` pixels). A
        // flat drag selects along one axis, one past `uni` pixels across both a rectangle
        drag: { x: true, y: true, uni: FLAT_DRAG, dist: CLICK_SLOP + 1, setScale: false },
        bind: { dblclick: zoomOut, mousedown: startZoom },
      },
      scales: scales,
      axes: axes,
      series: [x].concat(series),
      // under the plot, out of its element: the element's height is the plot's
      legend: {
        mount: function (chart, legend) {
          element.chartLegend = legend;
          element.after(legend);
        },
      },
      hooks: {
        init: [labelFewTicks, drawMarks(element, legendMarks(spec, series))],
        draw: [drawReferenceLines(spec, ink)],
        setScale: [putEndBack],
      },
    };
  }
  /* what the legend shows beside a series' name, on the page and in its image: a piece of a
     line, in its style, over its area if it is filled; a triangle for the dots drawn so; else
     a square */
  /** @typedef {{kind: "line", color: string, style: LineStyleName, area: string | null}} LineMark */
  /** @typedef {LineMark | {kind: "triangle" | "square", color: string}} LegendMark */
  /* the marks of a chart's series, in order: read before uPlot takes their options over */
  /** @param {ChartSpec} spec @param {uPlot.Series[]} options @returns {LegendMark[]} */
  function legendMarks(spec, options) {
    return options.map(function (option, index) {
      var series = /** @type {ChartSeriesSpec} */ (spec.series[index]);
      var fill = /** @type {string | undefined} */ (option.fill);
      if (series.kind === "line") {
        return {
          kind: "line",
          color: /** @type {string} */ (option.stroke),
          style: lineStyle(series, index),
          area: fill === undefined ? null : fill,
        };
      }
      if (series.kind === "scatter") {
        return {
          kind: isTriangles(series, index) ? "triangle" : "square",
          color: /** @type {string} */ (option.stroke),
        };
      }
      // a bar's stroke is the background
      return { kind: "square", color: /** @type {string} */ (fill) };
    });
  }
  /* a line's mark, in CSS pixels: wide enough for two of each style's dashes */
  var MARK_WIDTH = 28;
  var MARK_HEIGHT = 14;
  /* the lines' and the triangles' marks, in place of uPlot's squares, which have the color
     alone: a series that has the color of another is told from it by its dashes or its shape */
  /** @param {HTMLElement} element @param {LegendMark[]} marks @returns {() => void} */
  function drawMarks(element, marks) {
    return function () {
      var legend = element.chartLegend;
      if (legend === undefined) return;  // an image's, drawn on its canvas
      var squares = legend.querySelectorAll(".u-marker");
      marks.forEach(function (mark, index) {
        if (mark.kind === "square") return;
        var square = /** @type {HTMLElement} */ (squares[index + 1]);  // the x is at 0
        var width = mark.kind === "line" ? MARK_WIDTH : MARK_HEIGHT;
        square.style.cssText = "width: " + width + "px; height: " + MARK_HEIGHT + "px";
        square.appendChild(mark.kind === "line" ? lineMark(mark) : triangleMark(mark.color));
      });
    };
  }
  /** @param {LineMark} mark */
  function lineMark(mark) {
    var middle = MARK_HEIGHT / 2;
    var svg = markSvg(MARK_WIDTH);
    if (mark.area !== null) {
      svg.appendChild(svgElement("rect", {
        y: middle, width: MARK_WIDTH, height: middle, fill: mark.area,
      }));
    }
    svg.appendChild(svgElement("line", {
      x2: MARK_WIDTH, y1: middle, y2: middle, stroke: mark.color, "stroke-width": 2,
      "stroke-dasharray": LINE_DASHES[mark.style].join(" "),
    }));
    return svg;
  }
  /** @param {string} color */
  function triangleMark(color) {
    var svg = markSvg(MARK_HEIGHT);
    // as wide as uPlot's squares, turned as in the plot
    svg.appendChild(svgElement("polygon", { points: "1,1 13,1 7,13", fill: color }));
    return svg;
  }
  /** @param {number} width */
  function markSvg(width) {
    var svg = svgElement("svg", { width: width, height: MARK_HEIGHT, "aria-hidden": "true" });
    svg.style.display = "block";
    return svg;
  }
  /**
   * @param {"svg" | "rect" | "line" | "polygon"} name
   * @param {Record<string, string | number>} attributes
   */
  function svgElement(name, attributes) {
    var element = document.createElementNS("http://www.w3.org/2000/svg", name);
    Object.keys(attributes).forEach(function (key) {
      element.setAttribute(key, String(attributes[key]));
    });
    return element;
  }
  /* a heatmap (see `WebHeatmapRenderer`): its cells painted over uPlot's axes, in the
     colors of the server, the values that fit written in them. Its data are the ends of the
     columns and of the rows, which the scales fit exactly: a double click goes back to them.
     Its legend shows the hovered cell's labels and value, each after its title */
  /**
   * @param {HTMLElement} element @param {HeatmapSpec} spec @param {number} width
   * @param {{region: ChartRegion}} place the region to show
   * @returns {uPlot.Options & {hooks: {draw: ((chart: uPlot) => void)[]}}}
   */
  function heatmapOptions(element, spec, width, place) {
    var ink = resolveColor(element, "var(--color-base-content)");
    var faint = resolveColor(
      element, "color-mix(in oklch, var(--color-base-content) 12%, transparent)"
    );
    /** @param {ChartAxisSpec} side @param {HeatmapLabelsSpec} labels @returns {uPlot.Axis} */
    function axis(side, labels) {
      /** @type {uPlot.Axis} */
      var options = {
        label: side.label,
        stroke: ink,
        // the cells' own edges
        grid: { show: false },
        ticks: { stroke: faint, width: 1 },
      };
      if (labels.named) {
        // a name at its index, those in the range shown
        options.splits = function (chart, axisIndex, min, max) {
          return indexesWithin(labels.texts.length, min, max);
        };
        options.values = function (chart, splits, axisIndex) {
          return namesWithRoom(chart, axisIndex, splits, labels.texts);
        };
      }
      else options.values = numberTexts(false);
      return options;
    }
    /** @type {[uPlot.Axis, uPlot.Axis]} */
    var axes = [axis(spec.x, spec.columns), axis(spec.y, spec.rows)];
    // wide enough for the rows' names
    axes[1].size = fittedAxisSize;
    /* all the cells along an axis: uPlot's own fit of the y's takes the data in the x range
       alone, of which a zoom leaves none */
    /** @param {number[]} edges @returns {uPlot.Range.Function} */
    function whole(edges) {
      return function () {
        return edges.length === 0 ? [null, null]
          : [/** @type {number} */ (edges[0]), /** @type {number} */ (edges[edges.length - 1])];
      };
    }
    /** @param {number} at @returns {uPlot.Series.Value} */
    function shown(at) {
      return function (chart) {
        var cell = cellAt(chart, spec);
        if (cell === null) return "-";
        if (at === 0) return spec.columns.texts[cell[0]] || "";
        if (at === 1) return spec.rows.texts[cell[1]] || "";
        var row = /** @type {string[]} */ (spec.texts[cell[1]]);
        return row[cell[0]] || "-";
      };
    }
    /** @param {number} at @returns {uPlot.Series} */
    function entry(at) {
      var label = /** @type {string} */ (spec.titles[at]);
      /** @type {uPlot.Series} */
      var series = { label: label, value: shown(at) };
      if (at > 0) {
        // nothing drawn: the cells are
        series.scale = "y";
        series.paths = function () { return null; };
        series.points = { show: false };
      }
      if (label === "") {
        // no title: the text alone
        series.label = document.createElement("span");
        series.class = "chart-unnamed";
      }
      return series;
    }
    return {
      width: width,
      height: element.clientHeight,
      cursor: {
        points: { show: false },
        // a move within the slop is a click: no zoom
        drag: { x: true, y: true, uni: FLAT_DRAG, dist: CLICK_SLOP + 1, setScale: false },
        bind: { dblclick: zoomOut, mousedown: startZoom },
      },
      scales: {
        x: { time: false, range: rangeShown(whole(spec.columns.edges), place, "x", false) },
        // the first row of names at the top
        y: {
          range: rangeShown(whole(spec.rows.edges), place, "y", false),
          dir: spec.rows.named ? -1 : 1,
        },
      },
      axes: axes,
      series: [entry(0), entry(1), entry(2)],
      legend: {
        markers: { show: false },
        mount: function (chart, legend) {
          element.chartLegend = legend;
          element.after(legend);
        },
      },
      hooks: { draw: [drawCells(spec)] },
    };
  }
  /* a log axis' ticks: the digits of each power of 10, else even steps over a range that holds
     few of them. uPlot's own start at the range's start: off the digits, or without end from
     just under a power of 10, such as 0.0995 */
  var FEW_TICKS = 3;
  /** @param {number} min @param {number} max @returns {number[]} */
  function logDigits(min, max) {
    /** @type {number[]} */
    var ticks = [];
    // 0 has no first power of 10: the loop would never end
    if (!(min > 0)) return ticks;
    for (var power = Math.floor(Math.log10(min)); power <= Math.ceil(Math.log10(max)); power++) {
      for (var digit = 1; digit < 10; digit++) {
        var tick = Number(digit + "e" + power);  // exact, as a product isn't
        if (tick >= min && tick <= max) ticks.push(tick);
      }
    }
    return ticks;
  }
  /** @param {number} min @param {number} max @returns {number[]} */
  function logTicks(min, max) {
    var ticks = logDigits(min, max);
    if (ticks.length >= FEW_TICKS) return ticks;
    var room = (max - min) / 5;
    var power = Math.pow(10, Math.floor(Math.log10(room)));
    var step = power * (room <= 2 * power ? 2 : room <= 5 * power ? 5 : 10);
    ticks = [];
    for (var index = Math.ceil(min / step); index * step <= max; index++) {
      ticks.push(Number((index * step).toPrecision(12)));
    }
    return ticks;
  }
  /* below the first and from the second, a number is written with a power of 10, such as 1e-8 */
  var SMALL_NUMBER = 0.001;
  var LARGE_NUMBER = 1e12;
  /* uPlot's own texts round to 3 decimals: 0 for 1e-8. As many digits as a number holds, without
     the noise of its sums, such as 0.30000000000000004 */
  var NUMBER_DIGITS = 15;
  var numberFormat = new Intl.NumberFormat(
    navigator.language, { maximumSignificantDigits: NUMBER_DIGITS }
  );
  /** @param {number} number @returns {string} */
  function powerText(number) {
    return number.toExponential(NUMBER_DIGITS - 1).split("e").map(function (part) {
      return numberFormat.format(Number(part));
    }).join("e");
  }
  /* the texts of an axis' numbers: a log axis writes each small or large one with a power of
     10, a linear one all of them or none, so that they compare at a glance */
  /** @param {boolean} log @returns {uPlot.Axis.DynamicValues} */
  function numberTexts(log) {
    return function (chart, splits, axisIndex, space, increment) {
      // null: a tick without a label, as uPlot's filter leaves it
      var largest = splits.reduce(function (most, split) {
        return Math.max(most, Math.abs(split));
      }, 0);
      var texts = splits.map(function (split) {
        if (split === null) return "";
        var size = log ? split : largest;
        return split === 0 || (size >= SMALL_NUMBER && size < LARGE_NUMBER)
          ? numberFormat.format(split) : powerText(split);
      });
      var axis = /** @type {uPlot.Axis} */ (chart.axes[axisIndex]);
      if (axis.side === 2) {
        return log ? texts : textsWithRoom(chart, axis, splits, texts, increment);
      }
      if (widestText(chart, axis, texts) + textMargin(axis) <= widestAxis(chart)) return texts;
      // a narrow page: with powers of 10 where they are shorter, such as 4e8 for 400,000,000
      var powers = splits.map(function (split, index) {
        var text = /** @type {string} */ (texts[index]);
        var power = split ? powerText(split) : text;
        return log && power.length > text.length ? text : power;
      });
      return widestText(chart, axis, powers) < widestText(chart, axis, texts) ? powers : texts;
    };
  }
  /* the texts of a linear axis or of names at the bottom, one in 2 or more once they would
     touch, and none past the edge: uPlot sets its ticks apart whatever their texts. Counted
     from 0 by the ticks' `increment`, so that a move keeps the same */
  /**
   * @param {uPlot} chart @param {uPlot.Axis} axis @param {number[]} splits
   * @param {string[]} texts @param {number} increment @returns {string[]}
   */
  function textsWithRoom(chart, axis, splits, texts, increment) {
    if (splits.length < 2) return texts;
    var first = /** @type {number} */ (splits[0]);
    var second = /** @type {number} */ (splits[1]);
    var scale = /** @type {string} */ (axis.scale);
    var apart = Math.abs(chart.valToPos(second, scale) - chart.valToPos(first, scale));
    var room = widestText(chart, axis, texts) + /** @type {number} */ (axis.gap);
    var every = Math.min(Math.ceil(room / apart), splits.length);
    var left = chart.bbox.left / uPlot.pxRatio;
    return texts.map(function (text, index) {
      var split = /** @type {number} */ (splits[index]);
      if (Math.round(split / increment) % every !== 0) return "";
      // the canvas would cut one past its edge, which then reads as another number
      var end = left + chart.valToPos(split, scale) + widestText(chart, axis, [text]) / 2;
      return end <= chart.width ? text : "";
    });
  }
  /* the names of an axis, each at its index: at the bottom, those that have room */
  /**
   * @param {uPlot} chart @param {number} axisIndex @param {number[]} splits
   * @param {string[]} names @returns {string[]}
   */
  function namesWithRoom(chart, axisIndex, splits, names) {
    var axis = /** @type {uPlot.Axis} */ (chart.axes[axisIndex]);
    var texts = splits.map(function (split) { return names[split] || ""; });
    return axis.side === 2 ? textsWithRoom(chart, axis, splits, texts, 1) : texts;
  }
  /* uPlot leaves out the labels of a log axis that have no room, those of even steps too:
     all of these have some */
  /** @param {uPlot} chart */
  function labelFewTicks(chart) {
    chart.axes.forEach(function (axis) {
      var scale = /** @type {uPlot.Scale} */ (chart.scales[/** @type {string} */ (axis.scale)]);
      if (scale.distr !== 3) return;
      var own = /** @type {uPlot.Axis.Filter} */ (axis.filter);
      axis.filter = function (self, splits, axisIndex, space, increment) {
        var digits = logDigits(
          /** @type {number} */ (scale.min), /** @type {number} */ (scale.max)
        );
        return digits.length < FEW_TICKS ? splits : own(self, splits, axisIndex, space, increment);
      };
    });
  }
  /* the indexes of `count` names that an axis shows from `min` to `max` */
  /** @param {number} count @param {number} min @param {number} max @returns {number[]} */
  function indexesWithin(count, min, max) {
    /** @type {number[]} */
    var indexes = [];
    for (var index = Math.max(0, Math.ceil(min)); index < count && index <= max; index++) {
      indexes.push(index);
    }
    return indexes;
  }
  /* a heatmap's data: the ends of its columns, against those of its rows, twice */
  /** @param {HeatmapSpec} spec @returns {uPlot.AlignedData} */
  function heatmapData(spec) {
    var columns = spec.columns.edges;
    var rows = spec.rows.edges;
    if (columns.length === 0 || rows.length === 0) return [[], [], []];
    var ends = [/** @type {number} */ (rows[0]), /** @type {number} */ (rows[rows.length - 1])];
    return [
      [/** @type {number} */ (columns[0]), /** @type {number} */ (columns[columns.length - 1])],
      ends,
      ends,
    ];
  }
  /* the index of the cell of `edges` that holds `value`: its start, not its end, but the
     last one's; -1 outside them (see `HeatmapGrid.cell_at`) */
  /** @param {number[]} edges @param {number} value */
  function edgeIndex(edges, value) {
    var last = edges.length - 1;
    if (last < 1 || !(value >= /** @type {number} */ (edges[0]) && value <= /** @type {number} */ (edges[last]))) {
      return -1;
    }
    var index = 0;
    while (index < last - 1 && value >= /** @type {number} */ (edges[index + 1])) index++;
    return index;
  }
  /* the column and the row of the cell under the cursor; null off the cells */
  /** @param {uPlot} chart @param {HeatmapSpec} spec @returns {[number, number] | null} */
  function cellAt(chart, spec) {
    var left = chart.cursor.left;
    var top = chart.cursor.top;
    if (left === undefined || top === undefined || left < 0 || top < 0) return null;
    var column = edgeIndex(spec.columns.edges, chart.posToVal(left, "x"));
    var row = edgeIndex(spec.rows.edges, chart.posToVal(top, "y"));
    return column < 0 || row < 0 ? null : [column, row];
  }
  /* the room around a value written in its cell, in CSS pixels */
  var CELL_TEXT_MARGIN = 2;
  /* a heatmap's cells, in the plot, each in its color; with `inks`, the value of each that
     fits written in it, in the ticks' font */
  /** @param {HeatmapSpec} spec */
  function drawCells(spec) {
    /** @param {uPlot} chart */
    return function (chart) {
      var context = chart.ctx;
      var box = chart.bbox;  // the plot, in the canvas' pixels
      var xs = spec.columns.edges.map(function (edge) { return chart.valToPos(edge, "x", true); });
      var ys = spec.rows.edges.map(function (edge) { return chart.valToPos(edge, "y", true); });
      context.save();
      context.beginPath();
      context.rect(box.left, box.top, box.width, box.height);
      context.clip();
      var xAxis = /** @type {uPlot.Axis} */ (chart.axes[0]);
      context.font = /** @type {[string, number]} */ (/** @type {unknown} */ (xAxis.font))[0];
      context.textAlign = "center";
      context.textBaseline = "middle";
      var margin = CELL_TEXT_MARGIN * uPlot.pxRatio;
      var inks = spec.inks;
      spec.colors.forEach(function (row, rowIndex) {
        var top = /** @type {number} */ (ys[rowIndex]);
        var bottom = /** @type {number} */ (ys[rowIndex + 1]);
        row.forEach(function (color, columnIndex) {
          if (color === null) return;  // an empty cell
          var left = /** @type {number} */ (xs[columnIndex]);
          var right = /** @type {number} */ (xs[columnIndex + 1]);
          var cell = {
            x: Math.min(left, right), y: Math.min(top, bottom),
            width: Math.abs(right - left), height: Math.abs(bottom - top),
          };
          if (cell.x > box.left + box.width || cell.x + cell.width < box.left) return;
          if (cell.y > box.top + box.height || cell.y + cell.height < box.top) return;
          context.fillStyle = color;
          context.fillRect(cell.x, cell.y, cell.width, cell.height);
          if (inks === undefined) return;
          var text = /** @type {string[]} */ (spec.texts[rowIndex])[columnIndex] || "";
          var metrics = context.measureText(text);
          var height = metrics.fontBoundingBoxAscent + metrics.fontBoundingBoxDescent;
          if (text === "" || metrics.width + 2 * margin > cell.width || height > cell.height) {
            return;
          }
          context.fillStyle = /** @type {string} */ (/** @type {(string | null)[]} */ (inks[rowIndex])[columnIndex]);
          context.fillText(text, cell.x + cell.width / 2, cell.y + cell.height / 2);
        });
      });
      context.restore();
    };
  }
  /* the width of the widest text of an axis; 0 before uPlot has ticks */
  /** @param {uPlot} chart @param {uPlot.Axis} axis @param {string[] | null} texts */
  function widestText(chart, axis, texts) {
    chart.ctx.font = /** @type {[string, number]} */ (/** @type {unknown} */ (axis.font))[0];
    // in the canvas' pixels
    return (texts || []).reduce(function (width, text) {
      return Math.max(width, chart.ctx.measureText(text).width);
    }, 0) / uPlot.pxRatio;
  }
  /* the room of a vertical axis beside its values: its ticks, and the gap on each side of the
     values, as the axis' label stands beside them */
  /** @param {uPlot.Axis} axis @returns {number} */
  function textMargin(axis) {
    var ticks = /** @type {uPlot.Axis.Ticks} */ (axis.ticks);
    return /** @type {number} */ (ticks.size) + 2 * /** @type {number} */ (axis.gap);
  }
  /* the room a left axis takes: its longest value's, as uPlot gives a bottom one its height */
  /**
   * @param {uPlot} chart @param {string[]} values @param {number} axisIndex
   * @param {number} cycle @returns {number}
   */
  function fittedAxisSize(chart, values, axisIndex, cycle) {
    var axis = /** @type {uPlot.Axis} */ (chart.axes[axisIndex]);
    // uPlot asks again as the ticks settle: the room of the first ask stays
    var known = /** @type {{_size?: number}} */ (/** @type {unknown} */ (axis))._size;
    if (cycle > 1 && known !== undefined) return known;
    return Math.ceil(textMargin(axis) + widestText(chart, axis, values));
  }
  /* the room of a vertical axis of numbers: uPlot's own, or more for long ones, up to a share
     of the chart, so that two axes leave the plot half of a phone's width */
  var AXIS_SIZE = 50;
  var AXIS_SHARE = 0.25;
  /** @param {uPlot} chart @returns {number} */
  function widestAxis(chart) {
    // no width yet when uPlot first asks
    return Math.max(AXIS_SIZE, (chart.width || 0) * AXIS_SHARE);
  }
  /* it narrows only with the chart: the plot would shift under a drag each time a long number
     comes and goes */
  /**
   * @param {uPlot} chart @param {string[]} values @param {number} axisIndex
   * @param {number} cycle @returns {number}
   */
  function numberAxisSize(chart, values, axisIndex, cycle) {
    var axis = /** @type {{_size?: number}} */ (/** @type {unknown} */ (chart.axes[axisIndex]));
    var known = axis._size || 0;
    var size = Math.max(AXIS_SIZE, known, fittedAxisSize(chart, values, axisIndex, cycle));
    return Math.min(size, widestAxis(chart));
  }
  /* a series' values sent by its own points, such as its bars' bases, by the rows of the chart:
     undefined where the series has no point */
  /** @param {uPlot} chart @param {number} seriesIndex @param {number[]} values */
  function byRow(chart, seriesIndex, values) {
    var ys = /** @type {(number | null | undefined)[]} */ (chart.data[seriesIndex]);
    var next = 0;
    return ys.map(function (y) { return y === undefined ? undefined : values[next++]; });
  }
  /* uPlot's bars of a bar series: its bar in the group at each x, by its left edge, from
     the offsets of the server; stacked, each from its base */
  /**
   * @param {ChartSeriesSpec} series @param {number[] | undefined} bases
   * @returns {uPlot.Series.PathBuilder}
   */
  function barPaths(series, bases) {
    /** @type {uPlot.Series.BarsPathBuilderDisplay} */
    var disp = {
      x0: {
        unit: 1,
        values: function (chart) {
          return xs(chart).map(function (x) { return x + series.offset - series.width / 2; });
        },
      },
      size: {
        unit: 1,
        values: function (chart) {
          return xs(chart).map(function () { return series.width; });
        },
      },
    };
    if (bases !== undefined) {
      var own = bases;
      /** @param {uPlot} chart @param {number} seriesIndex */
      var starts = function (chart, seriesIndex) {
        return byRow(chart, seriesIndex, own).map(function (base) {
          return base === undefined ? null : base;
        });
      };
      disp.y0 = { unit: 1, values: starts };
      disp.y1 = {
        unit: 1,
        values: function (chart, seriesIndex) {
          var values = /** @type {uPlot.AlignedData[number]} */ (chart.data[seriesIndex]);
          return starts(chart, seriesIndex).map(function (base, at) {
            var value = values[at];
            return base === null || value === null || value === undefined ? null : base + value;
          });
        },
      };
    }
    var bars = /** @type {uPlot.Series.BarsPathBuilderFactory} */ (uPlot.paths.bars)({ disp: disp });
    var boxes = boxPaths(function (x) {
      var start = x + series.offset - series.width / 2;
      return [start, start + series.width];
    }, bases);
    return function (chart, seriesIndex, first, last) {
      // uPlot's are at most as wide as the room between two x: none, for bars at the same x
      var paths = hasRepeatedX(chart, seriesIndex) ? boxes : bars;
      return paths(chart, seriesIndex, first, last);
    };
  }
  /* whether two points of a series, gaps included, have the same x */
  /** @param {uPlot} chart @param {number} seriesIndex */
  function hasRepeatedX(chart, seriesIndex) {
    var ys = /** @type {(number | null | undefined)[]} */ (chart.data[seriesIndex]);
    var all = xs(chart);
    // the rows of an x start with the series' points at it (see `joinPoints`)
    return ys.some(function (y, at) {
      return at > 0 && y !== undefined && ys[at - 1] !== undefined && all[at] === all[at - 1];
    });
  }
  /* a histogram's bins, each from its x to its end. uPlot's bars take a width for all, at most
     the room between two x */
  /**
   * @param {number[]} ends @param {number[] | undefined} bases
   * @returns {uPlot.Series.PathBuilder}
   */
  function binPaths(ends, bases) {
    return function (chart, seriesIndex, first, last) {
      var endAt = byRow(chart, seriesIndex, ends);
      var boxes = boxPaths(function (x, at) {
        return [x, /** @type {number} */ (endAt[at])];
      }, bases);
      return boxes(chart, seriesIndex, first, last);
    };
  }
  /* a rectangle for each point of a series, across what `across` gives for its x and its row,
     from its base (0, the bottom of a log axis, or stacked, its own) to its top */
  /**
   * @param {(x: number, at: number) => ChartRange} across @param {number[] | undefined} bases
   * @returns {uPlot.Series.PathBuilder}
   */
  function boxPaths(across, bases) {
    return function (chart, seriesIndex) {
      var baseAt = bases === undefined ? null : byRow(chart, seriesIndex, bases);
      var series = /** @type {uPlot.Series} */ (chart.series[seriesIndex]);
      var key = /** @type {string} */ (series.scale);
      var scale = /** @type {uPlot.Scale} */ (chart.scales[key]);
      var bottom = scale.distr === 3 ? /** @type {number} */ (scale.min) : 0;
      var isUpright = /** @type {uPlot.Scale} */ (chart.scales.x).ori !== 1;
      var values = /** @type {uPlot.AlignedData[number]} */ (chart.data[seriesIndex]);
      var path = new Path2D();
      xs(chart).forEach(function (x, at) {
        var value = values[at];
        if (value === null || value === undefined) return;
        var range = across(x, at);
        var base = baseAt === null ? bottom : /** @type {number} */ (baseAt[at]);
        // in the canvas' pixels: across the x, along the y
        var start = chart.valToPos(range[0], "x", true);
        var stop = chart.valToPos(range[1], "x", true);
        var low = chart.valToPos(base, key, true);
        // on a log axis, the base is the bottom of the plot, not a value to add
        var high = chart.valToPos(baseAt === null ? value : base + value, key, true);
        var span = [Math.min(start, stop), Math.abs(stop - start)];
        var along = [Math.min(low, high), Math.abs(high - low)];
        var box = isUpright ? span.concat(along) : along.concat(span);
        path.rect(
          /** @type {number} */ (box[0]), /** @type {number} */ (box[2]),
          /** @type {number} */ (box[1]), /** @type {number} */ (box[3])
        );
      });
      return { stroke: path, fill: path, clip: undefined, flags: 0 };
    };
  }
  /* a line's points in the order of its data, by their rows, when its x are not ascending: uPlot
     takes the rows by ascending x. Read at each use: a chart moved takes new points */
  /** @param {ChartSpec} spec @param {number} seriesIndex the chart's: the x is at 0 */
  function orderOf(spec, seriesIndex) {
    return spec.orders === undefined ? undefined : spec.orders[seriesIndex - 1];
  }
  /* a line, without what is out of the plot. One whose x are ascending has uPlot's own gaps, and
     goes where uPlot's goes. One whose x are not, such as a closed curve, is joined in the order of
     its data. uPlot would join its points by x, and cut its gaps out of the plot's
     whole height, with the other parts of the line there. Its parts stay in `drawn` for its dots,
     which uPlot asks for at each drawing, also of the same paths */
  /**
   * @param {ChartSpec} spec @param {ChartSeriesSpec} series @param {{parts: LinePart[]}} drawn
   * @returns {uPlot.Series.PathBuilder}
   */
  function linePaths(spec, series, drawn) {
    // a step line: each value held until the next point; its fill, a step area
    var sorted = series.step
      ? /** @type {uPlot.Series.SteppedPathBuilderFactory} */ (uPlot.paths.stepped)({ align: 1 })
      : /** @type {uPlot.Series.LinearPathBuilderFactory} */ (uPlot.paths.linear)();
    return function (chart, seriesIndex, first, last) {
      var dash = /** @type {uPlot.Series} */ (chart.series[seriesIndex]).dash || [];
      var order = orderOf(spec, seriesIndex);
      if (order === undefined) {
        var paths = sorted(chart, seriesIndex, first, last);
        if (paths === null) return paths;
        // uPlot's gaps and clip, but its line within the plot only
        var line = sortedLine(chart, seriesIndex, first, last, series.step);
        paths.stroke = new Path2D();
        addTrimmed(paths.stroke, chart.bbox, line, dash);
        if (series.fill) {
          var key = /** @type {string} */ (
            /** @type {uPlot.Series} */ (chart.series[seriesIndex]).scale
          );
          paths.fill = new Path2D();
          addArea(paths.fill, chart.bbox, line, Math.round(areaBase(chart, key)));
        }
        return paths;
      }
      var parts = lineParts(chart, seriesIndex, order, series.step);
      drawn.parts = parts;
      return {
        stroke: partsPath(chart, parts, dash),
        fill: series.fill ? areaPath(chart, seriesIndex, parts) : null,
        clip: undefined, flags: 0,
      };
    };
  }
  /* the gap that ends a line: its first row, and the row of the last point before it */
  /** @param {(number | null | undefined)[]} ys */
  function lastGap(ys) {
    var start = -1;
    var point = ys.length - 1;
    // undefined: an x of another series alone
    for (; point >= 0 && (ys[point] === null || ys[point] === undefined); point--) {
      if (ys[point] === null) start = point;
    }
    return start < 0 || point < 0 ? null : { point: point, start: start };
  }
  /* where the area under a line ends, in the canvas' pixels: at 0, or the bottom of a log axis */
  /** @param {uPlot} chart @param {string} key its scale's */
  function areaBase(chart, key) {
    var scale = /** @type {uPlot.Scale} */ (chart.scales[key]);
    return chart.valToPos(
      scale.distr === 3 ? /** @type {number} */ (scale.min) : 0, key, true
    );
  }
  /** @typedef {{row: number, points: [number, number][]}} LinePart */
  /* the parts of a line between its gaps, in the canvas' pixels: the corners it goes through, and
     its last point's row. A gap no wider than a pixel is crossed, as in `drawnGaps` */
  /**
   * @param {uPlot} chart @param {number} seriesIndex @param {number[]} order
   * @param {boolean} step @returns {LinePart[]}
   */
  function lineParts(chart, seriesIndex, order, step) {
    var ys = /** @type {(number | null)[]} */ (chart.data[seriesIndex]);
    var key = /** @type {string} */ (/** @type {uPlot.Series} */ (chart.series[seriesIndex]).scale);
    /** @type {LinePart[]} */
    var parts = [];
    /** @type {LinePart | null} */
    var part = null;
    var isInGap = false;
    order.forEach(function (row) {
      var y = ys[row];
      var x = chart.valToPos(/** @type {number} */ (xs(chart)[row]), "x", true);
      var last = part === null ? undefined : part.points[part.points.length - 1];
      if (y === null || y === undefined) {
        // a step line holds its value up to the gap, as on the other backends
        if (step && last !== undefined && !isInGap) last = [x, last[1]];
        if (step && part !== null && last !== undefined && !isInGap) part.points.push(last);
        isInGap = true;
        return;
      }
      var at = chart.valToPos(y, key, true);
      if (part === null || last === undefined
        || (isInGap && Math.hypot(x - last[0], at - last[1]) > uPlot.pxRatio)) {
        part = { row: row, points: [] };
        parts.push(part);
      } else if (step) {
        part.points.push([x, last[1]]);
      }
      part.points.push([x, at]);
      part.row = row;
      isInGap = false;
    });
    return parts;
  }
  /* the corners of a line whose x are ascending, in the canvas' pixels, as uPlot's path goes through
     them: over the gaps too, which its clip hides */
  /**
   * @param {uPlot} chart @param {number} seriesIndex @param {number} first @param {number} last
   * @param {boolean} step @returns {[number, number][]}
   */
  function sortedLine(chart, seriesIndex, first, last, step) {
    var ys = /** @type {(number | null | undefined)[]} */ (chart.data[seriesIndex]);
    var key = /** @type {string} */ (/** @type {uPlot.Series} */ (chart.series[seriesIndex]).scale);
    /** @param {number} y */
    function placeOf(y) { return Math.round(chart.valToPos(y, key, true)); }
    /** @param {number} row */
    function isEmpty(row) { return ys[row] === null || ys[row] === undefined; }
    // from its own first point to its last, as uPlot: other series can have more x
    while (first < last && isEmpty(first)) first++;
    while (last > first && isEmpty(last)) last--;
    if (!step && last - first >= 4 * chart.bbox.width) {
      return mergedLine(chart, ys, first, last, placeOf);
    }
    /** @type {[number, number][]} */
    var points = [];
    for (var row = first; row <= last; row++) {
      var y = ys[row];
      if (y === null || y === undefined) continue;
      var x = pixelAt(chart, row);
      var before = points[points.length - 1];
      if (step && before !== undefined) points.push([x, before[1]]);
      points.push([x, placeOf(y)]);
    }
    var end = points[points.length - 1];
    var gap = step ? lastGap(ys) : null;
    if (gap !== null && end !== undefined) points.push([pixelAt(chart, gap.start), end[1]]);
    return points;
  }
  /* the corners of a line with many points per pixel, as uPlot merges them: those of a column of
     pixels into its first point, its lowest, its highest and its last. A gap can start a column */
  /**
   * @param {uPlot} chart @param {(number | null | undefined)[]} ys
   * @param {number} first @param {number} last @param {(y: number) => number} placeOf
   * @returns {[number, number][]}
   */
  function mergedLine(chart, ys, first, last, placeOf) {
    /** @type {[number, number][]} */
    var points = [];
    /** @type {number[]} */
    var places = [];  // of the column's points along the y
    var x = 0;
    var next = -Infinity;  // the x value where the next column starts
    function endColumn() {
      var start = places[0];
      var end = places[places.length - 1];
      if (start === undefined || end === undefined) return;
      points.push([x, start]);
      // an axis' values go up as its pixels go down
      [Math.max.apply(null, places), Math.min.apply(null, places)].forEach(function (edge) {
        if (edge !== start && edge !== end) points.push([x, edge]);
      });
      if (places.length > 1) points.push([x, end]);
    }
    for (var row = first; row <= last; row++) {
      if (/** @type {number} */ (xs(chart)[row]) >= next) {
        endColumn();
        places = [];
        x = pixelAt(chart, row);
        next = chart.posToVal(x + 1, "x", true);
      }
      var y = ys[row];
      if (y !== null && y !== undefined) places.push(placeOf(y));
    }
    endColumn();
    return points;
  }
  /* a line through its parts */
  /** @param {uPlot} chart @param {LinePart[]} parts @param {number[]} dash */
  function partsPath(chart, parts, dash) {
    var path = new Path2D();
    parts.forEach(function (part) { addTrimmed(path, chart.bbox, part.points, dash); });
    return path;
  }
  /* a line added to a path without what is out of the plot: the canvas makes each dash of a line,
     those out of sight too, and a line zoomed a thousand times has tens of thousands. It draws a
     line zoomed ten million times in part only, or not at all: its places are too large. Each piece
     starts with a whole pattern of dashes, where the line drawn by uPlot has one: between two
     points, the dashes stay in place as the plot moves */
  /**
   * @param {Path2D} path @param {uPlot.BBox} box @param {[number, number][]} points
   * @param {number[]} dash
   */
  function addTrimmed(path, box, points, dash) {
    var margin = 4 * uPlot.pxRatio;  // past the line's width
    var lows = [box.left - margin, box.top - margin];
    var highs = [box.left + box.width + margin, box.top + box.height + margin];
    var pattern = dash.reduce(function (sum, length) { return sum + length; }, 0);
    /** @param {number} index */
    function pointAt(index) { return /** @type {[number, number]} */ (points[index]); }
    /* a point of the segment that ends at `index`, by its share of the segment */
    /** @param {number} index @param {number} share @returns {[number, number]} */
    function along(index, share) {
      var from = pointAt(index - 1);
      var to = pointAt(index);
      return [from[0] + share * (to[0] - from[0]), from[1] + share * (to[1] - from[1])];
    }
    var length = 0;  // of the line, up to the segment
    var isDrawn = false;
    for (var index = 1; index < points.length; index++) {
      var from = pointAt(index - 1);
      var to = pointAt(index);
      var size = Math.hypot(to[0] - from[0], to[1] - from[1]);
      // the shares of the segment where it comes into the plot, and leaves it
      var enter = 0;
      var leave = 1;
      for (var side = 0; side < 2; side++) {
        var start = /** @type {number} */ (from[side]);
        var move = /** @type {number} */ (to[side]) - start;
        var low = /** @type {number} */ (lows[side]) - start;
        var high = /** @type {number} */ (highs[side]) - start;
        if (move === 0) {
          if (low > 0 || high < 0) leave = -1;  // past a side
        } else {
          enter = Math.max(enter, Math.min(low / move, high / move));
          leave = Math.min(leave, Math.max(low / move, high / move));
        }
      }
      if (enter <= leave) {
        // back to the start of a pattern: out of the plot too, even before the segment
        var back = pattern > 0 && size > 0 ? (length + enter * size) % pattern / size : 0;
        if (!isDrawn) path.moveTo.apply(path, along(index, enter - back));
        path.lineTo.apply(path, along(index, leave));
      }
      isDrawn = enter <= leave && leave === 1;
      length += size;
    }
  }
  /* the area between a line and its base added to a path, without what is out of the plot, as
     `addTrimmed` does for the line: cut at each side of the plot in turn */
  /**
   * @param {Path2D} path @param {uPlot.BBox} box @param {[number, number][]} line
   * @param {number} base
   */
  function addArea(path, box, line, base) {
    var start = line[0];
    var end = line[line.length - 1];
    if (start === undefined || end === undefined) return;
    var margin = 4 * uPlot.pxRatio;
    /** @type {[number, number][]} */
    var outline = [[start[0], base]];
    outline = outline.concat(line, [[end[0], base]]);
    // the axis of each side, its place, and which way the plot is
    [
      [0, box.left - margin, 1], [0, box.left + box.width + margin, -1],
      [1, box.top - margin, 1], [1, box.top + box.height + margin, -1],
    ].forEach(function (side) {
      var axis = /** @type {0 | 1} */ (side[0]);
      var place = /** @type {number} */ (side[1]);
      var way = /** @type {number} */ (side[2]);
      /** @type {[number, number][]} */
      var kept = [];
      outline.forEach(function (point, index) {
        var before = outline[index === 0 ? outline.length - 1 : index - 1];
        if (before === undefined) return;
        var isIn = (point[axis] - place) * way >= 0;
        if (isIn !== (before[axis] - place) * way >= 0) {
          var share = (place - before[axis]) / (point[axis] - before[axis]);
          kept.push([
            before[0] + share * (point[0] - before[0]), before[1] + share * (point[1] - before[1]),
          ]);
        }
        if (isIn) kept.push(point);
      });
      outline = kept;
    });
    var corner = outline[0];
    if (corner === undefined) return;
    path.moveTo(corner[0], corner[1]);
    outline.forEach(function (point) { path.lineTo(point[0], point[1]); });
    // not `closePath`, which takes longer the more the path holds
    path.lineTo(corner[0], corner[1]);
  }
  /* the most outlines that the area of a line has: the canvas takes a time that grows with the
     square of those that cross */
  var MAX_OUTLINES = 1000;
  /* the area between a line that turns back many times and its base: how far the line goes from the
     base, on each side of it, in each column of pixels */
  /** @param {uPlot.BBox} box @param {LinePart[]} parts @param {number} base */
  function columnsArea(box, parts, base) {
    var margin = 4 * uPlot.pxRatio;
    var left = Math.floor(box.left - margin);
    var count = Math.ceil(box.width + 2 * margin);
    /** @param {number} y */
    function within(y) {
      return Math.max(box.top - margin, Math.min(box.top + box.height + margin, y));
    }
    var floor = within(base);
    var tops = new Float64Array(count).fill(floor);
    var bottoms = new Float64Array(count).fill(floor);
    /** @param {number} column @param {number} y */
    function reach(column, y) {
      if (y < /** @type {number} */ (tops[column])) tops[column] = y;
      if (y > /** @type {number} */ (bottoms[column])) bottoms[column] = y;
    }
    parts.forEach(function (part) {
      for (var index = 1; index < part.points.length; index++) {
        var from = /** @type {[number, number]} */ (part.points[index - 1]);
        var to = /** @type {[number, number]} */ (part.points[index]);
        if (from[0] > to[0]) {
          var swapped = from;
          from = to;
          to = swapped;
        }
        var start = Math.max(from[0] - left, 0);
        var end = Math.min(to[0] - left, count);
        if (start > end || start >= count) continue;
        var slope = to[0] === from[0] ? 0 : (to[1] - from[1]) / (to[0] - from[0]);
        var y = slope === 0 ? from[1] : from[1] + (start + left - from[0]) * slope;
        reach(Math.floor(start), y);
        for (var column = Math.floor(start) + 1; column < end; column++) {
          y = from[1] + (column + left - from[0]) * slope;
          reach(column - 1, y);  // at the side between the two columns
          reach(column, y);
        }
        // the column before an end at a column's side, which has no width in the next one
        reach(Math.max(Math.floor(start), Math.ceil(end) - 1), slope === 0
          ? to[1] : from[1] + (end + left - from[0]) * slope);
      }
    });
    var path = new Path2D();
    for (var place = 0; place < count; place++) {
      var top = within(/** @type {number} */ (tops[place]));
      var bottom = within(/** @type {number} */ (bottoms[place]));
      if (top < bottom) path.rect(left + place, top, 1, bottom - top);
    }
    return path;
  }
  /* the area between a line whose x turn back and 0, or the bottom of a log axis: an outline for each
     run of points whose x don't turn back, all toward the right. The canvas paints them by their
     winding: the area below a closed curve would cancel out in the order of the line */
  /** @param {uPlot} chart @param {number} seriesIndex @param {LinePart[]} parts */
  function areaPath(chart, seriesIndex, parts) {
    var key = /** @type {string} */ (/** @type {uPlot.Series} */ (chart.series[seriesIndex]).scale);
    var base = areaBase(chart, key);
    var path = new Path2D();
    /** @type {[number, number][][]} */
    var runs = [];
    /** @param {[number, number][]} run */
    function close(run) {
      var start = /** @type {[number, number]} */ (run[0]);
      var end = /** @type {[number, number]} */ (run[run.length - 1]);
      if (start[0] > end[0]) run.reverse();
      runs.push(run);
    }
    parts.forEach(function (part) {
      /** @type {[number, number][]} */
      var run = [];
      var side = 0;
      part.points.forEach(function (point) {
        var before = run[run.length - 1];
        var next = before === undefined ? 0 : Math.sign(point[0] - before[0]);
        if (before !== undefined && next !== 0 && side !== 0 && next !== side) {
          close(run);
          run = [before];
        }
        if (next !== 0) side = next;
        run.push(point);
      });
      close(run);
    });
    if (runs.length > MAX_OUTLINES) return columnsArea(chart.bbox, parts, base);
    runs.forEach(function (run) { addArea(path, chart.bbox, run, base); });
    return path;
  }
  /* the last rows of the parts that a line can't show, narrower and lower than a pixel (see
     `lonePoints`) */
  /** @param {LinePart[]} parts @returns {number[] | null} */
  function lonePartRows(parts) {
    var rows = parts.filter(function (part) {
      return [0, 1].every(function (axis) {
        var low = Infinity;
        var high = -Infinity;
        part.points.forEach(function (point) {
          low = Math.min(low, /** @type {number} */ (point[axis]));
          high = Math.max(high, /** @type {number} */ (point[axis]));
        });
        return high - low <= uPlot.pxRatio;
      });
    }).map(function (part) { return part.row; });
    return rows.length === 0 ? null : rows;
  }
  /* each segment of a line in the order of its data, by the rows of its two points; also from a
     point to a gap with `toGaps`, where a step line still holds its value */
  /**
   * @param {uPlot} chart @param {number} seriesIndex @param {number[]} order
   * @param {boolean} toGaps
   * @param {(from: number, to: number) => void} visit
   */
  function forEachSegment(chart, seriesIndex, order, toGaps, visit) {
    var ys = /** @type {(number | null)[]} */ (chart.data[seriesIndex]);
    for (var at = 1; at < order.length; at++) {
      var from = /** @type {number} */ (order[at - 1]);
      var to = /** @type {number} */ (order[at]);
      if (ys[from] !== null && (toGaps || ys[to] !== null)) visit(from, to);
    }
  }
  /* each value that a step line whose x are ascending holds up to a gap, by the rows of its point
     and of the gap */
  /**
   * @param {uPlot} chart @param {number} seriesIndex
   * @param {(from: number, to: number) => void} visit
   */
  function forEachHold(chart, seriesIndex, visit) {
    var last = -1;
    /** @type {(number | null | undefined)[]} */ (chart.data[seriesIndex]).forEach(
      function (y, row) {
        if (y === undefined) return;  // an x of another series alone
        if (y === null && last >= 0) visit(last, row);
        last = y === null ? -1 : row;
      }
    );
  }
  /* the scale of a series' y: its axis' */
  /** @param {{on_y2?: boolean}} item @returns {"y" | "y2"} */
  function yScale(item) {
    return item.on_y2 ? "y2" : "y";
  }
  /* a time axis' legend, by how precise its times are (uPlot's `fmtDate`) */
  /** @type {Record<NonNullable<ChartAxisSpec["time"]>, string>} */
  var TIME_FORMATS = {
    day: "{YYYY}-{MM}-{DD}", minute: "{YYYY}-{MM}-{DD} {HH}:{mm}",
    second: "{YYYY}-{MM}-{DD} {HH}:{mm}:{ss}",
  };
  /* a time of a time axis, seconds since 1970, as a date uPlot shows in UTC */
  /** @param {number} seconds */
  function utcDate(seconds) {
    return uPlot.tzDate(new Date(seconds * 1e3), "Etc/UTC");
  }
  /* the dot at the cursor of each series, as uPlot's own: hidden on a stacked bar, whose bar
     ends past the values before it, and on a bin, which has no point */
  /** @param {ChartSpec} spec @returns {(chart: uPlot, seriesIndex: number) => HTMLElement} */
  function cursorPoint(spec) {
    return function (chart, seriesIndex) {
      var point = document.createElement("div");
      point.className = "u-cursor-pt";
      var series = spec.series[seriesIndex - 1];
      point.hidden =
        series !== undefined && (series.bases !== undefined || series.kind === "histogram");
      if (isTriangles(series, seriesIndex - 1)) {
        point.style.borderRadius = "0";
        point.style.clipPath = "polygon(0 0, 100% 0, 50% 100%)";
      }
      return point;
    };
  }
  /* its size: the points', as uPlot's own, which covers a circle and its ring; as much over a
     triangle */
  /** @param {ChartSpec} spec @returns {(chart: uPlot, seriesIndex: number) => number} */
  function cursorPointSize(spec) {
    return function (chart, seriesIndex) {
      var points = /** @type {uPlot.Series} */ (chart.series[seriesIndex]).points;
      var size = /** @type {{size: number}} */ (points).size;
      var isTriangle = isTriangles(spec.series[seriesIndex - 1], seriesIndex - 1);
      return isTriangle ? size * TRIANGLE_SIDE : size;
    };
  }
  /* the x that a series' own points were sent at */
  /** @param {ChartSpec} spec @param {number} index */
  function ownXs(spec, index) {
    if (spec.data !== undefined) return spec.data[0];
    var pair = /** @type {uPlot.AlignedData} */ (/** @type {uPlot.AlignedData[]} */ (spec.pairs)[index]);
    return pair[0];
  }
  /* the x of a chart's points */
  /** @param {uPlot} chart @returns {number[]} */
  function xs(chart) {
    return /** @type {number[]} */ (chart.data[0]);
  }
  /* keeps the range that a scale gets, and returns what gives it: uPlot sets the x range
     before the y ones, which fit what it shows */
  /** @param {uPlot.Scale} scale @returns {() => [number, number]} */
  function keepRange(scale) {
    /** @type {[number, number]} */
    var shown = [-Infinity, Infinity];
    var fit = /** @type {uPlot.Range.Function} */ (rangeFunction(scale));
    /** @type {uPlot.Range.Function} */
    var keep = function (chart, min, max, key) {
      var range = fit(chart, min, max, key);
      shown = [/** @type {number} */ (range[0]), /** @type {number} */ (range[1])];
      return range;
    };
    scale.range = keep;
    return function () { return shown; };
  }
  /* the lowest bar or bin of a log axis that the x range shows, even in part; Infinity without
     any. uPlot's own lowest value takes in the lines, and leaves out a bar whose middle is out */
  /**
   * @param {uPlot} chart @param {ChartSpec} spec @param {"y" | "y2"} key
   * @param {[number, number]} shown
   */
  function lowestBar(chart, spec, key, shown) {
    var lowest = Infinity;
    spec.series.forEach(function (series, index) {
      var isBars = series.kind === "bar" || series.kind === "histogram";
      var drawn = /** @type {uPlot.Series} */ (chart.series[index + 1]);
      if (!isBars || yScale(series) !== key || !drawn.show) return;
      var heights = ownYs(spec, index);
      ownXs(spec, index).forEach(function (x, at) {
        var height = heights[at];
        if (height === null || height === undefined || height <= 0) return;  // not drawn
        var start = series.kind === "bar" ? x + series.offset - series.width / 2 : x;
        var end = series.kind === "bar"
          ? start + series.width : /** @type {number[]} */ (series.ends)[at];
        if (start < shown[1] && /** @type {number} */ (end) > shown[0]) {
          lowest = Math.min(lowest, height);
        }
      });
    });
    return lowest;
  }
  /* the y ranges taking in what reaches into the x range from outside: a histogram's bins, the
     segments of a line whose x are not ascending, and a step line's values held to a gap. uPlot
     fits them to the points in it alone: a zoom past a bin's start leaves its top out, and one
     between two points of a closed curve, a side of it */
  /**
   * @param {ChartSpec} spec @param {Record<string, uPlot.Scale>} scales
   * @param {() => [number, number]} shownXs
   */
  function reachAcross(spec, scales, shownXs) {
    /** @type {number[]} */
    var histograms = [];
    /** @type {number[]} */
    var lines = [];
    spec.series.forEach(function (series, index) {
      if (series.ends !== undefined) histograms.push(index);
      if (series.kind === "line") lines.push(index);
    });
    if (histograms.length === 0 && lines.length === 0) return;
    ["y", "y2"].forEach(function (key) {
      var scale = scales[key];
      if (scale === undefined) return;
      var log = scale.distr === 3;
      var fit = rangeFunction(scale);
      // as `rangeShown`, whose own a scale of lines alone would else get
      var given = fit !== undefined ? fit : fittedRange(log, !log || histograms.length > 0);
      /** @type {uPlot.Range.Function} */
      var reaching = function (chart, min, max, scaleKey) {
        var low = min;
        var high = max;
        var shown = shownXs();
        histograms.forEach(function (index) {
          var series = /** @type {ChartSeriesSpec} */ (spec.series[index]);
          var drawn = /** @type {uPlot.Series} */ (chart.series[index + 1]);
          if (yScale(series) !== key || !drawn.show) return;
          var starts = /** @type {number[]} */ (ownXs(spec, index));
          var heights = ownYs(spec, index);
          var ends = /** @type {number[]} */ (series.ends);
          starts.forEach(function (start, at) {
            var height = heights[at];
            if (height === null || height === undefined) return;  // a gap
            var top = height + (series.bases === undefined ? 0 : series.bases[at] || 0);
            if (log && top <= 0) return;  // not drawn
            if (start >= shown[1] || /** @type {number} */ (ends[at]) <= shown[0]) return;
            low = low === null ? top : Math.min(low, top);
            high = high === null ? top : Math.max(high, top);
          });
        });
        lines.forEach(function (index) {
          var order = orderOf(spec, index + 1);
          var series = /** @type {ChartSeriesSpec} */ (spec.series[index]);
          // not `series.hidden`, which a click in the legend sets after this
          var drawn = /** @type {uPlot.Series} */ (chart.series[index + 1]);
          if (yScale(series) !== key || !drawn.show) return;
          var ys = /** @type {(number | null)[]} */ (chart.data[index + 1]);
          /** @param {number} from @param {number} to */
          function takeIn(from, to) {
            var start = /** @type {number} */ (xs(chart)[from]);
            var end = /** @type {number} */ (xs(chart)[to]);
            if (Math.min(start, end) > shown[1] || Math.max(start, end) < shown[0]) return;
            var first = /** @type {number} */ (ys[from]);
            var after = ys[to];
            var last = after === null || after === undefined ? first : after;  // held to a gap
            low = Math.min(first, last, low === null ? Infinity : low);
            high = Math.max(first, last, high === null ? -Infinity : high);
          }
          if (order !== undefined) forEachSegment(chart, index + 1, order, series.step, takeIn);
          else if (series.step) forEachHold(chart, index + 1, takeIn);
        });
        return fit === undefined && low === null
          ? [null, null] : given(chart, low, high, scaleKey);
      };
      scale.range = reaching;
    });
  }
  /* the x range taking in every point at its end: of points at the same x, uPlot looks for the
     range's end and stops at the first, then neither draws the others nor fits the y ranges to
     them. A range that ends just past them reaches the last. Returns the `setScale` hook that
     puts the end back, once uPlot has found its points: the page and the app read the data's */
  /** @param {Record<string, uPlot.Scale>} scales @returns {(chart: uPlot, key: string) => void} */
  function reachLastPoints(scales) {
    var x = /** @type {uPlot.Scale} */ (scales.x);
    var fit = /** @type {uPlot.Range.Function} */ (rangeFunction(x));
    /** @type {number | null} */
    var end = null;
    x.range = function (chart, min, max, key) {
      var range = fit(chart, min, max, key);
      var high = /** @type {number} */ (range[1]);
      var last = xs(chart).lastIndexOf(high);
      end = last > 0 && xs(chart)[last - 1] === high ? high : null;
      if (end === null) return range;
      return [range[0], high + (Math.abs(high) * Number.EPSILON || Number.MIN_VALUE)];
    };
    return function (chart, key) {
      if (key === "x" && end !== null) chartScales(chart).x.max = end;
    };
  }
  /* the value at a position of the plot, at most the end of its scale: uPlot's own can be past
     it, by the end that `reachLastPoints` gave it */
  /** @param {uPlot} chart @param {number} position @param {string} key */
  function valueAtPosition(chart, position, key) {
    var scale = /** @type {uPlot.Scale} */ (chart.scales[key]);
    return Math.min(chart.posToVal(position, key), /** @type {number} */ (scale.max));
  }
  /* the y that a series' own points were sent at, null at a gap */
  /** @param {ChartSpec} spec @param {number} index @returns {(number | null | undefined)[]} */
  function ownYs(spec, index) {
    if (spec.data !== undefined) return /** @type {(number | null)[]} */ (spec.data[index + 1]);
    var pair = /** @type {uPlot.AlignedData} */ (/** @type {uPlot.AlignedData[]} */ (spec.pairs)[index]);
    return /** @type {(number | null)[]} */ (pair[1]);
  }
  /* a scale's range, which this script gives as a function, if any */
  /** @param {uPlot.Scale} scale */
  function rangeFunction(scale) {
    return /** @type {uPlot.Range.Function | undefined} */ (scale.range);
  }
  /* a scale's range, uPlot's own unless given, widened to `values`; as given without any */
  /**
   * @param {uPlot.Range.Function | undefined} range @param {number[]} values
   * @param {boolean} log @param {boolean} padded
   * @returns {uPlot.Range.Function | undefined}
   */
  function rangeWith(range, values, log, padded) {
    if (values.length === 0) return range;
    var given = range !== undefined ? range : fittedRange(log, padded);
    var low = Math.min.apply(null, values);
    var high = Math.max.apply(null, values);
    return function (chart, min, max, key) {
      // no data: the lines alone
      return given(
        chart,
        min === null ? low : Math.min(min, low),
        max === null ? high : Math.max(max, high),
        key
      );
    };
  }
  /* an x range as given, from the data's own x when it is alone: uPlot widens it first, by its
     size or by 1,000 days, where a bar or a bin has a width of its own. An x too large to hold
     that width (2 ** 53) keeps uPlot's range: one of no length draws nothing */
  /** @param {uPlot.Range.Function} range @returns {uPlot.Range.Function} */
  function rangeOfLoneX(range) {
    return function (chart, min, max, key) {
      var all = xs(chart);
      var first = /** @type {number} */ (all[0]);
      var isLone = all.length > 0 && first === all[all.length - 1];
      if (isLone) {
        var ends = range(chart, first, first, key);
        if (ends[0] !== ends[1]) return ends;
      }
      return range(chart, min, max, key);
    };
  }
  /* the last power of 10 under a value, never the value itself (see `ChartView.log_base`) */
  /** @param {number} value */
  function powerUnder(value) {
    var power = Math.ceil(Math.log10(value)) - 1;
    // the log of a power of 10 can round past it
    return Math.pow(10, Math.pow(10, power) < value ? power : power - 1);
  }
  /* uPlot's own range of a scale, fitting its values */
  /** @param {boolean} log @param {boolean} padded @returns {uPlot.Range.Function} */
  function fittedRange(log, padded) {
    return function (chart, min, max) {
      // no point: no range, as uPlot's starts at 0
      if (log) return min === null ? [null, null] : uPlot.rangeLog(min, max, 10, padded);
      return padded || min === max ? uPlot.rangeNum(min, max, 0.1, true) : [min, max];
    };
  }
  /* a scale's range at its axis' bounds (see `Axis.bounded`); as given without any. A
     bound past the other end leaves a unit on its side, a power of 10 on a log axis */
  /**
   * @param {uPlot.Range.Function | undefined} range @param {ChartAxisSpec} side
   * @param {boolean} padded @returns {uPlot.Range.Function | undefined}
   */
  function rangeBounded(range, side, padded) {
    var minimum = side.minimum;
    var maximum = side.maximum;
    if (minimum === undefined && maximum === undefined) return range;
    var given = range !== undefined ? range : fittedRange(side.log, padded);
    return function (chart, min, max, key) {
      var fitted = given(chart, min, max, key);
      var low = minimum !== undefined ? minimum : /** @type {number} */ (fitted[0]);
      var high = maximum !== undefined ? maximum : /** @type {number} */ (fitted[1]);
      if (low < high) return [low, high];
      if (maximum === undefined) return [low, side.log ? low * 10 : low + 1];
      return [side.log ? high / 10 : high - 1, high];
    };
  }
  /* a scale's range: the region's that `place` shows, as it is, else as given, or uPlot's
     own */
  /**
   * @param {uPlot.Range.Function | undefined} range @param {{region: ChartRegion}} place
   * @param {"x" | "y" | "y2"} axis @param {boolean} log @returns {uPlot.Range.Function}
   */
  function rangeShown(range, place, axis, log) {
    // uPlot's own pads a linear y alone, and fits a log axis to powers of 10
    var fit = fittedRange(log, !log && axis !== "x");
    return function (chart, min, max, key) {
      var shown = place.region[axis];
      if (shown !== null) return [shown[0], shown[1]];
      if (range !== undefined) return range(chart, min, max, key);
      return min === null ? [null, null] : fit(chart, min, max, key);
    };
  }
  /* where an x of a chart is along its axis, by its index, in the canvas' pixels */
  /** @param {uPlot} chart @param {number} index */
  function pixelAt(chart, index) {
    return Math.round(chart.valToPos(/** @type {number} */ (xs(chart)[index]), "x", true));
  }
  /* whether two x of a chart, by their indexes, are more than a pixel apart */
  /** @param {uPlot} chart @param {number} from @param {number} to */
  function areApart(chart, from, to) {
    return pixelAt(chart, to) - pixelAt(chart, from) > uPlot.pxRatio;
  }
  /* the gaps of a line wider than a pixel, each from its last point before to its first after, in
     the canvas' pixels: one narrower than that would still cut a pixel out, and a long line with
     many of them would fall apart. An x where another series alone has a point (undefined)
     ends no gap. A step line holds its value up to the gap: its gaps start at their own first x. They
     are moved by half the line's width, as uPlot's are, to hide the rise to the next value */
  /** @param {uPlot} chart @param {number} seriesIndex @param {boolean} step */
  function drawnGaps(chart, seriesIndex, step) {
    var shift = step ? uPlot.pxRatio : 0;
    // just out of the plot at most: the canvas clips wrongly by a gap that ends too far away
    var margin = 10 * uPlot.pxRatio;
    var left = chart.bbox.left - margin;
    var right = chart.bbox.left + chart.bbox.width + margin;
    /** @param {number} from @param {number} to */
    function add(from, to) {
      var start = Math.max(pixelAt(chart, from) + shift, left);
      var end = Math.min(pixelAt(chart, to) + shift, right);
      if (start < end) gaps.push([start, end]);  // else out of the plot
    }
    var ys = /** @type {(number | null | undefined)[]} */ (chart.data[seriesIndex]);
    var last = -1;
    var isInGap = false;
    /** @type {uPlot.Series.Gaps} */
    var gaps = [];
    ys.forEach(function (y, index) {
      if (y === null) {
        if (step && !isInGap && last >= 0) last = index;
        isInGap = true;
      }
      if (y === null || y === undefined) return;
      if (isInGap && last >= 0 && areApart(chart, last, index)) {
        add(last, index);
      }
      last = index;
      isInGap = false;
    });
    return gaps;
  }
  /* the points of a line that it can't show, as dots: the last one of each run of points narrower
     than a pixel between two gaps that show (see `drawnGaps`), such as a point alone. By the
     pixels, not by the points: a small gap on each side of a point leaves the line whole. A step
     line's run goes on to the gap after it */
  /**
   * @param {uPlot} chart @param {number} seriesIndex @param {boolean} step
   * @returns {number[] | null}
   */
  function lonePoints(chart, seriesIndex, step) {
    var ys = /** @type {(number | null | undefined)[]} */ (chart.data[seriesIndex]);
    /** @type {number[]} */
    var lone = [];
    var first = -1;
    var last = -1;
    var end = -1;
    var isInGap = false;
    function endRun() {
      if (first >= 0 && !areApart(chart, first, end)) lone.push(last);
    }
    ys.forEach(function (y, index) {
      if (y === null) {
        if (step && !isInGap) end = index;
        isInGap = true;
      }
      if (y === null || y === undefined) return;
      if (first < 0 || (isInGap && areApart(chart, end, index))) {
        endRun();
        first = index;
      }
      last = end = index;
      isInGap = false;
    });
    endRun();
    return lone.length > 0 ? lone : null;
  }
  /* a line's dash pattern, by its style, in CSS pixels: a series' or a reference line's */
  /** @type {Record<LineStyleName, number[]>} */
  var LINE_DASHES = { solid: [], dashed: [6, 4], dotted: [2, 3], dash_dot: [6, 3, 2, 3] };
  /* past the series' colors, they come around again: dashed lines, triangles for dots */
  /** @param {number} index */
  function isPastColors(index) {
    return index >= SERIES_COLORS;
  }
  /* how a series' line is drawn: in its own style; else past the series' colors, dashed */
  /** @param {ChartSeriesSpec} series @param {number} index @returns {LineStyleName} */
  function lineStyle(series, index) {
    if (series.style !== null) return series.style;
    return isPastColors(index) ? "dashed" : "solid";
  }
  /* whether a series' dots are triangles, as on Qt */
  /** @param {ChartSeriesSpec | undefined} series @param {number} index */
  function isTriangles(series, index) {
    return series !== undefined && series.kind === "scatter" && isPastColors(index);
  }
  /* a triangle's width and height, by the diameter of the circle of the same area: as wide as
     the circle, it would look smaller */
  var TRIANGLE_SIDE = Math.sqrt(Math.PI / 2);
  /* paints the dots of a series, each with its ring over the dots before it, as on
     Qt. uPlot's own paths would paint all the rings over all the dots: where
     many dots are close together, the rings would hide them, and their one large path takes
     the canvas much longer. No chart of dots is horizontal */
  /**
   * @param {boolean} isTriangle @param {string} color @param {string} ring
   * @returns {uPlot.Series.Points.PathBuilder}
   */
  function paintDots(isTriangle, color, ring) {
    return function (chart, seriesIndex, first, last) {
      var points = /** @type {{size: number, width: number}} */ (
        /** @type {uPlot.Series} */ (chart.series[seriesIndex]).points
      );
      var line = points.width * uPlot.pxRatio;
      var half = (isTriangle ? TRIANGLE_SIDE : 1) * (points.size - points.width) / 2
        * uPlot.pxRatio;
      /** @type {Dot} */
      var dot = {
        isTriangle: isTriangle, half: half, line: line, color: color, ring: ring,
        // a line of an odd width between pixels, as uPlot shifts it
        shift: line % 2 / 2,
        reach: Math.ceil(half + line) + 1,
      };
      // a dot at the plot's edge shows whole
      var box = chart.bbox;
      var clip = {
        left: box.left - 2 * half, top: box.top - 2 * half,
        width: box.width + 4 * half, height: box.height + 4 * half,
      };
      var centers = dotCenters(chart, seriesIndex, first, last, {
        left: clip.left - dot.reach, top: clip.top - dot.reach,
        width: clip.width + 2 * dot.reach, height: clip.height + 2 * dot.reach,
      });
      var context = chart.ctx;
      context.save();
      context.beginPath();
      context.rect(clip.left + dot.shift, clip.top + dot.shift, clip.width, clip.height);
      context.clip();
      // the canvas takes longer the more dots it draws; their pixels computed here, the larger
      // the plot is, even for one dot: those of dots that would cover the plot side by side
      var covered = centers.length / 2 * Math.pow(2 * dot.reach + 1, 2);
      if (covered < clip.width * clip.height) {
        for (var at = 0; at < centers.length; at += 2) {
          paintDot(
            context, dot, /** @type {number} */ (centers[at]),
            /** @type {number} */ (centers[at + 1])
          );
        }
      } else {
        paintManyDots(context, dot, centers, clip);
      }
      context.restore();
      // painted: nothing is left to uPlot
      return { stroke: null, fill: null, clip: null, flags: 1 | 2 };
    };
  }
  /** @typedef {{isTriangle: boolean, half: number, line: number, color: string, ring: string,
   *   shift: number, reach: number}} Dot */
  /* where a series' dots are, in the canvas' whole pixels, x then y, those in `box` alone:
     uPlot gives the rows of the x range, whatever their y */
  /**
   * @param {uPlot} chart @param {number} seriesIndex @param {number} first
   * @param {number} last @param {uPlot.BBox} box
   */
  function dotCenters(chart, seriesIndex, first, last, box) {
    /** @type {number[]} */
    var centers = [];
    uPlot.orient(chart, seriesIndex, function (
      series, xs, ys, xScale, yScale, xToPos, yToPos, left, top, width, height
    ) {
      for (var row = first; row <= last; row++) {
        var value = ys[row];
        if (value === null || value === undefined) continue;
        var x = Math.round(xToPos(/** @type {number} */ (xs[row]), xScale, width, left));
        var y = Math.round(yToPos(value, yScale, height, top));
        if (
          x >= box.left && x <= box.left + box.width && y >= box.top && y <= box.top + box.height
        ) centers.push(x, y);
      }
    });
    return centers;
  }
  /** @param {CanvasRenderingContext2D} context @param {Dot} dot @param {number} x
   * @param {number} y */
  function drawDot(context, dot, x, y) {
    x += dot.shift;
    y += dot.shift;
    context.beginPath();
    if (dot.isTriangle) {
      context.moveTo(x - dot.half, y - dot.half);
      context.lineTo(x + dot.half, y - dot.half);
      context.lineTo(x, y + dot.half);
      context.closePath();
    } else {
      context.arc(x, y, dot.half, 0, 2 * Math.PI);
    }
    context.lineWidth = dot.line;
    context.lineJoin = "round";
  }
  /** @param {CanvasRenderingContext2D} context @param {Dot} dot @param {number} x
   * @param {number} y */
  function paintDot(context, dot, x, y) {
    drawDot(context, dot, x, y);
    context.fillStyle = dot.color;
    context.fill();
    context.strokeStyle = dot.ring;
    context.stroke();
  }
  /* as `paintDot` for each center, on pixels of our own: how much of each is the dots' color,
     and how much the rings', from 0 to 255. Of the dots at the same pixel, the last one hides
     the others: it is painted alone */
  /**
   * @param {CanvasRenderingContext2D} context @param {Dot} dot @param {number[]} centers
   * @param {uPlot.BBox} clip
   */
  function paintManyDots(context, dot, centers, clip) {
    // room around the clip for the whole of each dot that reaches it
    var left = Math.floor(clip.left) - 2 * dot.reach - 1;
    var top = Math.floor(clip.top) - 2 * dot.reach - 1;
    var width = Math.ceil(clip.width) + 4 * dot.reach + 3;
    var height = Math.ceil(clip.height) + 4 * dot.reach + 3;
    var color = colorBytes(dot.color);
    var ring = colorBytes(dot.ring);
    var stamp = dotStamp(dot, width);
    var taken = new Uint8Array(width * height);
    /** @type {number[]} */
    var places = [];  // the last one first
    for (var at = centers.length - 2; at >= 0; at -= 2) {
      var center = (/** @type {number} */ (centers[at + 1]) - top) * width
        + /** @type {number} */ (centers[at]) - left;
      if (taken[center] === 1) continue;
      taken[center] = 1;
      places.push(center);
    }
    // clamped: a sum rounded up past 255 stays there
    var inks = new Uint8ClampedArray(width * height);
    var rings = new Uint8ClampedArray(width * height);
    var size = stamp.offsets.length;
    for (var index = places.length - 1; index >= 0; index--) {
      var place = /** @type {number} */ (places[index]);
      for (var part = 0; part < size; part++) {
        var pixel = place + /** @type {number} */ (stamp.offsets[part]);
        var kept = /** @type {number} */ (stamp.kept[part]);
        inks[pixel] = (/** @type {number} */ (inks[pixel]) * kept + 128 >> 8)
          + /** @type {number} */ (stamp.inks[part]);
        rings[pixel] = (/** @type {number} */ (rings[pixel]) * kept + 128 >> 8)
          + /** @type {number} */ (stamp.rings[part]);
      }
    }
    var image = new ImageData(width, height);
    var bytes = image.data;
    for (var from = 0, to = 0; from < inks.length; from++, to += 4) {
      var ink = /** @type {number} */ (inks[from]);
      var edge = /** @type {number} */ (rings[from]);
      var both = ink + edge;
      if (both === 0) continue;
      // rounded by the array
      bytes[to] = (color[0] * ink + ring[0] * edge) / both;
      bytes[to + 1] = (color[1] * ink + ring[1] * edge) / both;
      bytes[to + 2] = (color[2] * ink + ring[2] * edge) / both;
      bytes[to + 3] = both;
    }
    var layer = scratch(width, height);
    layer.putImageData(image, 0, 0);
    context.drawImage(layer.canvas, left, top);
  }
  /* the pixels of a dot, by their offsets from its center in rows of `width`: how much of its
     color and of its ring's it puts there, from 0 to 255, and how much it keeps of what is
     under it, from 0 to 256 */
  /** @param {Dot} dot @param {number} width */
  function dotStamp(dot, width) {
    var side = 2 * dot.reach + 1;
    /* how much of each pixel the dot's inside covers, or its line */
    /** @param {boolean} isLine */
    function covered(isLine) {
      var context = scratch(side, side);
      drawDot(context, dot, dot.reach, dot.reach);
      if (isLine) context.stroke();
      else context.fill();
      return context.getImageData(0, 0, side, side).data;
    }
    var inside = covered(false);
    var line = covered(true);
    /** @type {{offsets: number[], inks: number[], rings: number[], kept: number[]}} */
    var stamp = { offsets: [], inks: [], rings: [], kept: [] };
    for (var at = 0; at < side * side; at++) {
      var ink = /** @type {number} */ (inside[4 * at + 3]) / 255;
      var edge = /** @type {number} */ (line[4 * at + 3]) / 255;
      if (ink === 0 && edge === 0) continue;
      stamp.offsets.push(
        (Math.floor(at / side) - dot.reach) * width + at % side - dot.reach
      );
      stamp.inks.push(Math.round(255 * ink * (1 - edge)));
      stamp.rings.push(Math.round(255 * edge));
      stamp.kept.push(Math.round(256 * (1 - ink) * (1 - edge)));
    }
    return stamp;
  }
  /* a CSS color's red, green and blue, from 0 to 255: a chart's dots are opaque */
  /** @param {string} color */
  function colorBytes(color) {
    var context = scratch(1, 1);
    context.fillStyle = color;
    context.fillRect(0, 0, 1, 1);
    return /** @type {[number, number, number]} */ (
      Array.from(context.getImageData(0, 0, 1, 1).data.slice(0, 3))
    );
  }
  /** @type {CanvasRenderingContext2D | undefined} */
  var scratchContext;
  /* a canvas off the page, cleared: in memory, not on the graphics card, as the page reads it */
  /** @param {number} width @param {number} height */
  function scratch(width, height) {
    if (scratchContext === undefined) {
      scratchContext = /** @type {CanvasRenderingContext2D} */ (
        document.createElement("canvas").getContext("2d", { willReadFrequently: true })
      );
    }
    scratchContext.canvas.width = width;
    scratchContext.canvas.height = height;
    return scratchContext;
  }
  /* a line's dash pattern in the canvas' pixels, which uPlot doesn't scale */
  /** @param {LineStyleName} style */
  function lineDashes(style) {
    return LINE_DASHES[style].map(function (length) { return length * uPlot.pxRatio; });
  }
  /* the reference lines (see `ReferenceLine`): in their styles, over the series, each
     labeled at its end in the ticks' font, which an image's options enlarge */
  /** @param {ChartSpec} spec @param {string} ink */
  function drawReferenceLines(spec, ink) {
    /** @param {uPlot} chart */
    return function (chart) {
      var context = chart.ctx;
      var box = chart.bbox;  // the plot, in the canvas' pixels
      var gap = 4 * uPlot.pxRatio;
      context.save();
      // uPlot keeps an axis' font as [font, size]
      var yAxis = /** @type {uPlot.Axis} */ (chart.axes[1]);
      context.font = /** @type {[string, number]} */ (/** @type {unknown} */ (yAxis.font))[0];
      context.lineWidth = 1.5 * uPlot.pxRatio;
      context.textAlign = "right";
      spec.lines.forEach(function (line) {
        var position = chart.valToPos(line.value, line.vertical ? "x" : yScale(line), true);
        // at an x: upright, but across a horizontal chart, whose x is down its side
        var isUpright = line.vertical !== Boolean(spec.horizontal);
        var start = isUpright ? box.left : box.top;
        var end = start + (isUpright ? box.width : box.height);
        if (!(position >= start && position <= end)) return;  // zoomed past it
        context.strokeStyle = context.fillStyle = line.color || ink;
        context.setLineDash(lineDashes(line.style));
        context.beginPath();
        if (isUpright) {
          context.moveTo(position, box.top);
          context.lineTo(position, box.top + box.height);
        } else {
          context.moveTo(box.left, position);
          context.lineTo(box.left + box.width, position);
        }
        context.stroke();
        // a horizontal one's over it at its right end; a vertical one's at its top, left
        // of it (now, after the data)
        if (isUpright) {
          context.textBaseline = "top";
          context.fillText(line.label, position - gap, box.top + gap);
        } else {
          context.textBaseline = "bottom";
          context.fillText(line.label, box.left + box.width - gap, position - gap / 2);
        }
      });
      context.restore();
    };
  }
  /* the bin of a histogram that holds `x`, from its start to its end: it holds its start,
     not its end, but the last bin (see `ChartView.bin_at`); null outside its bins */
  /**
   * @param {ChartSpec} spec @param {number} index @param {number} x
   * @returns {[number, number] | null}
   */
  function binAt(spec, index, x) {
    var ends = /** @type {ChartSeriesSpec} */ (spec.series[index]).ends;
    if (ends === undefined) return null;
    var starts = /** @type {number[]} */ (ownXs(spec, index));
    for (var at = 0; at < ends.length; at++) {
      var start = /** @type {number} */ (starts[at]);
      var end = /** @type {number} */ (ends[at]);
      if (start <= x && (x < end || (x === end && at === ends.length - 1))) return [start, end];
    }
    return null;
  }
  /* the point whose value the legend shows at the cursor: uPlot's nearest, but a step
     line's the last at or before the cursor, whose value it holds there, and a
     histogram's the bin under the cursor. Of a series' points at the same x, or of the times that
     a line passes it, the nearest to the cursor along the y. The x of such a line alone in
     the chart is its point's: the nearest x can be another part's */
  /** @param {ChartSpec} spec @returns {uPlot.Cursor.DataIdxRefiner} */
  function heldIndex(spec) {
    return function (chart, seriesIndex, nearest, x) {
      var series = spec.series[seriesIndex - 1];  // none for the x, at 0
      if (series !== undefined && series.kind === "histogram") {
        // in the last bin at the range's end, which `reachLastPoints` moves
        var last = /** @type {number} */ (chartScales(chart).x.max);
        var bin = binAt(spec, seriesIndex - 1, Math.min(x, last));
        // the chart's x: `xs` is this function's own below
        var found = bin === null ? -1 : chart.data[0].indexOf(bin[0]);
        return found < 0 ? null : found;
      }
      if (nearest === null) return nearest;
      if (series === undefined) {
        var only = onlyShown(chart);
        var onlyOrder = only === null ? undefined : orderOf(spec, only);
        if (only === null || onlyOrder === undefined) return nearest;
        var branch = nearestBranch(spec, chart, only, onlyOrder, x);
        return branch === null ? nearest : branch;
      }
      var order = orderOf(spec, seriesIndex);
      if (order !== undefined) {
        // uPlot asks for a hidden series too
        return series.hidden ? null : nearestBranch(spec, chart, seriesIndex, order, x);
      }
      var xs = chart.data[0];
      var ys = /** @type {uPlot.AlignedData[number]} */ (chart.data[seriesIndex]);
      if (!series.step || series.kind !== "line") {
        return nearestAlongY(spec, chart, seriesIndex, nearest);
      }
      var index = nearest;
      // on to the last point at the same x, whose value is held after it
      while (xs[index + 1] === xs[nearest]) index++;
      // back over a later point, and over the other series' x, where it has no point
      while (index >= 0 && (/** @type {number} */ (xs[index]) > x || ys[index] === undefined)) {
        index--;
      }
      return index < 0 ? null : index;
    };
  }
  /* the index of the series that a chart shows, null with another one or none */
  /** @param {uPlot} chart @returns {number | null} */
  function onlyShown(chart) {
    var shown = chart.series.reduce(function (found, series, index) {
      return index > 0 && series.show ? found.concat([index]) : found;
    }, /** @type {number[]} */ ([]));
    return shown.length === 1 ? /** @type {number} */ (shown[0]) : null;
  }
  /* the point of a line whose x are not ascending shown at `x` (as `nearest_branch` on Qt): it can
     pass there several times. The pass nearest to the cursor along the y counts, and of its two
     points, the nearest along the x, or a step line's first one, whose value it holds. Without a
     pass, the point with the nearest x, or none of a step line */
  /**
   * @param {ChartSpec} spec @param {uPlot} chart @param {number} seriesIndex
   * @param {number[]} order @param {number} x @returns {number | null}
   */
  function nearestBranch(spec, chart, seriesIndex, order, x) {
    var ys = /** @type {(number | null)[]} */ (chart.data[seriesIndex]);
    var key = /** @type {string} */ (/** @type {uPlot.Series} */ (chart.series[seriesIndex]).scale);
    var holds = /** @type {ChartSeriesSpec} */ (spec.series[seriesIndex - 1]).step;
    var xLog = chartScales(chart).x.distr === 3;
    var yLog = /** @type {uPlot.Scale} */ (chart.scales[key]).distr === 3;
    // where values are along their axis, up to its unit: much cheaper than their pixels, for each
    // point at each move of the mouse
    /** @param {number} value @param {boolean} log */
    function placeOn(value, log) { return log ? Math.log10(value) : value; }
    /** @param {number} row */
    function across(row) { return placeOn(/** @type {number} */ (xs(chart)[row]), xLog); }
    /** @param {number} row */
    function along(row) { return placeOn(/** @type {number} */ (ys[row]), yLog); }
    var left = placeOn(x, xLog);
    var top = placeOn(chart.posToVal(/** @type {number} */ (chart.cursor.top), key), yLog);
    /** @type {number | null} */
    var found = null;
    var least = Infinity;
    /** @param {number} row @param {number} away */
    function keep(row, away) {
      if (away < least) {
        least = away;
        found = row;
      }
    }
    forEachSegment(chart, seriesIndex, order, holds, function (from, to) {
      var start = /** @type {number} */ (xs(chart)[from]);
      var end = /** @type {number} */ (xs(chart)[to]);
      if (x < Math.min(start, end) || x > Math.max(start, end)) return;
      if (holds) keep(from, Math.abs(along(from) - top));
      else if (start === end) {
        keep(from, Math.abs(along(from) - top));
        keep(to, Math.abs(along(to) - top));
      } else {
        var share = (left - across(from)) / (across(to) - across(from));
        var height = along(from) + share * (along(to) - along(from));
        keep(share > 0.5 ? to : from, Math.abs(height - top));
      }
    });
    if (found !== null || holds) return found;
    var nearestX = order.reduce(function (nearest, row) {
      if (ys[row] === null) return nearest;
      return Math.min(nearest, Math.abs(/** @type {number} */ (xs(chart)[row]) - x));
    }, Infinity);
    order.forEach(function (row) {
      if (ys[row] !== null && Math.abs(/** @type {number} */ (xs(chart)[row]) - x) === nearestX) {
        keep(row, Math.abs(along(row) - top));
      }
    });
    return found;
  }
  /* of a series' points at the x of the one at `index`, the nearest to the cursor along the
     y; `index` without any. A stacked bar is as near as its nearest part, from its base */
  /**
   * @param {ChartSpec} spec @param {uPlot} chart @param {number} seriesIndex
   * @param {number} index
   */
  function nearestAlongY(spec, chart, seriesIndex, index) {
    var xs = chart.data[0];
    var ys = /** @type {uPlot.AlignedData[number]} */ (chart.data[seriesIndex]);
    var key = /** @type {string} */ (/** @type {uPlot.Series} */ (chart.series[seriesIndex]).scale);
    // a horizontal chart's y is along the bottom
    var isTurned = chartScales(chart).x.ori === 1;
    var cursor = /** @type {number} */ (isTurned ? chart.cursor.left : chart.cursor.top);
    var first = index;
    while (first > 0 && xs[first - 1] === xs[index]) first--;
    var bases = /** @type {ChartSeriesSpec} */ (spec.series[seriesIndex - 1]).bases;
    // the rows of an x start with the series' points at it (see `joinPoints`)
    var own = bases === undefined
      ? 0 : ownXs(spec, seriesIndex - 1).indexOf(/** @type {number} */ (xs[index])) - first;
    var found = index;
    var least = Infinity;
    for (var at = first; xs[at] === xs[index]; at++) {
      var y = ys[at];
      if (y === null || y === undefined) continue;
      var base = bases === undefined ? null : /** @type {number} */ (bases[own + at]);
      var end = chart.valToPos(base === null ? y : base + y, key);
      var start = base === null ? end : chart.valToPos(base, key);
      var away = Math.max(Math.min(start, end) - cursor, cursor - Math.max(start, end), 0);
      if (away < least) {
        least = away;
        found = at;
      }
    }
    return found;
  }
  /* each series by its own x, joined on every x: undefined where a series has no point. As
     uPlot's own `join`, but with a row for each point at the same x, which keeps one alone.
     Also the rows of each series whose x are not ascending, in the order of its data */
  /** @param {uPlot.AlignedData[]} pairs each series' x and y */
  function joinPoints(pairs) {
    /** @type {number[]} */
    var joined = [];
    /** @type {(number[] | undefined)[]} */
    var orders = [];
    var sides = pairs.map(function (pair, index) {
      var ownXs = /** @type {number[]} */ (pair[0]);
      var ownYs = /** @type {(number | null)[]} */ (pair[1]);
      var isAscending = ownXs.every(function (x, at) {
        return at === 0 || /** @type {number} */ (ownXs[at - 1]) <= x;
      });
      /** @type {number[] | null} */
      var places = null;  // of the points by ascending x, where each is in the data
      if (!isAscending) {
        // points at the same x keep their order
        places = ownXs.map(function (_x, at) { return at; }).sort(function (a, b) {
          return /** @type {number} */ (ownXs[a]) - /** @type {number} */ (ownXs[b]) || a - b;
        });
        orders[index] = [];
      }
      return {
        xs: places === null ? ownXs
          : places.map(function (at) { return /** @type {number} */ (ownXs[at]); }),
        ys: places === null ? ownYs
          : places.map(function (at) { return /** @type {number | null} */ (ownYs[at]); }),
        places: places, order: orders[index],
        next: 0, column: /** @type {(number | null | undefined)[]} */ ([]),
      };
    });
    for (;;) {
      var x = Infinity;
      sides.forEach(function (side) {
        if (side.next < side.xs.length) x = Math.min(x, /** @type {number} */ (side.xs[side.next]));
      });
      if (x === Infinity) break;
      var end = joined.length;
      sides.forEach(function (side) {
        while (side.xs[side.next] === x) {
          if (side.places !== null && side.order !== undefined) {
            side.order[/** @type {number} */ (side.places[side.next])] = side.column.length;
          }
          side.column.push(side.ys[side.next++]);
        }
        end = Math.max(end, side.column.length);
      });
      while (joined.length < end) joined.push(x);
      sides.forEach(function (side) {
        while (side.column.length < end) side.column.push(undefined);
      });
    }
    var columns = sides.map(function (side) { return side.column; });
    return {
      data: /** @type {uPlot.AlignedData} */ (
        [joined].concat(/** @type {number[][]} */ (columns))
      ),
      orders: orders,
    };
  }
  /* the points of a chart, in an element of their own beside it. A swap brings all of them, or
     what changed since a number, read here into those that the page has: `page.js` gives the new
     element the one before it. Null without the points that the change starts from, such as in
     another tab of the session, which didn't get them */
  /** @param {HTMLElement} element the chart's @returns {ChartPoints | null} */
  function pointsOf(element) {
    var shown = pointsElement(element);
    /** @type {HTMLElement[]} */
    var unread = [];
    /** @type {HTMLElement | undefined} */
    var next = shown;
    for (; next !== undefined && next.chartPoints === undefined; next = next.chartPointsBefore) {
      unread.push(next);
    }
    var points = next === undefined ? null : /** @type {ChartPoints | null} */ (next.chartPoints);
    // the oldest first
    unread.reverse().forEach(function (part) { points = readPoints(part, points); });
    shown.chartPoints = points;
    shown.chartPointsBefore = undefined;
    return points;
  }
  /** @param {HTMLElement} element the chart's @returns {HTMLElement} */
  function pointsElement(element) {
    return /** @type {HTMLElement} */ (
      document.getElementById(element.id.slice(0, -"plot".length) + "points")
    );
  }
  /** @param {HTMLElement} part @param {ChartPoints | null} last @returns {ChartPoints | null} */
  function readPoints(part, last) {
    var number = Number(part.dataset.number);
    /** @type {ChartPointsSpec} */
    var spec = JSON.parse(part.dataset.chartPoints || "{}");
    if (part.dataset.from === undefined) {
      return { number: number, whole: spec.whole || [], data: spec.data, pairs: spec.pairs };
    }
    // read already: an answer shown early shows again at its turn
    if (last !== null && last.number === number) return last;
    if (last === null || last.number !== Number(part.dataset.from)) return null;
    var groups = last.data !== undefined ? [last.data] : last.pairs || [];
    (spec.changes || []).forEach(function (change, index) {
      changeColumns(/** @type {(number | null)[][]} */ (groups[index]), change);
    });
    last.number = number;
    last.whole = spec.whole || last.whole;
    return last;
  }
  /* columns of points changed in place: only what changes costs time, however many they are */
  /** @param {(number | null)[][]} columns @param {ChartPointsChange} change */
  function changeColumns(columns, change) {
    columns.forEach(function (column, index) {
      if (change.drop > 0) column.splice(0, change.drop);
      column.length = change.keep;
      if (change.add === undefined) return;
      // not `push.apply`, which a long list overflows
      /** @type {(number | null)[]} */ (change.add[index]).forEach(function (value) {
        column.push(value);
      });
    });
    (change.set || []).forEach(function (cell) {
      /** @type {(number | null)[]} */ (columns[cell[0]])[cell[1]] = cell[2];
    });
  }
  /* gives a spec its chart's points: those that the page has, none while it waits for them */
  /** @param {HTMLElement} element @param {ChartSpec} spec */
  function takePoints(element, spec) {
    var points = pointsOf(element);
    var chart = charts.get(element);
    if (points === null && chart !== null && chart !== undefined) {
      // the last ones drawn, until the page gets all of them: also for an image, or another theme
      var drawn = /** @type {ChartSpec} */ (placeOf(chart).spec);
      spec.data = drawn.data;
      spec.pairs = drawn.pairs;
      spec.series.forEach(function (series, index) {
        series.whole = /** @type {ChartSeriesSpec} */ (drawn.series[index]).whole;
      });
      return;
    }
    spec.data = points === null ? undefined : points.data;
    spec.pairs = points === null
      ? spec.series.map(function () { return /** @type {uPlot.AlignedData} */ ([[], []]); })
      : points.pairs;
    spec.series.forEach(function (series, index) {
      series.whole = points !== null && points.whole[index] === true;
    });
  }
  /* the time for the answer that brings again what a lost one held, before the page asks */
  var POINTS_WAIT_MS = 1000;
  /* asks for the points that a chart lacks, once until they come: changes can come faster */
  /** @param {HTMLElement} element */
  function askPoints(element) {
    var id = element.id;
    // one hidden asks once it shows: the server refuses it until then
    if (pointsOf(element) !== null || askTimers.has(id) || element.closest("[hidden]")) return;
    askTimers.add(id);
    window.setTimeout(function () {
      askTimers.delete(id);
      var shown = document.getElementById(id);
      if (shown === null || pointsOf(shown) !== null) return;
      htmx.ajax("post", "/_composeui/widget/" + id.slice(0, -"-plot".length), {
        source: shown, values: { event: "points" }, swap: "none",
      });
    }, POINTS_WAIT_MS);
  }
  /** @type {Set<string>} the charts about to ask for their points, by their id */
  var askTimers = new Set();
  /* the points of a chart as uPlot takes them, and in `spec.orders`, how its lines join them */
  /** @param {ChartSpec} spec @returns {uPlot.AlignedData} */
  function chartData(spec) {
    spec.orders = undefined;
    if (spec.data !== undefined) return spec.data;
    // no series yet: the axes alone
    if (spec.pairs === undefined || spec.pairs.length === 0) return [[]];
    var joined = joinPoints(spec.pairs);
    spec.orders = joined.orders;
    return joined.data;
  }
  /* what an element draws, a chart with its points */
  /** @param {HTMLElement} element @returns {ChartSpec | HeatmapSpec} */
  function specOf(element) {
    /** @type {ChartSpec | HeatmapSpec} */
    var spec = JSON.parse(/** @type {string} */ (element.dataset.chart));
    if (!("heatmap" in spec)) takePoints(element, spec);
    return spec;
  }
  /** @param {HTMLElement} element @param {ChartLeft | undefined} left */
  function drawChart(element, left) {
    var spec = specOf(element);
    var given = givenRegion(element);
    // the page's region, unless the app set one since
    var region = left !== undefined && left.number === given.number
      ? left.region : { x: given.x, y: given.y, y2: null };
    if (left === undefined || left.y2Axis !== y2Axis(spec)) region = withoutY2(region);
    // the second y axis' range follows the y's from the ranges that fit the data
    var waits = region.y !== null && region.y2 === null && y2Axis(spec) !== "";
    /** @type {ChartPlace} */
    var place = {
      element: element, points: "heatmap" in spec ? null : pointsElement(element),
      spec: spec, region: waits ? WHOLE : region, settled: region,
      number: given.number,
    };
    var options = "heatmap" in spec
      ? heatmapOptions(element, spec, element.clientWidth, place)
      : chartOptions(element, spec, element.clientWidth, place);
    var hooks = /** @type {uPlot.Hooks.Arrays} */ (options.hooks);
    // the image's download follows the zoom
    hooks.setScale = (hooks.setScale || []).concat(function (chart) {
      updateImageLink(place.element, chart);
    });
    hooks.setLegend = [function () { keepLegendWidths(place.element.chartLegend); }];
    hooks.setSelect = [zoomIntoSelection];
    var chart = new uPlot(options, "heatmap" in spec ? heatmapData(spec) : chartData(spec), element);
    places.set(chart, place);
    charts.set(element, chart);
    if (waits) {
      chart.batch(function () {});  // its ranges now, rather than once this script ends
      showRegion(chart, region);
    }
    updateImageLink(element, chart);
    updateReset(chart);
    if (!("heatmap" in spec)) {
      postRanges(place, chart);
      postToggles({ place: place, spec: spec }, chart);
    }
    moveWithDrag(place, chart);
    postClicks(place, chart);
  }
  /* a chart swapped for an element of the same version: moved into it, its legend after it,
     with the element's points, its hidden series hidden; at the region shown, the y ranges
     fitted to the points in it */
  /** @param {uPlot} chart @param {HTMLElement} element */
  function moveChart(chart, element) {
    var place = placeOf(chart);
    var drawn = /** @type {ChartSpec} */ (place.spec);
    /** @type {ChartSpec} */
    var spec = JSON.parse(/** @type {string} */ (element.dataset.chart));
    var given = givenRegion(element);
    var legend = place.element.chartLegend;
    place.element = element;
    element.appendChild(chart.root);
    if (legend !== undefined) {
      element.chartLegend = legend;
      element.after(legend);
    }
    charts.set(element, chart);
    spec.series.forEach(function (series, index) {
      /** @type {ChartSeriesSpec} */ (drawn.series[index]).hidden = series.hidden;
      var shown = !series.hidden;
      if (/** @type {uPlot.Series} */ (chart.series[index + 1]).show !== shown) {
        chart.setSeries(index + 1, { show: shown });
      }
    });
    if (given.number !== place.number) {
      place.number = given.number;
      place.region = withY2(chart, { x: given.x, y: given.y, y2: null });
      place.settled = place.region;
    }
    showPoints(chart, place);
    updateImageLink(element, chart);
    updateReset(chart);
  }
  /* the points that the page has now, at the region shown */
  /** @param {uPlot} chart @param {ChartPlace} place */
  function showPoints(chart, place) {
    // the chart's functions read the points of the spec it was drawn from
    var drawn = /** @type {ChartSpec} */ (place.spec);
    place.points = pointsElement(place.element);
    takePoints(place.element, drawn);
    chart.setData(chartData(drawn));
  }
  /* each value of the legend as wide as the widest it has shown: a value of other digits
     at the cursor, e.g. a minus sign or an exponent, would move its neighbours */
  /** @param {HTMLElement | undefined} legend */
  function keepLegendWidths(legend) {
    if (legend === undefined) return;
    legend.querySelectorAll(".u-value").forEach(function (element) {
      var cell = /** @type {HTMLElement} */ (element);
      var width = cell.getBoundingClientRect().width;
      if (width > (cell.widestValue || 0)) {
        cell.widestValue = width;
        cell.style.minWidth = width + "px";
      }
    });
  }
  /* Shift takes the drag before uPlot's mousedown starts a zoom. Pointer capture
     keeps the release on the plot even when the pointer leaves it. */
  /** @param {{element: HTMLElement}} place @param {uPlot} chart */
  function postRanges(place, chart) {
    var over = chart.over;
    var vertical = chartScales(chart).x.ori === 1;
    /** @type {{id: number, start: number} | null} */
    var drag = null;

    /** @param {PointerEvent} event */
    function position(event) {
      var rect = over.getBoundingClientRect();
      return vertical
        ? Math.max(0, Math.min(rect.height, event.clientY - rect.top))
        : Math.max(0, Math.min(rect.width, event.clientX - rect.left));
    }
    over.addEventListener("pointerdown", function (event) {
      if (!event.shiftKey || event.button !== 0 || drag !== null || dragMode(place) === "") return;
      event.preventDefault();
      over.setPointerCapture(event.pointerId);
      drag = { id: event.pointerId, start: position(event) };
    });
    over.addEventListener("pointermove", function (event) {
      if (drag === null || drag.id !== event.pointerId) return;
      var end = position(event);
      var start = Math.min(drag.start, end);
      var size = Math.abs(drag.start - end);
      chart.setSelect(vertical
        ? { top: start, height: size, left: 0, width: over.clientWidth }
        : { left: start, width: size, top: 0, height: over.clientHeight }, false);
    });
    over.addEventListener("lostpointercapture", function (event) {
      if (drag === null || drag.id !== event.pointerId) return;
      drag = null;
      chart.setSelect({ left: 0, top: 0, width: 0, height: 0 }, false);
    });
    over.addEventListener("pointerup", function (event) {
      if (drag === null || drag.id !== event.pointerId) return;
      var end = position(event);
      if (Math.abs(end - drag.start) <= CLICK_SLOP) return;
      var a = valueAtPosition(chart, drag.start, "x");
      var b = valueAtPosition(chart, end, "x");
      var figure = /** @type {HTMLElement} */ (place.element.closest("figure"));
      htmx.ajax("post", "/_composeui/widget/" + figure.id, {
        source: figure,
        swap: "none",
        values: { event: "range", low: Math.min(a, b), high: Math.max(a, b) },
      });
    });
  }

  /* a click in the legend, once uPlot has hidden or shown its series, posts what it changed
     by the series' keys; with Ctrl held, uPlot shows one alone, or all again. Only a user's
     click comes here: a swap shows and hides series without one. uPlot never gets a click on a
     disabled chart's legend: the server would refuse what the page then shows */
  /** @param {{place: {element: HTMLElement}, spec: ChartSpec}} drawn @param {uPlot} chart */
  function postToggles(drawn, chart) {
    var legend = /** @type {HTMLElement} */ (drawn.place.element.chartLegend);
    legend.addEventListener("click", function (event) {
      if ("chartDisabled" in drawn.place.element.dataset) event.stopImmediatePropagation();
    }, true);
    legend.addEventListener("click", function (event) {
      /** @type {Record<string, boolean>} */
      var changed = {};
      drawn.spec.series.forEach(function (series, index) {
        var isHidden = !(/** @type {uPlot.Series} */ (chart.series[index + 1]).show);
        if (isHidden !== Boolean(series.hidden)) changed[series.key] = isHidden;
        series.hidden = isHidden;
      });
      if (Object.keys(changed).length === 0) return;
      // the series clicked has the last word on its key, which others may have too
      var row = /** @type {Element} */ (event.target).closest(".u-series");
      var clicked = Array.prototype.indexOf.call(legend.querySelectorAll(".u-series"), row);
      var own = drawn.spec.series[clicked - 1];  // the x is at 0
      if (own !== undefined) changed[own.key] = Boolean(own.hidden);
      var figure = /** @type {HTMLElement} */ (drawn.place.element.closest("figure"));
      htmx.ajax("post", "/_composeui/widget/" + figure.id, {
        source: figure,
        swap: "none",
        values: { event: "series", hidden: JSON.stringify(changed) },
      });
    });
  }

  /* what a drag does: "zoom" or "pan"; "" while the view is disabled, which takes no gesture */
  /** @param {{element: HTMLElement}} place */
  function dragMode(place) {
    var data = place.element.dataset;
    return "chartDisabled" in data ? "" : data.chartDrag;
  }
  /* uPlot's own drag, which selects what to zoom into: in that mode alone */
  /** @type {uPlot.Cursor.MouseListenerFactory} */
  function startZoom(chart, _target, handler) {
    return function (event) {
      if (event.button === 0 && dragMode(placeOf(chart)) === "zoom") handler(event);
      return null;
    };
  }
  /* in the mode "pan", a drag moves what the plot shows, each axis by as much of the plot as
     the mouse crossed, from the ranges at its start; an axis that it never left the slop
     along stays as it was. Posted once, at its end */
  /** @param {ChartPlace} place @param {uPlot} chart */
  function moveWithDrag(place, chart) {
    var over = chart.over;
    var isTurned = chartScales(chart).x.ori === 1;
    /** @typedef {{log: boolean, min: number, max: number, turn: number}} Start */
    /** @type {{id: number, x: number, y: number, region: ChartRegion, frame: number,
         moved: {x: boolean, y: boolean}, scales: Record<string, Start | null>} | null} */
    var drag = null;
    /** @type {{x: number, y: number}} where the mouse is */
    var at = { x: 0, y: 0 };

    /** @param {uPlot.Scale | undefined} scale @returns {Start | null} */
    function start(scale) {
      if (scale === undefined || !hasRange(scale)) return null;
      return {
        log: scale.distr === 3, min: /** @type {number} */ (scale.min),
        max: /** @type {number} */ (scale.max), turn: scale.dir === -1 ? -1 : 1,
      };
    }
    /** @param {Start | null | undefined} scale @param {number} part @returns {ChartRange | null} */
    function movedRange(scale, part) {
      if (!scale) return null;
      var drawn = { distr: /** @type {1 | 3} */ (scale.log ? 3 : 1), min: scale.min, max: scale.max };
      var low = valueAt(drawn, part * scale.turn);
      var high = valueAt(drawn, 1 + part * scale.turn);
      return isFinite(low) && isFinite(high) && low < high ? [low, high] : null;
    }
    /* the region where the mouse is; null while a click */
    function regionAtMouse() {
      if (drag === null) return null;
      var right = at.x - drag.x;
      var down = at.y - drag.y;
      var isFirst = !drag.moved.x && !drag.moved.y;
      if (isFirst && Math.abs(right) + Math.abs(down) <= CLICK_SLOP) return null;
      // the values follow the mouse: the ranges go the other way, a value down the plot lower
      var across = -right / over.clientWidth;
      var along = down / over.clientHeight;
      if (Math.abs(right) > CLICK_SLOP) drag.moved[isTurned ? "y" : "x"] = true;
      if (Math.abs(down) > CLICK_SLOP) drag.moved[isTurned ? "x" : "y"] = true;
      var old = drag.region;
      var x = drag.moved.x ? movedRange(drag.scales.x, isTurned ? along : across) : null;
      var part = isTurned ? across : along;
      var y = drag.moved.y ? movedRange(drag.scales.y, part) : null;
      return {
        x: x === null ? old.x : x,
        y: y === null ? old.y : y,
        y2: y === null ? old.y2 : movedRange(drag.scales.y2, part),
      };
    }
    function show() {
      var region = regionAtMouse();
      if (drag !== null) drag.frame = 0;
      if (region !== null) drawRegion(chart, region);
    }
    function end() {
      if (drag === null) return;
      cancelAnimationFrame(drag.frame);
      var region = regionAtMouse();
      drag = null;
      if (region !== null) changeRegion(chart, region);
    }
    over.addEventListener("pointerdown", function (event) {
      // Shift selects a range (`postRanges`)
      if (event.defaultPrevented || event.button !== 0 || dragMode(place) !== "pan") return;
      if (drag !== null) return;
      var scales = chartScales(chart);
      at = { x: event.clientX, y: event.clientY };
      drag = {
        id: event.pointerId, x: at.x, y: at.y, region: place.region, frame: 0,
        moved: { x: false, y: false },
        scales: { x: start(scales.x), y: start(scales.y), y2: start(scales.y2) },
      };
      over.setPointerCapture(event.pointerId);
    });
    over.addEventListener("pointermove", function (event) {
      if (drag === null || drag.id !== event.pointerId) return;
      if ((event.buttons & 1) === 0) {
        end();  // released out of the plot, whose element a swap moved: the capture was lost
        return;
      }
      at = { x: event.clientX, y: event.clientY };
      if (drag.frame === 0) drag.frame = requestAnimationFrame(show);
    });
    over.addEventListener("pointerup", function (event) {
      if (drag === null || drag.id !== event.pointerId) return;
      at = { x: event.clientX, y: event.clientY };
      end();
    });
    over.addEventListener("pointercancel", end);
  }

  /* a click on the plot posts its point, in the axes' values (see `WebChartRenderer`);
     not the end of a drag, which zooms */
  var CLICK_SLOP = 3;
  /** @param {{element: HTMLElement}} place @param {uPlot} chart */
  function postClicks(place, chart) {
    /** @type {{x: number, y: number} | null} */
    var down = null;
    /** @param {MouseEvent} event @param {{x: number, y: number}} from */
    function moved(event, from) {
      return Math.abs(event.clientX - from.x) + Math.abs(event.clientY - from.y);
    }
    chart.over.addEventListener("pointerdown", function (event) {
      // A selection can still end in a native click after it has taken the press.
      down = event.defaultPrevented ? null : { x: event.clientX, y: event.clientY };
    });
    // uPlot stops the click ending any move, a pixel too: only one past the slop, a drag
    /** @type {uPlot.Cursor.Drag} */ (chart.cursor.drag).click = function (_chart, event) {
      if (down !== null && moved(event, down) > CLICK_SLOP) {
        event.stopPropagation();
        event.stopImmediatePropagation();
      }
    };
    // a click, then: pressed here, and the mouse moved within the slop, if at all
    chart.over.addEventListener("click", function (event) {
      if (down === null || dragMode(place) === "") return;
      down = null;
      var figure = /** @type {HTMLElement} */ (place.element.closest("figure"));
      // a horizontal chart's x down its side, its y along the bottom
      var isHorizontal = chartScales(chart).x.ori === 1;
      htmx.ajax("post", "/_composeui/widget/" + figure.id, {
        source: figure,
        swap: "none",
        values: {
          event: "click",
          x: valueAtPosition(chart, isHorizontal ? event.offsetY : event.offsetX, "x"),
          y: chart.posToVal(isHorizontal ? event.offsetX : event.offsetY, "y"),
        },
      });
    });
  }
  /* the address of a chart's image (see `WebChartRenderer`): its format picked beside it,
     and the region the user zoomed into, which the server draws */
  /** @param {HTMLElement} element @param {uPlot | null | undefined} chart */
  function updateImageLink(element, chart) {
    var figure = element.closest("figure");
    var link = figure === null ? null : figure.querySelector("[data-chart-image]");
    if (figure === null || link === null) return;
    var format = /** @type {HTMLSelectElement} */ (figure.querySelector("[data-chart-format]"));
    var query = new URLSearchParams({ format: format.value });
    // a link has no headers: its address names the page's session (`SESSION_QUERY`), and
    // the tab's (`TAB_QUERY`)
    var session = document.body.dataset.session;
    if (session) query.set("session", session);
    var tab = document.body.dataset.sessionTab;
    if (tab) query.set("tab", tab);
    if (chart !== null && chart !== undefined && isZoomed(placeOf(chart).region)) {
      ["x", "y", "y2"].forEach(function (axis) {
        var scale = /** @type {uPlot.Scale | undefined} */ (chart.scales[axis]);
        // no range without a series shown on it
        if (scale === undefined || typeof scale.min !== "number") return;
        query.set(axis + "_min", String(scale.min));
        query.set(axis + "_max", String(scale.max));
      });
    }
    var address = /** @type {string} */ (link.getAttribute("href"));
    link.setAttribute("href", address.split("?")[0] + "?" + query);
  }
  /* the way back to all the data, only from a part of it */
  /** @param {uPlot} chart */
  function updateReset(chart) {
    var place = placeOf(chart);
    var figure = /** @type {HTMLElement} */ (place.element.closest("figure"));
    var button = /** @type {HTMLButtonElement | null} */ (
      figure.querySelector("[data-chart-reset]")
    );
    if (button === null) return;
    button.disabled = !isZoomed(place.region) || dragMode(place) === "";
  }
  /* the toolbar's buttons. A mode shows at the click: htmx posts it, and the answer draws the
     figure again */
  document.addEventListener("click", function (event) {
    var target = /** @type {Element} */ (event.target);
    var button = target.closest("[data-chart-mode], [data-chart-reset]");
    if (!(button instanceof HTMLElement)) return;
    var figure = /** @type {HTMLElement} */ (button.closest("figure"));
    var element = /** @type {HTMLElement} */ (figure.querySelector("[data-chart]"));
    var mode = button.dataset.chartMode;
    if (mode === undefined) {
      var chart = charts.get(element);
      if (chart) changeRegion(chart, WHOLE);
      return;
    }
    element.dataset.chartDrag = mode;
    figure.querySelectorAll("[data-chart-mode]").forEach(function (other) {
      other.setAttribute("aria-pressed", String(other === button));
      other.classList.toggle("btn-active", other === button);
    });
  });
  document.addEventListener("change", function (event) {
    var target = /** @type {HTMLElement} */ (event.target);
    if (!("chartFormat" in target.dataset)) return;
    var figure = /** @type {HTMLElement} */ (target.closest("figure"));
    var element = /** @type {HTMLElement} */ (figure.querySelector("[data-chart]"));
    updateImageLink(element, charts.get(element));
  });
  /* no matplotlib on the server: the page draws the chart's PNG itself, a second chart
     off-screen at the image's size, in the light theme whatever the page's (a figure for
     a document), at the zoom shown. Its canvas, under the title, over the legend (both
     HTML in uPlot, not on its canvas), on a white canvas of its own, downloaded. */
  var PNG_WIDTH = 1600;
  var PNG_HEIGHT = 1000;
  var PNG_TITLE_HEIGHT = 80;
  /* with one row, and what each other row adds */
  var PNG_LEGEND_HEIGHT = 70;
  var PNG_LEGEND_ROW = 40;
  document.addEventListener("click", function (event) {
    var button = /** @type {Element} */ (event.target).closest("[data-chart-png]");
    if (!(button instanceof HTMLElement)) return;
    var figure = /** @type {HTMLElement} */ (button.closest("figure"));
    savePng(figure, /** @type {string} */ (button.dataset.chartPng));
  });
  /** @param {HTMLElement} figure @param {string} name */
  function savePng(figure, name) {
    var element = /** @type {HTMLElement} */ (figure.querySelector("[data-chart]"));
    var spec = /** @type {ChartSpec} */ (specOf(element));
    var shown = charts.get(element);
    var region = shown === null || shown === undefined ? WHOLE : placeOf(shown).region;
    var titleHeight = spec.title === "" ? 0 : PNG_TITLE_HEIGHT;
    var stage = document.createElement("div");
    stage.dataset.theme = "composeui";
    stage.dataset.chartStage = "";
    stage.style.cssText = "position: fixed; left: -100000px; top: 0; width: " + PNG_WIDTH + "px";
    var plot = document.createElement("div");
    plot.style.height = PNG_HEIGHT - titleHeight - PNG_LEGEND_HEIGHT + "px";
    stage.appendChild(plot);
    document.body.appendChild(stage);
    var options = chartOptions(plot, spec, PNG_WIDTH, { region: region });
    options.legend = { show: false };
    // the screen's fonts would be tiny on an image this large
    options.axes.forEach(function (axis, index) {
      axis.font = "22px system-ui, sans-serif";
      axis.labelFont = "600 24px system-ui, sans-serif";
      axis.labelSize = 40;
      // a horizontal chart's left axis fits its names in this font (see `fittedAxisSize`)
      if (spec.horizontal && index === 0) return;
      axis.size = index === 0 || spec.horizontal ? 60 : 90;
    });
    options.series.slice(1).forEach(function (series, index) {
      var points = /** @type {uPlot.Series.Points} */ (series.points);
      var isLine = /** @type {ChartSeriesSpec} */ (spec.series[index]).kind === "line";
      if (isLine) points.size = 1.75 * LONE_DOT;  // as the dots of a scatter series
      if (points.show) points.size = 14;
      else if (isLine) series.width = 3;
    });
    // read before uPlot takes the options over
    var entries = legendMarks(spec, options.series.slice(1)).flatMap(function (mark, index) {
      var own = /** @type {ChartSeriesSpec} */ (spec.series[index]);
      return own.hidden ? [] : [{ name: own.name, mark: mark }];
    });
    var ink = resolveColor(plot, "var(--color-base-content)");
    var isSaved = false;
    // once its reference lines are drawn
    options.hooks.draw.push(function (chart) {
      if (isSaved) return;
      isSaved = true;
      var canvas = composePng(chart.ctx.canvas, spec.title, entries, ink, titleHeight);
      chart.destroy();
      stage.remove();
      canvas.toBlob(function (blob) {
        window.ComposeUI.saveFile(/** @type {Blob} */ (blob), name);
      });
    });
    new uPlot(options, chartData(spec), plot);
  }
  /**
   * @param {HTMLCanvasElement} plotCanvas @param {string} title
   * @param {LegendEntry[]} entries @param {string} ink
   * @param {number} titleHeight
   */
  function composePng(plotCanvas, title, entries, ink, titleHeight) {
    var canvas = document.createElement("canvas");
    var context = /** @type {CanvasRenderingContext2D} */ (canvas.getContext("2d"));
    // taller for each row past the first: the plot keeps its size. A new size clears its font
    var rows = pngLegendRows(context, entries);
    canvas.width = PNG_WIDTH;
    canvas.height = PNG_HEIGHT + Math.max(0, rows.length - 1) * PNG_LEGEND_ROW;
    context.fillStyle = "#ffffff";
    context.fillRect(0, 0, canvas.width, canvas.height);
    context.fillStyle = ink;
    context.textBaseline = "middle";
    if (title !== "") {
      context.font = "600 36px system-ui, sans-serif";
      context.textAlign = "center";
      context.fillText(title, PNG_WIDTH / 2, titleHeight / 2);
    }
    var plotHeight = PNG_HEIGHT - titleHeight - PNG_LEGEND_HEIGHT;
    context.drawImage(plotCanvas, 0, titleHeight, PNG_WIDTH, plotHeight);
    // the legend, each row centered: each series' mark, then its name
    context.font = PNG_LEGEND_FONT;
    context.textAlign = "left";
    rows.forEach(function (row, index) {
      var x = Math.max(PNG_LEGEND_MARGIN, (PNG_WIDTH - row.width) / 2);
      var y = PNG_HEIGHT - PNG_LEGEND_HEIGHT / 2 + index * PNG_LEGEND_ROW;
      row.entries.forEach(function (entry) {
        drawPngMark(context, entry.mark, x, y);
        context.fillStyle = ink;
        context.fillText(entry.name, x + pngMarkWidth(entry.mark) + 12, y);
        x += entry.width + PNG_LEGEND_GAP;
      });
    });
    return canvas;
  }
  var PNG_LEGEND_FONT = "28px system-ui, sans-serif";
  var PNG_LEGEND_GAP = 40;
  var PNG_LEGEND_MARGIN = 20;
  /** @typedef {{name: string, mark: LegendMark}} LegendEntry */
  /** @typedef {{entries: (LegendEntry & {width: number})[], width: number}} LegendRow */
  /* an image's legend in rows, as many entries in each as its width holds */
  /** @param {CanvasRenderingContext2D} context @param {LegendEntry[]} entries */
  function pngLegendRows(context, entries) {
    context.font = PNG_LEGEND_FONT;
    /** @type {LegendRow[]} */
    var rows = [];
    entries.forEach(function (entry) {
      var width = pngMarkWidth(entry.mark) + 12 + context.measureText(entry.name).width;
      var measured = { name: entry.name, mark: entry.mark, width: width };
      var row = rows[rows.length - 1];
      var widened = row === undefined ? 0 : row.width + PNG_LEGEND_GAP + width;
      if (row === undefined || widened > PNG_WIDTH - 2 * PNG_LEGEND_MARGIN) {
        rows.push({ entries: [measured], width: width });
      } else {
        row.entries.push(measured);
        row.width = widened;
      }
    });
    return rows;
  }
  /** @param {LegendMark} mark */
  function pngMarkWidth(mark) {
    return mark.kind === "line" ? 48 : 24;
  }
  /* a series' mark in an image's legend, from `x`, its middle at `y`: a filled line's without
     its area */
  /**
   * @param {CanvasRenderingContext2D} context @param {LegendMark} mark
   * @param {number} x @param {number} y
   */
  function drawPngMark(context, mark, x, y) {
    var width = pngMarkWidth(mark);
    if (mark.kind !== "line") {
      context.fillStyle = mark.color;
      context.beginPath();
      if (mark.kind === "square") {
        context.rect(x, y - 12, width, 24);
      } else {
        context.moveTo(x, y - 12);
        context.lineTo(x + width, y - 12);
        context.lineTo(x + width / 2, y + 12);
      }
      context.fill();
      return;
    }
    context.strokeStyle = mark.color;
    context.lineWidth = 3;  // the image's lines (see `savePng`)
    context.setLineDash(LINE_DASHES[mark.style]);
    context.beginPath();
    context.moveTo(x, y);
    context.lineTo(x + width, y);
    context.stroke();
  }
  /** @type {ChartRegion} */
  var WHOLE = { x: null, y: null, y2: null };
  /* a drag past this many pixels across both axes selects a rectangle, else along one */
  var FLAT_DRAG = 20;
  /* a line's lone point, a dot as wide as three times its line, in CSS pixels */
  var LONE_DOT = 6;
  /** @param {uPlot} chart */
  function placeOf(chart) {
    return /** @type {ChartPlace} */ (places.get(chart));
  }
  /** @param {ChartRegion} region */
  function isZoomed(region) {
    return region.x !== null || region.y !== null;
  }
  /* the region that the server shows, with its number */
  /** @param {HTMLElement} element @returns {ChartRegionSpec} */
  function givenRegion(element) {
    return JSON.parse(/** @type {string} */ (element.dataset.chartRegion));
  }
  /** @param {ChartRegion} region @returns {ChartRegion} */
  function withoutY2(region) {
    return { x: region.x, y: region.y, y2: null };
  }
  /* the second y axis' scale and bounds, as text; "" without one */
  /** @param {ChartSpec | HeatmapSpec} spec */
  function y2Axis(spec) {
    if ("heatmap" in spec || spec.y2 === undefined) return "";
    return JSON.stringify([spec.y2.log, spec.y2.minimum, spec.y2.maximum]);
  }
  /* `region` with the range of the second y axis: it moves as the y's does from the ranges
     shown now, so that both show the same part of the plot */
  /** @param {uPlot} chart @param {ChartRegion} region @returns {ChartRegion} */
  function withY2(chart, region) {
    var scales = chartScales(chart);
    var y2 = scales.y2;
    if (region.y === null || y2 === undefined) return withoutY2(region);
    if (region.y2 !== null || !hasRange(scales.y) || !hasRange(y2)) return region;
    var second = y2;
    var moved = region.y.map(function (value) {
      return valueAt(second, partAt(scales.y, value));
    });
    return { x: region.x, y: region.y, y2: /** @type {ChartRange} */ (moved) };
  }
  /** @param {uPlot.Scale} scale */
  function hasRange(scale) {
    return typeof scale.min === "number" && typeof scale.max === "number";
  }
  /* how far along a scale's range a value is, from 0 to 1, and back */
  /** @typedef {{distr?: uPlot.Scale["distr"], min?: number, max?: number}} Drawn */
  /** @param {Drawn} scale @param {number} value */
  function partAt(scale, value) {
    var place = scale.distr === 3 ? Math.log10 : Number;
    var low = place(/** @type {number} */ (scale.min));
    return (place(value) - low) / (place(/** @type {number} */ (scale.max)) - low);
  }
  /** @param {Drawn} scale @param {number} part */
  function valueAt(scale, part) {
    var log = scale.distr === 3;
    var place = log ? Math.log10 : Number;
    var low = place(/** @type {number} */ (scale.min));
    var value = low + part * (place(/** @type {number} */ (scale.max)) - low);
    return log ? Math.pow(10, value) : value;
  }
  /** @param {uPlot} chart @param {ChartRegion} region */
  function showRegion(chart, region) {
    drawRegion(chart, withY2(chart, region));
    var place = placeOf(chart);
    place.settled = place.region;
  }
  /* the same, which the next move of the mouse changes */
  /** @param {uPlot} chart @param {ChartRegion} region */
  function drawRegion(chart, region) {
    placeOf(chart).region = region;
    // each scale asks its range again (see `rangeShown`)
    chart.setData(chart.data);
    updateReset(chart);
  }
  /* the region that the user's gesture ends at: shown, then posted with the number of the
     app's last one shown. The server drops it if the app set another since */
  /** @param {uPlot} chart @param {ChartRegion} region */
  function changeRegion(chart, region) {
    var place = placeOf(chart);
    showRegion(chart, region);
    /** @type {Record<string, string | number>} */
    var values = { event: "region", number: place.number };
    if (region.x !== null) {
      values.x_min = region.x[0];
      values.x_max = region.x[1];
    }
    if (region.y !== null) {
      values.y_min = region.y[0];
      values.y_max = region.y[1];
    }
    postRegion(/** @type {HTMLElement} */ (place.element.closest("figure")).id, values);
  }
  /** @type {Map<string, Record<string, string | number> | null>} by the id of each figure
     whose region is being posted, the one to post next, if any */
  var regionsPosted = new Map();
  /* one region at a time, the last one once the answer to the one before is shown: each
     post leaves at once, and only the last region counts */
  /** @param {string} id @param {Record<string, string | number>} values */
  function postRegion(id, values) {
    if (regionsPosted.has(id)) {
      regionsPosted.set(id, values);
      return;
    }
    var source = document.getElementById(id + "-plot");
    if (source === null) return;  // the page left
    regionsPosted.set(id, null);
    function next() {
      var waiting = regionsPosted.get(id);
      regionsPosted.delete(id);
      if (waiting) postRegion(id, waiting);
    }
    htmx.ajax("post", "/_composeui/widget/" + id, {
      source: source,
      swap: "none",
      values: values,
    }).then(next, next);
  }
  /* the user's drag ended: the part of the plot that it selected, along one axis or both */
  /** @param {uPlot} chart */
  function zoomIntoSelection(chart) {
    var select = chart.select;
    var isTurned = chartScales(chart).x.ori === 1;
    var across = [select.left, select.width, chart.over.clientWidth];
    var down = [select.top, select.height, chart.over.clientHeight];
    var xRange = selectedRange(chart, "x", isTurned ? down : across);
    var yRange = selectedRange(chart, "y", isTurned ? across : down);
    chart.setSelect({ left: 0, top: 0, width: 0, height: 0 }, false);
    if (xRange === null && yRange === null) return;
    var old = placeOf(chart).region;
    changeRegion(chart, {
      x: xRange === null ? old.x : xRange,
      y: yRange === null ? old.y : yRange,
      y2: yRange === null ? old.y2 : null,  // as the y's (`withY2`)
    });
  }
  /* the range of a scale that a selection covers, from its start, its size and the plot's;
     null for all of it, which uPlot gives the axis that a flat drag leaves alone */
  /** @param {uPlot} chart @param {string} key @param {number[]} along @returns {ChartRange | null} */
  function selectedRange(chart, key, along) {
    var start = /** @type {number} */ (along[0]);
    var size = /** @type {number} */ (along[1]);
    if (size >= /** @type {number} */ (along[2])) return null;
    var a = valueAtPosition(chart, start, key);
    var b = valueAtPosition(chart, start + size, key);
    return a === b ? null : [Math.min(a, b), Math.max(a, b)];
  }
  /* a double click shows all the data again (uPlot's own would keep the region) */
  /** @param {uPlot} chart @returns {(event: MouseEvent) => null} */
  function zoomOut(chart) {
    return function (event) {
      var place = placeOf(chart);
      if (event.button === 0 && isZoomed(place.region) && dragMode(place) !== "") {
        changeRegion(chart, WHOLE);
      }
      return null;
    };
  }
  /* what a chart leaves to the one drawn in its place */
  /** @param {uPlot} chart @returns {ChartLeft} */
  function leftBy(chart) {
    var place = placeOf(chart);
    // a drag that the swap stops, not told to the server, leaves nothing
    return { number: place.number, region: place.settled, y2Axis: y2Axis(place.spec) };
  }
  /* a chart's scales: the x and the y, which every chart has, and the second y */
  /** @param {uPlot} chart @returns {ChartScales} */
  function chartScales(chart) {
    return /** @type {ChartScales} */ (chart.scales);
  }
  /* the charts shown, or waiting for a width; those swapped out moved into an element of
     the same version, else destroyed */
  function syncCharts() {
    /** @type {Map<string, {chart: uPlot | null | undefined, version: string | undefined}>}
        the charts swapped out, by their element's id */
    var left = new Map();
    charts.forEach(function (chart, element) {
      if (element.isConnected) return;
      charts.delete(element);
      /** @type {ResizeObserver} */ (element.chartObserver).disconnect();
      left.set(element.id, { chart: chart, version: element.dataset.chartVersion });
    });
    document.querySelectorAll("[data-chart]").forEach(function (element) {
      if (!(element instanceof HTMLElement) || charts.has(element)) return;
      var old = left.get(element.id);
      var version = element.dataset.chartVersion;
      if (old !== undefined && old.chart && version !== undefined && old.version === version) {
        left.delete(element.id);
        moveChart(old.chart, element);
      } else {
        charts.set(element, null);
      }
      observeChart(element);
    });
    charts.forEach(function (chart, element) {
      if (element.dataset.chartVersion === undefined) return;  // a heatmap, which has no points
      askPoints(element);
      if (chart === null) return;
      var place = placeOf(chart);
      if (place.points !== pointsElement(element)) {
        showPoints(chart, place);  // swapped alone
        updateImageLink(element, chart);
      }
    });
    left.forEach(function (old, id) {
      if (old.chart === null || old.chart === undefined) return;
      chartsLeft.set(id, leftBy(old.chart));
      old.chart.destroy();
    });
  }
  /* drawn once it has a width, then at its element's size: a chart moved into it takes its
     height too */
  /** @param {HTMLElement} element */
  function observeChart(element) {
    var observer = new ResizeObserver(function () {
      var chart = charts.get(element);
      var width = element.clientWidth;
      if (width === 0) return;
      if (chart === null) {
        drawChart(element, chartsLeft.get(element.id));
        chartsLeft.delete(element.id);
      } else if (
        chart !== undefined && (chart.width !== width || chart.height !== element.clientHeight)
      ) {
        chart.setSize({ width: width, height: element.clientHeight });
      }
    });
    element.chartObserver = observer;
    observer.observe(element);
  }
  /* the theme changed: each chart drawn again in its colors, at the same zoom */
  function redrawCharts() {
    charts.forEach(function (chart, element) {
      if (chart === null) return;
      var left = leftBy(chart);
      chart.destroy();
      drawChart(element, left);
    });
  }
  window.matchMedia("(prefers-color-scheme: dark)").addEventListener("change", redrawCharts);
  /* `drawn`: each element drawn, or waiting for a width (null), to its uPlot */
  window.ComposeUI.charts = {sync: syncCharts, redraw: redrawCharts, drawn: charts};
})();
