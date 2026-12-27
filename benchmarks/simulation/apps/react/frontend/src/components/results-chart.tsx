import {
  CartesianGrid,
  Line,
  LineChart,
  ReferenceLine,
  useYAxisScale,
  XAxis,
  YAxis,
  type TooltipContentProps,
} from "recharts"

import {
  ChartContainer,
  ChartLegend,
  ChartLegendContent,
  ChartTooltip,
  type ChartConfig,
} from "@/components/ui/chart"
import { formatG } from "@/lib/format"
import { getInputLabel, LIMIT, type Point, type Study } from "@/lib/study"

/** Get a color of a scale from light to dark: the curves follow the order of their values. */
function getColor(index: number, count: number): string {
  const place = count > 1 ? index / (count - 1) : 0.6
  return `oklch(${0.8 - 0.48 * place} 0.15 ${110 + 190 * place})`
}

type NearestPointProps = TooltipContentProps & { firstLabel: string; secondLabel?: string }

/** The values of the point that is the nearest to the pointer, not those of every curve. */
function NearestPoint({
  active,
  payload,
  coordinate,
  label,
  firstLabel,
  secondLabel,
}: NearestPointProps) {
  const scale = useYAxisScale()
  const getDistance = (value: unknown) =>
    Math.abs((scale?.(value) ?? Infinity) - (coordinate?.y ?? 0))
  const [nearest] = payload.toSorted((a, b) => getDistance(a.value) - getDistance(b.value))
  if (!active || !nearest) return null
  return (
    <div className="rounded-lg border bg-background px-2.5 py-1.5 shadow-xl">
      <p>{`${firstLabel}: ${formatG(Number(label))}`}</p>
      {secondLabel && <p>{`${secondLabel}: ${nearest.name}`}</p>}
      <p className="font-medium">{`Highest: ${Number(nearest.value).toFixed(1)} °C`}</p>
    </div>
  )
}

export function ResultsChart({ study, points }: { study: Study; points: Point[] }) {
  const [first, second = [NaN]] = study.axes
  const [firstLabel, secondLabel] = study.inputs.map(getInputLabel)
  const curves = second.map((value, index) => ({
    key: `curve${index}`,
    label: secondLabel ? formatG(value) : "Highest temperature",
    color: getColor(index, second.length),
  }))
  const config: ChartConfig = Object.fromEntries(curves.map(({ key, ...curve }) => [key, curve]))
  const data = first.map((x, row) => ({
    x,
    ...Object.fromEntries(
      curves.map(({ key }, column) => [key, points[row * curves.length + column].highest])
    ),
  }))
  return (
    <ChartContainer config={config} className="aspect-auto h-96 w-full">
      <LineChart data={data} margin={{ top: 8, right: 88, bottom: 16, left: 8 }}>
        <CartesianGrid />
        <XAxis
          dataKey="x"
          type="number"
          tickCount={7}
          domain={["dataMin", "dataMax"]}
          tickFormatter={formatG}
          label={{ value: firstLabel, position: "insideBottom", offset: -8 }}
        />
        <YAxis
          domain={["auto", "auto"]}
          tickCount={7}
          label={{
            value: "Highest temperature (°C)",
            angle: -90,
            position: "insideLeft",
            style: { textAnchor: "middle" },
          }}
        />
        <ChartTooltip
          content={(props) => (
            <NearestPoint {...props} firstLabel={firstLabel} secondLabel={secondLabel} />
          )}
        />
        <ChartLegend
          verticalAlign="top"
          content={({ payload }) => (
            <div className="flex items-baseline justify-center gap-4">
              {secondLabel && <span className="shrink-0 text-muted-foreground">{secondLabel}</span>}
              <ChartLegendContent
                payload={payload}
                verticalAlign="top"
                className="max-h-20 flex-wrap gap-y-1 overflow-y-auto"
              />
            </div>
          )}
        />
        <ReferenceLine
          y={LIMIT}
          ifOverflow="extendDomain"
          stroke="var(--destructive)"
          strokeDasharray="6 3"
          label={{
            value: `Limit: ${LIMIT} °C`,
            position: "right",
            fill: "var(--destructive)",
          }}
        />
        {curves.map(({ key, label }) => (
          <Line
            key={key}
            dataKey={key}
            name={label}
            stroke={`var(--color-${key})`}
            dot={{ r: 2, fill: `var(--color-${key})` }}
            isAnimationActive={false}
          />
        ))}
      </LineChart>
    </ChartContainer>
  )
}
