import { useQuery } from "@tanstack/react-query"
import { useRef, useState } from "react"

import { Controls } from "@/components/controls"
import type { Place } from "@/components/pipe"
import { Spinner } from "@/components/ui/spinner"
import { Viewer, type ViewerHandle } from "@/components/viewer"
import { type Frame, frameOptions, surfaceOptions } from "@/lib/api"
import { FIRST_SETTINGS, format, type Range, type Settings } from "@/lib/pipe"

export function App() {
  const [settings, setSettings] = useState(FIRST_SETTINGS)
  const [place, setPlace] = useState<Place | null>(null)
  const viewer = useRef<ViewerHandle>(null)

  const { size, inner, outer, isCut, cutPosition, field, step } = settings
  const cut = isCut ? cutPosition : null
  const { data: frame, error } = useQuery(
    frameOptions({
      size,
      inner,
      outer,
      cut,
      field,
      step,
      isDeformed: settings.deformation !== 0,
    })
  )
  // the frames share it: it stays in memory as long as the page shows it
  useQuery(surfaceOptions({ size, inner, outer, cut }))

  // a field that is not on the screen yet has its own limits
  const isFieldShown = frame?.view.field === field
  const range: Range | undefined = frame && [
    (isFieldShown ? settings.low : null) ?? frame.limits[0],
    (isFieldShown ? settings.high : null) ?? frame.limits[1],
  ]

  async function saveImage() {
    if (!viewer.current) return
    const link = document.createElement("a")
    link.href = URL.createObjectURL(await viewer.current.toFile())
    link.download = "pipe.png"
    link.click()
    URL.revokeObjectURL(link.href)
  }

  return (
    <div className="flex h-svh">
      <Controls
        settings={settings}
        limits={isFieldShown ? frame.limits : undefined}
        onChange={(changes: Partial<Settings>) =>
          setSettings((settings) => ({ ...settings, ...changes }))
        }
        onFrontView={() => viewer.current?.showFront()}
        onSaveImage={saveImage}
      />
      <main className="flex min-w-0 flex-1 flex-col">
        <Viewer
          ref={viewer}
          frame={frame}
          range={range}
          deformation={settings.deformation}
          hasEdges={settings.hasEdges}
          hasOutline={settings.hasOutline}
          onPoint={setPlace}
        />
        <footer className="flex h-11 shrink-0 items-center gap-6 border-t px-4 text-sm tabular-nums">
          {frame && range && (
            <>
              <p>{describe(frame, range)}</p>
              <p>Value: {readValue(frame, place)}</p>
            </>
          )}
          {error ? (
            <p role="alert" className="text-destructive">
              The server does not answer: {error.message}
            </p>
          ) : (
            frame?.view.size !== size && (
              <p role="status" className="flex items-center gap-2 font-medium">
                <Spinner role="presentation" /> Loading {size}
              </p>
            )
          )}
        </footer>
      </main>
    </div>
  )
}

function describe({ view }: Frame, [low, high]: Range): string {
  const { size, field, step } = view
  return `Shown: ${size}, ${field}, step ${step}, ${format(low, field)} to ${format(high, field)}`
}

function readValue(frame: Frame, place: Place | null): string {
  if (place?.surface !== frame.surface) return "–"
  const value = place.points.reduce(
    (sum, point, index) => sum + frame.values[point] * place.shares[index],
    0
  )
  return format(value, frame.view.field)
}
