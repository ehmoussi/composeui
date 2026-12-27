import {
  createColumnHelper,
  createPaginatedRowModel,
  createSortedRowModel,
  rowPaginationFeature,
  rowSortingFeature,
  sortFn_basic,
  tableFeatures,
  useTable,
} from "@tanstack/react-table"
import { ArrowDownIcon, ArrowUpDownIcon, ArrowUpIcon } from "lucide-react"

import { Button } from "@/components/ui/button"
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"
import { formatG } from "@/lib/format"
import { getInputLabel, type Point } from "@/lib/study"

const features = tableFeatures({
  rowPaginationFeature,
  rowSortingFeature,
  paginatedRowModel: createPaginatedRowModel(),
  sortedRowModel: createSortedRowModel(),
  sortFns: { basic: sortFn_basic },
})

const columnHelper = createColumnHelper<typeof features, Point>()
const SORT_ICONS = { asc: ArrowUpIcon, desc: ArrowDownIcon, none: ArrowUpDownIcon }

function makeColumns(inputs: string[]) {
  return columnHelper.columns([
    columnHelper.accessor("number", { header: "Point" }),
    ...inputs.map((name, index) =>
      columnHelper.accessor((point) => point.values[index], {
        id: name,
        header: getInputLabel(name),
        cell: (context) => formatG(context.getValue()),
      })
    ),
    columnHelper.accessor("highest", {
      header: "Highest (°C)",
      cell: (context) => context.getValue()?.toFixed(2),
      sortUndefined: "last",
    }),
    columnHelper.accessor("state", { header: "State" }),
    columnHelper.accessor("error", { header: "Error" }),
  ])
}

export function PointsTable({ inputs, points }: { inputs: string[]; points: Point[] }) {
  const table = useTable({
    features,
    data: points,
    columns: makeColumns(inputs),
    defaultColumn: { sortFn: "basic" },
    // the rows change once a second while a study runs: keep the page that the user reads
    autoResetPageIndex: false,
  })
  const { pageIndex } = table.state.pagination

  return (
    <div className="flex flex-col gap-2">
      <Table>
        <TableHeader>
          {table.getHeaderGroups().map((headerGroup) => (
            <TableRow key={headerGroup.id}>
              {headerGroup.headers.map((header) => {
                const sorted = header.column.getIsSorted()
                const SortIcon = SORT_ICONS[sorted || "none"]
                return (
                  <TableHead key={header.id} aria-sort={sorted ? `${sorted}ending` : undefined}>
                    <Button
                      variant="ghost"
                      size="sm"
                      className="-ml-2.5"
                      onClick={header.column.getToggleSortingHandler()}
                    >
                      <table.FlexRender header={header} />
                      <SortIcon />
                    </Button>
                  </TableHead>
                )
              })}
            </TableRow>
          ))}
        </TableHeader>
        <TableBody>
          {table.getRowModel().rows.map((row) => (
            <TableRow key={row.id}>
              {row.getAllCells().map((cell) => (
                <TableCell key={cell.id} className="tabular-nums">
                  <table.FlexRender cell={cell} />
                </TableCell>
              ))}
            </TableRow>
          ))}
        </TableBody>
      </Table>
      <div className="flex items-center justify-end gap-2">
        <span className="text-sm text-muted-foreground">
          {`Page ${pageIndex + 1} of ${table.getPageCount()}`}
        </span>
        <Button
          variant="outline"
          size="sm"
          onClick={() => table.previousPage()}
          disabled={!table.getCanPreviousPage()}
        >
          Previous
        </Button>
        <Button
          variant="outline"
          size="sm"
          onClick={() => table.nextPage()}
          disabled={!table.getCanNextPage()}
        >
          Next
        </Button>
      </div>
    </div>
  )
}
