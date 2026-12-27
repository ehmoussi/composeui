import { DownloadIcon } from "lucide-react"

import { PointsTable } from "@/components/points-table"
import { ResultsChart } from "@/components/results-chart"
import { Button } from "@/components/ui/button"
import { Card, CardAction, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { formatG } from "@/lib/format"
import { getInputLabel, LIMIT, listPoints, writeCsv, type Point, type Study } from "@/lib/study"

function Summary({ inputs, points }: { inputs: string[]; points: Point[] }) {
  const over = points.filter((point) => point.state !== "Waiting")
  if (over.length === 0) return null
  const done = over.flatMap(({ highest, values }) =>
    highest === undefined ? [] : [{ highest, values }]
  )
  const under = done.filter(({ highest }) => highest <= LIMIT).length
  const coolest = done.length
    ? done.reduce((best, point) => (point.highest < best.highest ? point : best))
    : null
  const describe = (values: number[]) =>
    values.map((value, index) => `${getInputLabel(inputs[index])}: ${formatG(value)}`).join(", ")
  return (
    <ul className="flex flex-wrap gap-x-8 gap-y-1 text-sm">
      {coolest && (
        <li>
          <span className="font-medium">{`Coolest: ${coolest.highest.toFixed(1)} °C`}</span>{" "}
          <span className="text-muted-foreground">({describe(coolest.values)})</span>
        </li>
      )}
      <li className="font-medium">{`At ${LIMIT} °C or under: ${under}`}</li>
      <li className="font-medium">{`Failed: ${over.length - done.length}`}</li>
    </ul>
  )
}

function download(text: string, name: string) {
  const link = document.createElement("a")
  link.href = URL.createObjectURL(new Blob([text], { type: "text/csv" }))
  link.download = name
  link.click()
  URL.revokeObjectURL(link.href)
}

export default function ResultsCard({ study }: { study: Study }) {
  const points = listPoints(study)
  return (
    <Card>
      <CardHeader>
        <CardTitle>Results</CardTitle>
        <CardAction>
          <Button
            variant="outline"
            size="sm"
            onClick={() => download(writeCsv(study.inputs, points), "study.csv")}
          >
            <DownloadIcon />
            Download CSV
          </Button>
        </CardAction>
      </CardHeader>
      <CardContent className="flex flex-col gap-4">
        <Summary inputs={study.inputs} points={points} />
        <ResultsChart study={study} points={points} />
        {/* the key: a new study shows its first page, in the order of its points */}
        <PointsTable key={study.number} inputs={study.inputs} points={points} />
      </CardContent>
    </Card>
  )
}
