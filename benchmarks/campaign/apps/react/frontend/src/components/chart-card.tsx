import { type ReactNode, useId } from "react"

import { Card } from "@/components/ui/card"

/** A chart below its title, which names it. */
export function ChartCard({
  title,
  legend,
  children,
}: {
  title: string
  legend?: ReactNode
  children: ReactNode
}) {
  const id = useId()
  return (
    <Card
      role="figure"
      aria-labelledby={id}
      className="min-h-0 min-w-0 gap-1 rounded-lg px-2 py-1.5"
    >
      <div className="flex items-baseline justify-between gap-2">
        <h2 id={id} className="text-sm font-medium">
          {title}
        </h2>
        {legend}
      </div>
      <div className="relative min-h-0 flex-1">{children}</div>
    </Card>
  )
}
