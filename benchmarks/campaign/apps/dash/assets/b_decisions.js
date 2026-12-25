/* The decisions, as this page shows them: at once for its own, then as the server orders them. */
"use strict";

class Decisions {
  constructor() {
    /** The name of this page for the server. A reload makes a new page. */
    this.page = `${Date.now().toString(36)}-${Math.random().toString(36).slice(2)}`;
    /** The last version of the server that this page knows. */
    this.since = 0;
    /** The last change of each run that the server gave, by size of campaign then by run. */
    this.saved = {};
    /** The decisions that the server does not have yet, the oldest first. */
    this.waiting = [];
    this.lastNumber = 0;
    /** For each run, the last number that a decision here can have before the change of another. */
    this.changedByOthers = {};
    this.forget();
  }

  /** Empty the steps of "Undo" and "Redo". */
  forget() {
    this.done = [];
    this.undone = [];
    this.message = "";
  }

  /** Get the decisions to show, by run. */
  of(size) {
    const shown = new Map();
    for (const [run, change] of this.saved[size] ?? []) {
      if (change.decision) shown.set(run, change.decision);
    }
    for (const request of this.waiting) {
      if (request.size !== size) continue;
      if (request.decision) shown.set(request.run, request.decision);
      else shown.delete(request.run);
    }
    return shown;
  }

  /** Get the decision of a run, without those of the others. */
  get(size, run) {
    const last = this.waiting.findLast((one) => one.size === size && one.run === run);
    return (last ?? this.saved[size]?.get(run))?.decision ?? "";
  }

  /** Decide on a run, as a new step. */
  decide(size, run, decision) {
    this.message = "";
    const before = this.get(size, run);
    if (decision === before) return;
    this.done.push({ size, run, before, after: decision, number: this.ask(size, run, decision) });
    this.undone = [];
  }

  ask(size, run, decision, undoes = null) {
    const number = ++this.lastNumber;
    this.waiting.push({ number, size, run, decision, undoes });
    return number;
  }

  undo() {
    this.message = "";
    const step = this.done.pop();
    if (!step) return;
    const { size, run, before, number } = step;
    if ((this.changedByOthers[`${size} ${run}`] ?? 0) >= number) {
      this.refuse(run);
      return;
    }
    step.undoneBy = this.ask(size, run, before, number);
    this.undone.push(step);
  }

  redo() {
    this.message = "";
    const step = this.undone.pop();
    if (!step) return;
    // another page can have changed the run since: "Undo" then gives back its decision
    step.before = this.get(step.size, step.run);
    if (step.before === step.after) return;
    step.number = this.ask(step.size, step.run, step.after);
    this.done.push(step);
  }

  refuse(run) {
    this.message = `Undo: run ${run} was changed by someone else`;
  }

  /** Take what the server tells, and say whether changes are missing before it. */
  receive({ since, changes, saved = [], refused = [] }) {
    for (const change of changes) {
      const runs = (this.saved[change.size] ??= new Map());
      if ((runs.get(change.run)?.version ?? 0) >= change.version) continue;
      runs.set(change.run, change);
      if (change.page === this.page) continue;
      // what this page has not saved yet comes after that change
      const next = this.waiting.find((one) => one.size === change.size && one.run === change.run);
      this.changedByOthers[`${change.size} ${change.run}`] = next
        ? next.number - 1
        : this.lastNumber;
    }
    for (const step of this.undone.filter((one) => refused.includes(one.undoneBy))) {
      this.refuse(step.run);
    }
    this.undone = this.undone.filter((step) => !refused.includes(step.undoneBy));
    this.waiting = this.waiting.filter((request) => !saved.includes(request.number));
    if (since > this.since) return true;
    this.since = Math.max(this.since, ...changes.map((change) => change.version));
    return false;
  }
}
