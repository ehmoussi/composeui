import { Slider } from "@/components/ui/slider"
import { type FilterName, type Filters, FILTERS, type Range } from "@/lib/filters"

/** A slider with two handles for each filter, and its two values. */
export function FilterPanel({
  filters,
  onFilter,
}: {
  filters: Filters
  onFilter: (name: FilterName, range: Range) => void
}) {
  return FILTERS.map(({ name, limits, step, decimals }) => {
    const [low, high] = filters[name]
    return (
      <div key={name} className="flex flex-col gap-2.5">
        <div className="flex justify-between text-sm">
          <span>{name}</span>
          <span className="text-muted-foreground tabular-nums">
            {low.toFixed(decimals)} – {high.toFixed(decimals)}
          </span>
        </div>
        <Slider
          value={[low, high]}
          min={limits[0]}
          max={limits[1]}
          step={step}
          thumbCollisionBehavior="none"
          thumbLabels={[`${name}, lowest`, `${name}, highest`]}
          onValueChange={(value) => {
            const [from, to] = (value as Range).map((one) => Number(one.toFixed(decimals)))
            onFilter(name, [from, to])
          }}
        />
      </div>
    )
  })
}
