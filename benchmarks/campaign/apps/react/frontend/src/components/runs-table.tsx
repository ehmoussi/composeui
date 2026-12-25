import { type KeyboardEvent, useEffect, useRef } from "react"
import { FlexRender } from "@tanstack/react-table"
import { useVirtualizer } from "@tanstack/react-virtual"

import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"
import { type RunRow, type RunsTable as Runs } from "@/hooks/use-runs-table"
import { type Decision } from "@/lib/decisions"
import { cn } from "@/lib/utils"

const ROW_HEIGHT = 24
const HEADER_HEIGHT = 36
/** The rows are placed one by one, so each one lays its cells out in the same columns. */
const LAYOUT =
  "grid grid-cols-[3.5rem_3rem_repeat(5,minmax(4.5rem,1fr))_8rem_repeat(3,minmax(4.5rem,1fr))_5rem]"
const ARIA_SORT = { asc: "ascending", desc: "descending" } as const

export interface RunsTableProps {
  table: Runs
  /** The rows of the runs shown, in the order of the table. */
  rows: RunRow[]
  decisions: ReadonlyMap<number, Decision>
  current: number | null
  onPick: (run: number) => void
  onDecide: (decision: Decision | "") => void
}

/** The runs shown. Only the rows in view are in the page. */
export function RunsTable({ table, rows, decisions, current, onPick, onDecide }: RunsTableProps) {
  const box = useRef<HTMLTableElement>(null)
  const virtualizer = useVirtualizer({
    count: rows.length,
    getScrollElement: () => box.current,
    estimateSize: () => ROW_HEIGHT,
    overscan: 8,
    // the header stays over the first rows in view
    scrollPaddingEnd: HEADER_HEIGHT,
  })

  const { sorting } = table.state
  useEffect(() => {
    box.current?.scrollTo({ top: 0 })
  }, [sorting])

  const step = (by: 1 | -1) => {
    const index =
      current === null ? 0 : rows.findIndex(({ original }) => original.number === current) + by
    if (index < 0 || index >= rows.length) return
    onPick(rows[index].original.number)
    virtualizer.scrollToIndex(index)
  }

  const handleKey = (event: KeyboardEvent) => {
    if (event.ctrlKey || event.metaKey || event.altKey) return
    const actions: Record<string, () => void> = {
      arrowdown: () => step(1),
      arrowup: () => step(-1),
      k: () => onDecide("Kept"),
      r: () => onDecide("Rejected"),
      u: () => onDecide(""),
    }
    const action = actions[event.key.toLowerCase()]
    if (!action) return
    event.preventDefault()
    action()
  }

  return (
    // the table itself scrolls, and not the box that shadcn/ui puts around it: its header can
    // then stay in view
    <div className="min-h-0 flex-1 overflow-hidden rounded-lg border has-[[role=grid]:focus-visible]:border-ring *:data-[slot=table-container]:h-full">
      <Table
        ref={box}
        role="grid"
        aria-label="Runs"
        aria-rowcount={rows.length + 1}
        aria-activedescendant={current === null ? undefined : `run-${current}`}
        tabIndex={0}
        onKeyDown={handleKey}
        className="block h-full overflow-auto text-xs tabular-nums outline-none"
      >
        <TableHeader className="sticky top-0 z-10 block bg-muted">
          {table.getHeaderGroups().map(({ id, headers }) => (
            <TableRow key={id} className={LAYOUT} style={{ height: HEADER_HEIGHT }}>
              {headers.map((header) => {
                const sorted = header.column.getIsSorted()
                return (
                  <TableHead
                    key={header.id}
                    aria-sort={sorted ? ARIA_SORT[sorted] : undefined}
                    className="flex h-full p-0 whitespace-normal"
                  >
                    <button
                      type="button"
                      onClick={header.column.getToggleSortingHandler()}
                      className="flex-1 cursor-pointer px-2 text-right leading-tight outline-none hover:bg-accent focus-visible:underline"
                    >
                      <FlexRender header={header} />
                      {sorted && <span aria-hidden> {sorted === "desc" ? "▼" : "▲"}</span>}
                    </button>
                  </TableHead>
                )
              })}
            </TableRow>
          ))}
        </TableHeader>
        <TableBody className="relative block" style={{ height: virtualizer.getTotalSize() }}>
          {virtualizer.getVirtualItems().map(({ index, start }) => {
            const run = rows[index].original.number
            return (
              <VirtualRow
                key={run}
                row={rows[index]}
                index={index}
                top={start}
                isCurrent={run === current}
                decision={decisions.get(run)}
                onPick={onPick}
              />
            )
          })}
        </TableBody>
      </Table>
    </div>
  )
}

interface VirtualRowProps {
  row: RunRow
  index: number
  top: number
  isCurrent: boolean
  decision: Decision | undefined
  onPick: (run: number) => void
}

function VirtualRow({ row, index, top, isCurrent, decision, onPick }: VirtualRowProps) {
  const run = row.original.number
  return (
    <TableRow
      id={`run-${run}`}
      aria-rowindex={index + 2}
      aria-selected={isCurrent}
      data-state={isCurrent ? "selected" : undefined}
      onClick={() => onPick(run)}
      style={{ height: ROW_HEIGHT, transform: `translateY(${top}px)` }}
      className={cn(
        LAYOUT,
        "absolute inset-x-0 top-0 cursor-default transition-none data-[state=selected]:bg-amber-200"
      )}
    >
      {row.getAllCells().map((cell) => (
        <TableCell key={cell.id} className="px-2 py-0 text-right leading-6 first:font-medium">
          {cell.column.id === "sortedDecision" ? (
            <span className={decision === "Kept" ? "text-emerald-700" : "text-red-600"}>
              {decision}
            </span>
          ) : (
            <FlexRender cell={cell} />
          )}
        </TableCell>
      ))}
    </TableRow>
  )
}
