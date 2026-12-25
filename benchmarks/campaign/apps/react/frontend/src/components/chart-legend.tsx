/** The names of the colors of a chart. */
export function ChartLegend({
  items,
}: {
  items: { label: string; color: string; className: string }[]
}) {
  return (
    <ul className="flex gap-2.5 text-[11px] text-muted-foreground">
      {items.map(({ label, color, className }) => (
        <li key={label} className="flex items-center gap-1">
          <span className={className} style={{ color }} />
          {label}
        </li>
      ))}
    </ul>
  )
}
