import { Bar, BarChart, CartesianGrid, XAxis, YAxis } from "recharts"

import { ChartCard } from "@/components/chart-card"
import { ChartContainer } from "@/components/ui/chart"
import { type Campaign, type ColumnName } from "@/lib/campaign"
import { COLORS } from "@/lib/colors"
import { countInBars, type Range, type Shown } from "@/lib/filters"

/** The number of runs shown for each part of the range of a column. */
export function Histogram({
  title,
  campaign,
  shown,
  column,
  range,
  bars,
  ticks,
}: {
  title: string
  campaign: Campaign
  shown: Shown
  column: ColumnName
  range: Range
  bars: number
  ticks: number[]
}) {
  const width = (range[1] - range[0]) / bars
  const data = countInBars(campaign, shown, column, range, bars).map((runs, index) => ({
    middle: range[0] + (index + 0.5) * width,
    runs,
  }))
  return (
    <ChartCard title={title}>
      <ChartContainer config={{}} className="absolute inset-0 aspect-auto">
        <BarChart data={data} margin={{ left: 0, right: 8, top: 4, bottom: 12 }} barCategoryGap={1}>
          <CartesianGrid vertical={false} />
          <XAxis
            type="number"
            dataKey="middle"
            domain={[...range]}
            ticks={ticks}
            label={{ value: column, position: "insideBottom", offset: -8 }}
          />
          <YAxis
            width={58}
            allowDecimals={false}
            label={{ value: "Runs", angle: -90, position: "insideLeft", offset: 6 }}
          />
          <Bar dataKey="runs" fill={COLORS.shown} isAnimationActive={false} />
        </BarChart>
      </ChartContainer>
    </ChartCard>
  )
}
