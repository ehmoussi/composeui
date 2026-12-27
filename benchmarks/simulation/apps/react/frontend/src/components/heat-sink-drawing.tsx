import { formatG } from "@/lib/format"
import type { HeatSink } from "@/lib/heat-sink"

/** The section of the heat sink, to scale, with the component under its base. */
export function HeatSinkDrawing({ sink }: { sink: HeatSink }) {
  const { width, base_thickness: base, fin_count: fins, fin_thickness, fin_height } = sink
  const pitch = width / fins
  const gap = pitch - fin_thickness
  // the model gives the component no height: draw one that shows at any size
  const component = Math.max(width, fin_height + base) * 0.06
  return (
    <figure className="flex flex-col gap-2">
      <svg
        role="img"
        aria-label="Heat sink section"
        viewBox={`0 0 ${width} ${fin_height + base + component}`}
        className="h-52 w-full"
      >
        <g className="fill-slate-500">
          {Array.from({ length: fins }, (_, index) => (
            <rect
              key={index}
              x={gap / 2 + index * pitch}
              width={fin_thickness}
              height={fin_height}
            />
          ))}
          <rect y={fin_height} width={width} height={base} />
        </g>
        <rect
          className="fill-orange-500"
          x={(width - sink.source_width) / 2}
          y={fin_height + base}
          width={sink.source_width}
          height={component}
        />
      </svg>
      <figcaption className="text-center text-sm text-muted-foreground">
        {`${fins} fins, gap ${formatG(gap)} mm, height ${formatG(fin_height)} mm`}
      </figcaption>
    </figure>
  )
}
