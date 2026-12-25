/**
 * The decisions of the team, and the steps of "Undo" of this page.
 *
 * A decision shows at once, over what the server said last, until the server has it. The page
 * numbers its changes and sends them in order; the server applies each number once, so the page
 * can send again those that it is not sure of when a connection comes back.
 */

import { type Size } from "@/lib/campaign"

export type Decision = "Kept" | "Rejected"

/** What a run has. The stamp names the change that gave it, also when it removed a decision. */
interface Mark {
  decision: Decision | ""
  stamp: string
}

interface Change extends Mark {
  number: number
  run: number
  /** For "Undo": the stamp that the run must still have. */
  expected: string | null
}

interface Step {
  run: number
  before: Mark
  after: Mark
  /** The number of the change that did the step last, and of the one that took it back. */
  done: number
  undone?: number
}

interface Message {
  marks: [run: number, decision: Decision | "", stamp: string][]
  received: number
  refused: number[]
  previous: Record<number, [decision: Decision | "", stamp: string]>
}

export interface DecisionsSnapshot {
  decisions: ReadonlyMap<number, Decision>
  kept: number
  rejected: number
  canUndo: boolean
  canRedo: boolean
  /** Why the last "Undo" changed nothing. */
  notice: string
  isConnected: boolean
}

/** The server writes every 2 seconds at least: after this silence (ms), the network is cut. */
const SILENCE = 4500
const RETRY = 1000

const NO_MARK: Mark = { decision: "", stamp: "" }

export class DecisionBook {
  private readonly page = crypto.randomUUID()
  private readonly address: string
  private readonly listeners = new Set<() => void>()
  /** What the server said last. */
  private readonly marks = new Map<number, Mark>()
  /** The changes that the server has not confirmed. */
  private pending: Change[] = []
  private lastNumber = 0
  private undoable: Step[] = []
  private redoable: Step[] = []
  private notice = ""
  private isConnected = true
  private socket?: WebSocket
  private watch?: number
  private snapshot: DecisionsSnapshot = this.takeSnapshot()

  constructor(size: Size) {
    this.address = `/api/campaigns/${size}/decisions?page=${this.page}`
  }

  // for `useSyncExternalStore`

  subscribe = (listener: () => void) => {
    if (!this.socket) this.connect()
    this.listeners.add(listener)
    return () => {
      this.listeners.delete(listener)
      this.leaveWhenDone()
    }
  }

  getSnapshot = () => this.snapshot

  // what the user does

  decide(run: number, decision: Decision | "") {
    const before = this.getMark(run)
    if (before.decision === decision) return
    this.redoable = []
    this.notice = ""
    this.doStep(run, before, decision)
    this.publish()
  }

  undo = () => {
    const step = this.undoable.pop()
    if (!step) return
    this.notice = ""
    if (this.getMark(step.run).stamp === step.after.stamp) {
      step.undone = this.send(step.run, step.before, step.after.stamp)
      this.redoable.push(step)
    } else {
      this.noteConflict(step)
    }
    this.publish()
  }

  redo = () => {
    const step = this.redoable.pop()
    if (!step) return
    this.notice = ""
    const before = this.getMark(step.run)
    if (before.decision !== step.after.decision) {
      this.doStep(step.run, before, step.after.decision)
    }
    this.publish()
  }

  forgetSteps() {
    this.undoable = []
    this.redoable = []
    this.notice = ""
    this.publish()
  }

  private doStep(run: number, before: Mark, decision: Decision | "") {
    const after = { decision, stamp: `${this.page}:${this.lastNumber + 1}` }
    this.undoable.push({ run, before, after, done: this.send(run, after, null) })
  }

  private noteConflict(step: Step) {
    this.notice = `Undo: run ${step.run} was changed by someone else`
  }

  /** Get what a run has, with the changes that the server does not have yet. */
  private getMark(run: number): Mark {
    const change = this.pending.findLast((one) => one.run === run)
    return change ?? this.marks.get(run) ?? NO_MARK
  }

  private publish() {
    this.snapshot = this.takeSnapshot()
    this.listeners.forEach((listener) => listener())
  }

  private takeSnapshot(): DecisionsSnapshot {
    const decisions = new Map<number, Decision>()
    for (const [run, { decision }] of this.marks) if (decision) decisions.set(run, decision)
    for (const { run, decision } of this.pending) {
      if (decision) decisions.set(run, decision)
      else decisions.delete(run)
    }
    let kept = 0
    for (const decision of decisions.values()) if (decision === "Kept") kept++
    return {
      decisions,
      kept,
      rejected: decisions.size - kept,
      canUndo: this.undoable.length > 0,
      canRedo: this.redoable.length > 0,
      notice: this.notice,
      isConnected: this.isConnected,
    }
  }

  // the server

  private send(run: number, { decision, stamp }: Mark, expected: string | null): number {
    const change = { number: ++this.lastNumber, run, decision, stamp, expected }
    this.pending.push(change)
    if (this.socket?.readyState === WebSocket.OPEN) this.socket.send(JSON.stringify([change]))
    return change.number
  }

  private connect() {
    const socket = new WebSocket(this.address)
    this.socket = socket
    this.expectNews()
    socket.onopen = () => {
      if (this.pending.length) socket.send(JSON.stringify(this.pending))
    }
    socket.onmessage = ({ data }) => {
      if (socket !== this.socket) return
      this.expectNews()
      this.receive(JSON.parse(data))
    }
    socket.onclose = () => {
      if (socket === this.socket) this.reconnect(RETRY)
    }
  }

  /** Close the connection of a campaign that is no longer open, once the server has it all. */
  private leaveWhenDone() {
    if (this.listeners.size || this.pending.length || !this.socket) return
    clearTimeout(this.watch)
    const socket = this.socket
    this.socket = undefined
    socket.close()
  }

  /** Connect again if the server stays silent: a network that is cut closes no connection. */
  private expectNews() {
    clearTimeout(this.watch)
    this.watch = window.setTimeout(() => this.reconnect(0), SILENCE)
  }

  private reconnect(delay: number) {
    const former = this.socket
    clearTimeout(this.watch)
    this.watch = window.setTimeout(() => {
      this.connect()
      former?.close()
    }, delay)
    if (this.isConnected) {
      this.isConnected = false
      this.publish()
    }
  }

  private receive({ marks, received, refused, previous }: Message) {
    const isNews = marks.length > 0 || refused.length > 0 || !this.isConnected
    this.isConnected = true
    for (const [run, decision, stamp] of marks) this.marks.set(run, { decision, stamp })
    const isWaiting = this.pending.length > 0
    this.pending = this.pending.filter(({ number }) => number > received)
    for (const step of [...this.undoable, ...this.redoable]) {
      // a colleague's change can have reached the server just before the step
      const before = previous[step.done]
      if (before) step.before = { decision: before[0], stamp: before[1] }
    }
    for (const step of this.redoable) {
      if (step.undone && refused.includes(step.undone)) this.noteConflict(step)
    }
    this.redoable = this.redoable.filter(({ undone }) => !undone || !refused.includes(undone))
    if (isNews || isWaiting) this.publish()
    this.leaveWhenDone()
  }
}

const books = new Map<Size, DecisionBook>()

export function getDecisionBook(size: Size): DecisionBook {
  let book = books.get(size)
  if (!book) books.set(size, (book = new DecisionBook(size)))
  return book
}
