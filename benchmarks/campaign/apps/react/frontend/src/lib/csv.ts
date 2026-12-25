import { type Campaign, COLUMNS, formatValue } from "@/lib/campaign"
import { type Decision } from "@/lib/decisions"

/** Save these runs, with the headers of the table. */
export function downloadCsv(
  campaign: Campaign,
  runs: number[],
  decisions: ReadonlyMap<number, Decision>
) {
  const headers = ["Run", ...COLUMNS.map(({ name }) => name), "Decision"]
  const lines = runs.map((run) =>
    [
      run,
      ...COLUMNS.map(({ name }) => formatValue(campaign.columns[name], run)),
      decisions.get(run) ?? "",
    ].join(",")
  )
  // the mark at the start tells Excel that the file is in UTF-8
  const content = `\uFEFF${[headers.join(","), ...lines].join("\r\n")}\r\n`
  const link = document.createElement("a")
  link.href = URL.createObjectURL(new Blob([content], { type: "text/csv" }))
  link.download = `campaign-${campaign.size}.csv`
  link.click()
  URL.revokeObjectURL(link.href)
}
