import { Button } from "@/components/ui/button"
import { Progress } from "@/components/ui/progress"
import type { Status } from "@/lib/study"

type StudyControlsProps = {
  status: Status
  isConnected: boolean
  over: number
  total: number
  onRun: () => void
  onStop: () => void
  onContinue: () => void
}

export function StudyControls({
  status,
  isConnected,
  over,
  total,
  onRun,
  onStop,
  onContinue,
}: StudyControlsProps) {
  const isRunning = status === "Running"
  return (
    <div className="flex items-center gap-3">
      <Button onClick={onRun} disabled={!isConnected || isRunning}>
        Run
      </Button>
      <Button variant="outline" onClick={onStop} disabled={!isConnected || !isRunning}>
        Stop
      </Button>
      <Button
        variant="outline"
        onClick={onContinue}
        disabled={!isConnected || status !== "Stopped"}
      >
        Continue
      </Button>
      <span className="w-32 text-sm font-medium" role="status">{`Status: ${status}`}</span>
      <Progress className="flex-1" aria-label="Points over" value={over} max={Math.max(total, 1)} />
      <span className="text-sm tabular-nums">{`${over} / ${total} points`}</span>
    </div>
  )
}
