import { useState } from "react"
import {
  createColumnHelper,
  createSortedRowModel,
  functionalUpdate,
  type Row,
  rowSortingFeature,
  sortFn_basic,
  type SortingState,
  tableFeatures,
  useTable,
} from "@tanstack/react-table"

import { type Campaign, COLUMNS, formatValue, readValue } from "@/lib/campaign"
import { type Decision } from "@/lib/decisions"

interface Run {
  number: number
  /** What the run had when the user sorted by decision: a later decision moves no row. */
  sortedDecision: Decision | undefined
}

const features = tableFeatures({ rowSortingFeature, sortedRowModel: createSortedRowModel() })
const helper = createColumnHelper<typeof features, Run>()

export type RunRow = Row<typeof features, Run>
export type RunsTable = ReturnType<typeof useRunsTable>

function makeColumns(campaign: Campaign) {
  return helper.columns([
    helper.accessor("number", { header: "Run", sortFn: sortFn_basic }),
    ...COLUMNS.map(({ name }) =>
      helper.accessor(({ number }) => readValue(campaign.columns[name], number), {
        id: name,
        header: name,
        cell: ({ row }) => formatValue(campaign.columns[name], row.original.number),
        sortFn: sortFn_basic,
        sortUndefined: "last",
      })
    ),
    helper.accessor("sortedDecision", {
      header: "Decision",
      sortFn: sortFn_basic,
      sortUndefined: "last",
    }),
  ])
}

/**
 * The table of all the runs of a campaign, which sorts them. The filters are those of the whole
 * page and stay out of it: a drag then neither makes the rows again nor sorts them again.
 */
export function useRunsTable(campaign: Campaign, decisions: ReadonlyMap<number, Decision>) {
  const [sorting, setSorting] = useState<SortingState>([])
  const [sortedDecisions, setSortedDecisions] = useState<ReadonlyMap<number, Decision>>()
  const columns = makeColumns(campaign)
  const data = Array.from({ length: campaign.size }, (_, index): Run => {
    return { number: index + 1, sortedDecision: sortedDecisions?.get(index + 1) }
  })
  return useTable({
    features,
    columns,
    data,
    state: { sorting },
    onSortingChange: (updater) => {
      const next = functionalUpdate(updater, sorting)
      setSorting(next)
      if (next[0].id === "sortedDecision") setSortedDecisions(decisions)
    },
    sortDescFirst: false,
    enableSortingRemoval: false,
    enableMultiSort: false,
  })
}
