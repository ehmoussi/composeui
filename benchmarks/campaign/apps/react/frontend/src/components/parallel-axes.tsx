import { useEffect, useRef } from "react"
import { type EChartsCoreOption, type EChartsType } from "echarts/core"

import { ChartCard } from "@/components/chart-card"
import { EChart } from "@/components/echart"
import { type Campaign, MISSING } from "@/lib/campaign"
import { COLORS } from "@/lib/colors"
import {
  FILTERS,
  type FilterName,
  type Filters,
  findBounds,
  findShown,
  type Range,
  type Selections,
} from "@/lib/filters"

const AXES = FILTERS.slice(0, 4)

/** A line per run shown, over an axis per result. A drag on an axis narrows its filter. */
export function ParallelAxes({
  campaign,
  filters,
  selections,
  onFilter,
}: {
  campaign: Campaign
  filters: Filters
  selections: Selections
  onFilter: (name: FilterName, range: Range) => void
}) {
  const chart = useRef<EChartsType>(null)

  useEffect(() => {
    const created = chart.current
    if (!created) return
    const narrow = (event: unknown) => {
      const { parallelAxisId, intervals } = event as {
        parallelAxisId: FilterName
        intervals: Range[]
      }
      const { name, limits, step } = AXES.find((axis) => axis.name === parallelAxisId)!
      const [low, high] = intervals[0] ?? limits
      onFilter(name, [Math.floor(low / step) * step, Math.ceil(high / step) * step])
    }
    created.on("axisareaselected", narrow)
    return () => void created.off("axisareaselected", narrow)
  }, [onFilter])

  const shown = findShown(campaign, findBounds(campaign, filters, selections))
  // one array for all the lines: ECharts copies an array for each line at every change
  const values = new Float32Array(shown.count * AXES.length)
  const columns = AXES.map(({ name }) => campaign.columns[name])
  let lines = 0
  for (let index = 0; index < campaign.size; index++) {
    if (!shown.mask[index] || columns[0].values[index] === MISSING) continue
    columns.forEach((column, axis) => {
      values[lines * AXES.length + axis] = column.values[index] / column.scale
    })
    lines++
  }
  const opacity = Math.min(Math.max(100 / lines, 0.02), 0.4)
  const option: EChartsCoreOption = {
    animation: false,
    parallel: { left: 32, right: 34, top: 42, bottom: 10 },
    parallelAxis: AXES.map(({ name, limits }, dim) => ({
      id: name,
      dim,
      name: name.replaceAll(" ", "\n"),
      min: limits[0],
      max: limits[1],
      realtime: false,
      nameTextStyle: { fontSize: 10, lineHeight: 11, color: "#52525b" },
      nameGap: 6,
      axisLabel: { fontSize: 10, color: "#27272a", textBorderColor: "#fff", textBorderWidth: 2 },
      areaSelectStyle: { width: 16, color: COLORS.shown, borderColor: "#2563eb", opacity: 0.3 },
    })),
    series: [
      {
        type: "parallel",
        silent: true,
        lineStyle: { color: COLORS.shown, width: 1, opacity },
        // where a range is on an axis, all the lines are inside it
        activeOpacity: opacity,
        progressive: 1000,
        progressiveThreshold: 1000,
        dimensions: AXES.map(({ name }) => name),
        data: values.subarray(0, lines * AXES.length),
      },
    ],
  }

  useEffect(() => {
    const batch = AXES.map(({ name, limits }) => {
      const [low, high] = filters[name]
      const isOpen = low === limits[0] && high === limits[1]
      return { parallelAxisId: name, intervals: isOpen ? [] : [[low, high]] }
    })
    chart.current?.dispatchAction({ type: "axisAreaSelect", batch }, { silent: true })
    // the action keeps the ranges, and ECharts draws those of its own axis at the next change only
    chart.current?.setOption({}, { lazyUpdate: true })
  }, [filters])

  return (
    <ChartCard title="Parallel axes">
      <EChart
        option={option}
        onReady={(created) => void (chart.current = created)}
        className="absolute inset-0"
      />
    </ChartCard>
  )
}
