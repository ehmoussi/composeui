import { useEffect, useEffectEvent, useLayoutEffect, useRef } from "react"
import { ParallelChart, ScatterChart } from "echarts/charts"
import { BrushComponent, GridComponent, ParallelComponent } from "echarts/components"
import { type EChartsCoreOption, type EChartsType, init, use as register } from "echarts/core"
import { CanvasRenderer } from "echarts/renderers"

register([
  BrushComponent,
  CanvasRenderer,
  GridComponent,
  ParallelChart,
  ParallelComponent,
  ScatterChart,
])

/** Keep an ECharts chart in step with its options. `onReady` gets the chart once, to listen to it. */
export function EChart({
  option,
  onReady,
  className,
}: {
  option: EChartsCoreOption
  onReady?: (chart: EChartsType) => void
  className?: string
}) {
  const box = useRef<HTMLDivElement>(null)
  const chart = useRef<EChartsType>(null)
  const drawn = useRef<EChartsCoreOption>(null)
  const start = useEffectEvent((created: EChartsType) => {
    created.setOption(option)
    drawn.current = option
    onReady?.(created)
  })

  useEffect(() => {
    const created = init(box.current)
    chart.current = created
    start(created)
    const observer = new ResizeObserver(() => created.resize())
    observer.observe(box.current!)
    return () => {
      observer.disconnect()
      created.dispose()
    }
  }, [])

  // before the browser paints: the chart changes in the same frame as the rest of the page
  useLayoutEffect(() => {
    if (drawn.current === option) return
    drawn.current = option
    // lazy: several changes before the next frame are drawn once
    chart.current?.setOption(option, { lazyUpdate: true })
  }, [option])

  return <div ref={box} className={className} />
}
