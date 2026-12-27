import { lazy, Suspense, useState } from "react"

import { HeatSinkCard } from "@/components/heat-sink-card"
import { StudyCard } from "@/components/study-card"
import { StudyControls } from "@/components/study-controls"
import { useStudy } from "@/hooks/use-study"
import { checkForm, FIRST_FORM, type HeatSink, type HeatSinkForm } from "@/lib/heat-sink"
import { FIRST_STUDY, NO_INPUT, type StudyForm } from "@/lib/study"

// apart, with the packages of the chart and the table: the page shows before it has them
const ResultsCard = lazy(() => import("@/components/results-card"))

export function App() {
  const [form, setForm] = useState(FIRST_FORM)
  const [drawn, setDrawn] = useState(() => checkForm(FIRST_FORM).sink as HeatSink)
  const [studyForm, setStudyForm] = useState(FIRST_STUDY)
  const { study, status, message, isConnected, send, refuse, noteEdit } = useStudy()
  const check = checkForm(form)

  function changeForm(changed: HeatSinkForm) {
    setForm(changed)
    const { sink } = checkForm(changed)
    if (sink) setDrawn(sink)
    noteEdit()
  }

  function changeStudyForm(changed: StudyForm) {
    setStudyForm(changed)
    noteEdit()
  }

  function run() {
    if (!check.sink) {
      refuse("The heat sink is not right: correct its fields first")
      return
    }
    const { first, second } = studyForm
    send({ action: "run", form, first, second: second.input === NO_INPUT ? null : second })
  }

  return (
    <main className="mx-auto flex max-w-[1600px] flex-col gap-4 p-4">
      <h1 className="text-xl font-semibold">Heat sink study</h1>
      <div className="grid grid-cols-[22rem_minmax(0,1fr)] items-start gap-4">
        <HeatSinkCard form={form} check={check} drawn={drawn} onChange={changeForm} />
        <div className="flex flex-col gap-4">
          <StudyCard form={studyForm} onChange={changeStudyForm} message={message}>
            <StudyControls
              status={status}
              isConnected={isConnected}
              over={study?.results.length ?? 0}
              total={study ? study.axes.reduce((total, axis) => total * axis.length, 1) : 0}
              onRun={run}
              onStop={() => send({ action: "stop" })}
              onContinue={() => send({ action: "continue" })}
            />
          </StudyCard>
          <Suspense>{study && <ResultsCard study={study} />}</Suspense>
        </div>
      </div>
    </main>
  )
}
