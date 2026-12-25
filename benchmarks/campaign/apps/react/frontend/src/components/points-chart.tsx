import { useEffect, useRef } from "react"
import { type EChartsCoreOption, type EChartsType } from "echarts/core"

import { ChartCard } from "@/components/chart-card"
import { ChartLegend } from "@/components/chart-legend"
import { EChart } from "@/components/echart"
import { type Campaign, type ColumnName, MISSING } from "@/lib/campaign"
import { COLORS } from "@/lib/colors"
import { type Decision } from "@/lib/decisions"
import { FILTERS, type Range, type Selection, type Shown } from "@/lib/filters"

/** How near the pointer must come to a mark, in pixels. */
const REACH = 10

const LEGEND = [
  { label: "Shown", className: "size-2 rounded-full bg-current", color: COLORS.shown },
  { label: "Filtered out", className: "size-2 rounded-full bg-current", color: COLORS.hidden },
  { label: "Kept", className: "size-2 rounded-full bg-current", color: COLORS.kept },
  { label: "Rejected", className: "size-2 rotate-45 bg-current", color: COLORS.rejected },
  {
    label: "Current",
    className: "size-2.5 rounded-full border-2 border-current",
    color: COLORS.current,
  },
  {
    label: "Pointed",
    className: "size-2.5 rounded-full border-2 border-current",
    color: COLORS.pointed,
  },
]

const FONT = "Geist Variable, sans-serif"
/** The step between two labels of an axis. */
const TICKS: Partial<Record<ColumnName, number>> = {
  "Mass (g)": 100,
  "Final temperature (°C)": 25,
  "Pressure drop (Pa)": 100,
  "Cost (€)": 5,
}
const GRID = { left: 56, right: 14, top: 8, bottom: 38 }
// the points of every run are one shape for the browser, and it is drawn whole in one frame
const CLOUD = { type: "scatter", largeThreshold: 0, progressive: 0, silent: true }

export interface PointsChartProps {
  title: string
  x: ColumnName
  y: ColumnName
  campaign: Campaign
  shown: Shown
  decisions: ReadonlyMap<number, Decision>
  current: number | null
  pointed: number | null
  selection: Selection | undefined
  onSelect: (selection: Selection | null) => void
  onPoint: (run: number | null) => void
}

/**
 * The runs over two of their results.
 *
 * It is three charts of ECharts on the same grid, as a change in a chart draws all its series again:
 * a pointed run must not draw 50,000 points again, nor a filter those that never change.
 */
export function PointsChart({
  title,
  x,
  y,
  campaign,
  shown,
  decisions,
  current,
  pointed,
  selection,
  onSelect,
  onPoint,
}: PointsChartProps) {
  const top = useRef<EChartsType>(null)

  const listen = (chart: EChartsType) => {
    top.current = chart
    chart.dispatchAction({
      type: "takeGlobalCursor",
      key: "brush",
      brushOption: { brushType: "rect", brushMode: "single" },
    })
  }

  useEffect(() => {
    const chart = top.current
    if (!chart) return
    // `brushEnd` also comes after a click, with no area
    const select = (event: unknown) => {
      const [area] = (event as { areas: { coordRange: [Range, Range] }[] }).areas
      onSelect(area ? { x: area.coordRange[0], y: area.coordRange[1] } : null)
    }
    chart.on("brushEnd", select)
    return () => void chart.off("brushEnd", select)
  }, [onSelect])

  useEffect(() => {
    const surface = top.current?.getZr()
    if (!surface) return
    const move = ({ offsetX, offsetY }: { offsetX: number; offsetY: number }) =>
      onPoint(findNearest(top.current!, campaign, x, y, shown, offsetX, offsetY))
    const leave = () => onPoint(null)
    surface.on("mousemove", move)
    surface.on("globalout", leave)
    return () => {
      surface.off("mousemove", move)
      surface.off("globalout", leave)
    }
  }, [campaign, x, y, shown, onPoint])

  useEffect(() => {
    top.current?.dispatchAction({
      type: "brush",
      areas: selection
        ? [
            {
              brushType: "rect",
              xAxisIndex: 0,
              yAxisIndex: 0,
              coordRange: [selection.x, selection.y],
            },
          ]
        : [],
    })
  }, [selection])

  const size = campaign.size > 10_000 ? 3 : 5
  const makeCloud = (color: string, places: Float32Array) => ({
    ...CLOUD,
    // ECharts 6.1 throws on a large series without a point
    large: places.length > 0,
    symbolSize: size,
    itemStyle: { color, opacity: 1 },
    data: places,
  })
  const everyRun: EChartsCoreOption = {
    ...makeAxes(x, y, true),
    series: [makeCloud(COLORS.hidden, findPlaces(campaign, x, y))],
  }
  const runsShown: EChartsCoreOption = {
    ...makeAxes(x, y, false),
    series: [makeCloud(COLORS.shown, findPlaces(campaign, x, y, shown))],
  }
  const decided = (wanted: Decision) =>
    [...decisions]
      .filter(([run, decision]) => decision === wanted && shown.mask[run - 1])
      .flatMap(([run]) => findPlace(campaign, x, y, run))
  const marks: EChartsCoreOption = {
    ...makeAxes(x, y, false),
    brush: {
      xAxisIndex: 0,
      yAxisIndex: 0,
      // the page finds the runs inside: no series is for ECharts to filter
      seriesIndex: [],
      transformable: false,
      brushStyle: { color: "rgba(24, 24, 27, 0.06)", borderColor: "#52525b", borderWidth: 1 },
    },
    series: [
      makeMarks("circle", 9, COLORS.kept, decided("Kept")),
      makeMarks("diamond", 11, COLORS.rejected, decided("Rejected")),
      makeRing(15, COLORS.current, findPlace(campaign, x, y, current)),
      makeRing(21, COLORS.pointed, findPlace(campaign, x, y, pointed)),
    ],
  }

  return (
    <ChartCard title={title} legend={<ChartLegend items={LEGEND} />}>
      <EChart option={everyRun} className="absolute inset-0" />
      <EChart option={runsShown} className="absolute inset-0" />
      <EChart option={marks} onReady={listen} className="absolute inset-0" />
    </ChartCard>
  )
}

function makeAxes(x: ColumnName, y: ColumnName, show: boolean): EChartsCoreOption {
  const makeAxis = (name: ColumnName, nameGap: number) => {
    const [min, max] = FILTERS.find((filter) => filter.name === name)!.limits
    const interval = TICKS[name]!
    return {
      type: "value",
      show,
      name,
      min,
      max,
      interval,
      nameGap,
      nameLocation: "middle",
      nameTextStyle: { fontFamily: FONT, color: "#52525b" },
      axisLabel: { fontFamily: FONT, color: "#71717a", showMaxLabel: (max - min) % interval === 0 },
      splitLine: { lineStyle: { color: "#f4f4f5" } },
    }
  }
  return {
    animation: false,
    grid: { ...GRID, outerBoundsMode: "none" },
    xAxis: makeAxis(x, 22),
    yAxis: makeAxis(y, 32),
  }
}

function makeMarks(symbol: string, symbolSize: number, color: string, places: number[]) {
  return {
    type: "scatter",
    symbol,
    symbolSize,
    silent: true,
    itemStyle: { color, opacity: 1, borderColor: "#fff", borderWidth: 1 },
    data: new Float32Array(places),
  }
}

function makeRing(symbolSize: number, borderColor: string, places: number[]) {
  const itemStyle = { color: "transparent", opacity: 1, borderColor, borderWidth: 3 }
  return { ...makeMarks("circle", symbolSize, "", places), itemStyle }
}

/** Get the values of a run on the two axes, one after the other, or nothing if it failed. */
function findPlace(campaign: Campaign, x: ColumnName, y: ColumnName, run: number | null) {
  const [across, up] = [campaign.columns[x], campaign.columns[y]]
  if (run === null || across.values[run - 1] === MISSING) return []
  return [across.values[run - 1] / across.scale, up.values[run - 1] / up.scale]
}

/** Get the places of all the runs, or of those shown, in the form that ECharts reads fastest. */
function findPlaces(campaign: Campaign, x: ColumnName, y: ColumnName, shown?: Shown) {
  const [across, up] = [campaign.columns[x], campaign.columns[y]]
  const places = new Float32Array(2 * campaign.size)
  let end = 0
  for (let index = 0; index < campaign.size; index++) {
    if (across.values[index] === MISSING || (shown && !shown.mask[index])) continue
    places[end++] = across.values[index] / across.scale
    places[end++] = up.values[index] / up.scale
  }
  return places.subarray(0, end)
}

function findNearest(
  chart: EChartsType,
  campaign: Campaign,
  x: ColumnName,
  y: ColumnName,
  { mask }: Shown,
  left: number,
  top: number
): number | null {
  const [across, up] = [campaign.columns[x], campaign.columns[y]]
  const [x0, y0] = chart.convertToPixel("grid", [0, 0])
  const [x1, y1] = chart.convertToPixel("grid", [1 / across.scale, 1 / up.scale])
  let nearest: number | null = null
  let least = REACH ** 2
  for (let index = 0; index < mask.length; index++) {
    if (!mask[index] || across.values[index] === MISSING) continue
    const dx = x0 + across.values[index] * (x1 - x0) - left
    const dy = y0 + up.values[index] * (y1 - y0) - top
    const distance = dx * dx + dy * dy
    if (distance <= least) {
      least = distance
      nearest = index + 1
    }
  }
  return nearest
}
