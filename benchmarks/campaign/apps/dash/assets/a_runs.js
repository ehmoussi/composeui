/* The runs of a campaign in the browser: what is inside the filters, and in which order. */
"use strict";

/** What stands for the missing result of a failed run: see `runs.py`. */
const MISSING = 65535;

class Runs {
  /** Get the runs from the columns that `runs.py` packs: whole numbers, 1234 for 12.34. */
  constructor(size, buffer, decimals) {
    const names = Object.keys(decimals);
    this.size = size;
    this.count = buffer.byteLength / 2 / names.length;
    this.names = names;
    this.scales = names.map((name) => 10 ** decimals[name]);
    this.columns = names.map(
      (_, index) => new Uint16Array(buffer, index * this.count * 2, this.count),
    );
    /** The temperatures of the curves that the page has shown, by run. */
    this.curves = new Map();
    /** The positions of the runs in the order of the table. */
    this.order = Uint32Array.from({ length: this.count }, (_, index) => index);
    this.show(new Uint8Array(this.count).fill(1));
  }

  static async fetch(size, address, decimals) {
    const response = await fetch(address);
    if (!response.ok) throw new Error(`${address}: ${response.status}`);
    return new Runs(size, await response.arrayBuffer(), decimals);
  }

  column(name) {
    const index = this.names.indexOf(name);
    return [this.columns[index], this.scales[index]];
  }

  value(name, run) {
    const [column, scale] = this.column(name);
    return column[run - 1] === MISSING ? null : column[run - 1] / scale;
  }

  /** The text of a cell of the table, with the decimals of its column. */
  text(index, run) {
    const value = this.columns[index][run - 1];
    const scale = this.scales[index];
    return value === MISSING ? "" : (value / scale).toFixed(Math.log10(scale));
  }

  /** Keep the runs inside each of the ranges: `{ name, low, high }`, limits included. */
  filter(ranges) {
    const inside = new Uint8Array(this.count).fill(1);
    for (const { name, low, high } of ranges) {
      const [column, scale] = this.column(name);
      // whole numbers have no rounding error: 0.5 + 7 * 0.1 is over 1.2
      const [from, to] = [low * scale, high * scale].map((end) => Number(end.toFixed(6)));
      for (let index = 0; index < this.count; index++) {
        const value = column[index];
        if (value === MISSING || value < from || value > to) inside[index] = 0;
      }
    }
    this.show(inside);
  }

  show(inside) {
    this.inside = inside;
    this.rows = this.order.filter((index) => inside[index]);
  }

  isShown(run) {
    return Boolean(this.inside[run - 1]);
  }

  /** Sort all the runs by keys, the smallest first. The runs without a key are last, both ways. */
  sort(keys, isDownward) {
    const way = isDownward ? -1 : 1;
    const hasKey = (index) => keys[index] !== MISSING;
    this.order = Uint32Array.from({ length: this.count }, (_, index) => index).sort(
      (one, other) => hasKey(other) - hasKey(one) || way * (keys[one] - keys[other]) || one - other,
    );
    this.show(this.inside);
  }

  /** Get the points of each group of runs that have results, for a chart: `groups` gives the
   * group of each run. */
  points(xName, yName, groups, groupCount) {
    const [xs, xScale] = this.column(xName);
    const [ys, yScale] = this.column(yName);
    const sizes = new Array(groupCount).fill(0);
    for (let index = 0; index < this.count; index++) {
      if (ys[index] !== MISSING) sizes[groups[index]]++;
    }
    const points = sizes.map((size) => ({
      x: new Float64Array(size),
      y: new Float64Array(size),
      customdata: new Array(size),
    }));
    const ends = new Array(groupCount).fill(0);
    for (let index = 0; index < this.count; index++) {
      if (ys[index] === MISSING) continue;
      const { x, y, customdata } = points[groups[index]];
      const end = ends[groups[index]]++;
      x[end] = xs[index] / xScale;
      y[end] = ys[index] / yScale;
      customdata[end] = index + 1;
    }
    return points;
  }

  /** Get the values of the runs shown that have results, by column, for the parallel axes. */
  lines(names) {
    const [results] = this.column(names[0]);
    const rows = this.rows.filter((index) => results[index] !== MISSING);
    return names.map((name) => {
      const [column, scale] = this.column(name);
      return Array.from(rows, (index) => column[index] / scale);
    });
  }

  /** Count the runs shown in bars from `low` to `high`. The last bar takes its two edges. */
  histogram(name, low, high, bars) {
    const [column, scale] = this.column(name);
    const width = ((high - low) * scale) / bars;
    const counts = new Array(bars).fill(0);
    for (const index of this.rows) {
      const bar = Math.floor((column[index] - low * scale) / width);
      counts[Math.min(bar, bars - 1)]++;
    }
    return counts;
  }
}
