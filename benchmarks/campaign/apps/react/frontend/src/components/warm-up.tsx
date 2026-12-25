import { useQuery } from "@tanstack/react-query"
import { CartesianGrid, Line, LineChart, XAxis, YAxis } from "recharts"

import { ChartCard } from "@/components/chart-card"
import { ChartLegend } from "@/components/chart-legend"
import { ChartContainer } from "@/components/ui/chart"
import { type Campaign } from "@/lib/campaign"
import { COLORS } from "@/lib/colors"
import { curveQuery } from "@/lib/queries"

const LEGEND = [
  { label: "Current", className: "h-0.5 w-3 bg-current", color: COLORS.current },
  { label: "Pointed", className: "h-0.5 w-3 bg-current", color: COLORS.pointed },
]

/** For the axes, which Recharts draws with data only. */
const NO_TIMES = [0, 1800]

/** The curves of the current run and of the pointed one. */
export function WarmUp({
  campaign,
  current,
  pointed,
}: {
  campaign: Campaign
  current: number | null
  pointed: number | null
}) {
  const { data: currentCurve } = useQuery(curveQuery(campaign, current))
  const { data: pointedCurve } = useQuery(curveQuery(campaign, pointed))
  const times = (currentCurve ?? pointedCurve)?.times ?? NO_TIMES
  const data = times.map((time, index) => ({
    time,
    current: currentCurve?.temperatures[index],
    pointed: pointedCurve?.temperatures[index],
  }))
  const line = { type: "linear", dot: false, strokeWidth: 2, isAnimationActive: false } as const
  return (
    <ChartCard title="Warm-up" legend={<ChartLegend items={LEGEND} />}>
      <ChartContainer config={{}} className="absolute inset-0 aspect-auto">
        <LineChart data={data} margin={{ left: 0, right: 12, top: 4, bottom: 12 }}>
          <CartesianGrid vertical={false} />
          <XAxis
            type="number"
            dataKey="time"
            domain={[0, 1800]}
            ticks={[0, 600, 1200, 1800]}
            label={{ value: "Time (s)", position: "insideBottom", offset: -8 }}
          />
          <YAxis
            width={52}
            // the same for each run, to compare them. The late fans go up to 228 °C
            domain={[0, 250]}
            interval={0}
            ticks={[0, 50, 100, 150, 200, 250]}
            label={{
              value: "Temperature (°C)",
              angle: -90,
              position: "insideLeft",
              offset: 8,
              style: { textAnchor: "middle" },
            }}
          />
          <Line {...line} dataKey="current" stroke={COLORS.current} />
          <Line {...line} dataKey="pointed" stroke={COLORS.pointed} />
        </LineChart>
      </ChartContainer>
    </ChartCard>
  )
}
