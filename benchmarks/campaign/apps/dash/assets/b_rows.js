/* The rows of the table: the grid asks for those that it shows, and not for the 50,000. */
"use strict";

class RowSource {
  /** Give the rows of a campaign, a `Runs`. */
  open(runs) {
    this.runs = runs;
    this.sortedBy = null;
    /** The decisions to show, by run. */
    this.decided = new Map();
  }

  getRows({ startRow, endRow, sortModel, successCallback }) {
    this.sort(sortModel[0]);
    const { rows } = this.runs;
    const shown = Array.from(rows.subarray(startRow, endRow), (index) => this.getCells(index + 1));
    successCallback(shown, rows.length);
  }

  getCells(run) {
    return [run, ...this.runs.names.map((_, column) => this.runs.text(column, run))];
  }

  /** Sort the runs once, and not at each change of a decision: a decision moves no row. */
  sort(wanted) {
    const { runs, decided } = this;
    const sortedBy = wanted ? `${wanted.colId} ${wanted.sort}` : "";
    if (sortedBy === this.sortedBy) return;
    this.sortedBy = sortedBy;
    let keys = runs.columns[Number(wanted?.colId) - 1];
    if (!wanted || wanted.colId === "0") keys = runs.order.slice().sort();
    if (wanted?.colId === "decision") {
      const ranks = { Kept: 0, Rejected: 1 };
      keys = Array.from(runs.inside, (_, index) => ranks[decided.get(index + 1)] ?? 2);
    }
    runs.sort(keys, wanted?.sort === "desc");
  }
}
