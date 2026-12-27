import type { ReactNode } from "react"
import { CircleAlertIcon } from "lucide-react"

import { ChoiceField, NumberField } from "@/components/fields"
import { Alert, AlertDescription } from "@/components/ui/alert"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { NO_INPUT, VARIED_INPUTS, type StudyForm, type VariedInput } from "@/lib/study"

const SECOND_INPUTS = [{ label: "None", value: NO_INPUT }, ...VARIED_INPUTS]

type VariedFieldsProps = {
  prefix: string
  varied: VariedInput
  onChange: (varied: VariedInput) => void
  choices: typeof SECOND_INPUTS
}

function VariedFields({ prefix, varied, onChange, choices }: VariedFieldsProps) {
  return (
    <div className="grid grid-cols-4 gap-3">
      <ChoiceField
        label={`${prefix} input`}
        value={varied.input}
        onChange={(input) => onChange({ ...varied, input })}
        choices={choices}
      />
      {(["from", "to", "values"] as const).map((name) => (
        <NumberField
          key={name}
          label={`${prefix} ${name}`}
          value={varied[name]}
          onChange={(text) => onChange({ ...varied, [name]: text })}
          disabled={varied.input === NO_INPUT}
        />
      ))}
    </div>
  )
}

type StudyCardProps = {
  form: StudyForm
  onChange: (form: StudyForm) => void
  message: string | null
  /** The buttons and the progress. */
  children: ReactNode
}

export function StudyCard({ form, onChange, message, children }: StudyCardProps) {
  return (
    <Card>
      <CardHeader>
        <CardTitle>Study</CardTitle>
      </CardHeader>
      <CardContent className="flex flex-col gap-4">
        <div className="flex flex-col gap-3">
          <VariedFields
            prefix="First"
            varied={form.first}
            onChange={(first) => onChange({ ...form, first })}
            choices={VARIED_INPUTS}
          />
          <VariedFields
            prefix="Second"
            varied={form.second}
            onChange={(second) => onChange({ ...form, second })}
            choices={SECOND_INPUTS}
          />
        </div>
        {children}
        {message && (
          <Alert variant="destructive">
            <CircleAlertIcon />
            <AlertDescription>{message}</AlertDescription>
          </Alert>
        )}
      </CardContent>
    </Card>
  )
}
