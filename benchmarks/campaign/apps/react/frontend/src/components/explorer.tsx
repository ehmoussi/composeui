import { useEffect, useMemo, useReducer, useSyncExternalStore } from "react"

import { FilterPanel } from "@/components/filter-panel"
import { Histogram } from "@/components/histogram"
import { ParallelAxes } from "@/components/parallel-axes"
import { PointsChart } from "@/components/points-chart"
import { RunsTable } from "@/components/runs-table"
import { Button } from "@/components/ui/button"
import { WarmUp } from "@/components/warm-up"
import { useLateValue } from "@/hooks/use-late-value"
import { useRunsTable } from "@/hooks/use-runs-table"
import { type Campaign } from "@/lib/campaign"
import { downloadCsv } from "@/lib/csv"
import { type Decision, getDecisionBook } from "@/lib/decisions"
import { changeExplorer, startExplorer, type View } from "@/lib/explorer"
import { type FilterName, findBounds, findShown, POINTS_CHARTS, type Range } from "@/lib/filters"
import { makeLink } from "@/lib/link"

/** Everything on a campaign. Another campaign gets another one, which starts from nothing. */
export function Explorer({ campaign, view }: { campaign: Campaign; view: View }) {
  const [state, dispatch] = useReducer(changeExplorer, { campaign, view }, startExplorer)
  const { filters, selections, current, pointed } = state
  const book = getDecisionBook(campaign.size)
  const { decisions, kept, rejected, canUndo, canRedo, notice, isConnected } = useSyncExternalStore(
    book.subscribe,
    book.getSnapshot
  )

  const shown = findShown(campaign, findBounds(campaign, filters, selections))
  const table = useRunsTable(campaign, decisions)
  const rows = table.getRowModel().rows.filter(({ index }) => shown.mask[index])
  // the lines of the parallel axes are the longest to draw: they would slow a drag down for the
  // other charts, and follow when the hand stops
  const conditions = useMemo(() => ({ filters, selections }), [filters, selections])
  const lateConditions = useLateValue(conditions, 150)

  const filter = (name: FilterName, range: Range) => dispatch({ type: "filter", name, range })
  const point = (run: number | null) => dispatch({ type: "point", run })
  const decide = (decision: Decision | "") => {
    if (current !== null) book.decide(current, decision)
  }

  useEffect(() => {
    const handleKey = (event: KeyboardEvent) => {
      if (!(event.ctrlKey || event.metaKey) || event.key.toLowerCase() !== "z") return
      event.preventDefault()
      if (event.shiftKey) book.redo()
      else book.undo()
    }
    window.addEventListener("keydown", handleKey)
    return () => window.removeEventListener("keydown", handleKey)
  }, [book])

  return (
    <div className="flex min-h-0 flex-1 gap-3 px-3 pb-3">
      <aside className="flex w-56 shrink-0 flex-col gap-5 pt-1">
        <p className="text-base font-semibold tabular-nums">
          {shown.count} of {campaign.size} runs
        </p>
        <FilterPanel filters={filters} onFilter={filter} />
        <Button variant="outline" onClick={() => dispatch({ type: "reset" })}>
          Reset filters
        </Button>
        <div className="flex gap-2">
          <Button
            variant="outline"
            size="sm"
            className="flex-1"
            onClick={() => navigator.clipboard.writeText(makeLink(campaign.size, state))}
          >
            Copy link
          </Button>
          <Button
            variant="outline"
            size="sm"
            className="flex-1"
            onClick={() => {
              const runs = rows.map(({ original }) => original.number)
              downloadCsv(campaign, runs, decisions)
            }}
          >
            Download CSV
          </Button>
        </div>
        <div role="status" className="flex flex-col gap-2 text-sm text-red-700">
          {!isConnected && (
            <p>
              Connection lost: the decisions of the others may be missing, and yours will be sent
              when it is back.
            </p>
          )}
          {notice && <p>{notice}</p>}
        </div>
      </aside>
      <main className="flex min-w-0 flex-1 flex-col gap-2">
        <div className="grid h-[40%] shrink-0 grid-cols-2 gap-2">
          {POINTS_CHARTS.map(({ title, x, y }) => (
            <PointsChart
              key={title}
              title={title}
              x={x}
              y={y}
              campaign={campaign}
              shown={shown}
              decisions={decisions}
              current={current}
              pointed={pointed}
              selection={selections[title]}
              onSelect={(selection) => dispatch({ type: "select", title, selection })}
              onPoint={point}
            />
          ))}
        </div>
        <div className="grid h-[25%] shrink-0 grid-cols-4 gap-2">
          <Histogram
            title="Fin heights"
            campaign={campaign}
            shown={shown}
            column="Fin height (mm)"
            range={[10, 60]}
            bars={25}
            ticks={[10, 20, 30, 40, 50, 60]}
          />
          <Histogram
            title="Powers"
            campaign={campaign}
            shown={shown}
            column="Power (W)"
            range={[20, 120]}
            bars={20}
            ticks={[20, 40, 60, 80, 100, 120]}
          />
          <WarmUp campaign={campaign} current={current} pointed={pointed} />
          <ParallelAxes campaign={campaign} {...lateConditions} onFilter={filter} />
        </div>
        <div className="flex items-center gap-1.5 text-sm tabular-nums">
          <Button size="sm" disabled={current === null} onClick={() => decide("Kept")}>
            Keep
          </Button>
          <Button size="sm" disabled={current === null} onClick={() => decide("Rejected")}>
            Reject
          </Button>
          <Button
            size="sm"
            variant="outline"
            disabled={current === null}
            onClick={() => decide("")}
          >
            Clear
          </Button>
          <Button
            size="sm"
            variant="outline"
            className="ml-3"
            disabled={!canUndo}
            onClick={book.undo}
          >
            Undo
          </Button>
          <Button size="sm" variant="outline" disabled={!canRedo} onClick={book.redo}>
            Redo
          </Button>
          <span className="ml-auto w-36">{`Pointed: ${nameRun(pointed)}`}</span>
          <span className="w-36">{`Current: ${nameRun(current)}`}</span>
          <span>{`Kept: ${kept}, rejected: ${rejected}`}</span>
        </div>
        <RunsTable
          table={table}
          rows={rows}
          decisions={decisions}
          current={current}
          onPick={(run) => dispatch({ type: "pick", run })}
          onDecide={decide}
        />
      </main>
    </div>
  )
}

function nameRun(run: number | null): string {
  return run === null ? "none" : `run ${run}`
}
