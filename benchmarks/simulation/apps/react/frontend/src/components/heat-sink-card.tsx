import { ChoiceField, NumberField } from "@/components/fields"
import { HeatSinkDrawing } from "@/components/heat-sink-drawing"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { FieldError } from "@/components/ui/field"
import {
  MATERIALS,
  NUMBER_FIELDS,
  type FormCheck,
  type HeatSink,
  type HeatSinkForm,
} from "@/lib/heat-sink"

type HeatSinkCardProps = {
  form: HeatSinkForm
  check: FormCheck
  /** The last heat sink that was right. */
  drawn: HeatSink
  onChange: (form: HeatSinkForm) => void
}

export function HeatSinkCard({ form, check, drawn, onChange }: HeatSinkCardProps) {
  return (
    <Card>
      <CardHeader>
        <CardTitle>Heat sink</CardTitle>
      </CardHeader>
      <CardContent className="flex flex-col gap-4">
        <div className="grid grid-cols-2 gap-3">
          <ChoiceField
            label="Material"
            value={form.conductivity}
            onChange={(conductivity) => onChange({ ...form, conductivity })}
            choices={MATERIALS}
          />
          {NUMBER_FIELDS.map(({ name, label }) => (
            <NumberField
              key={name}
              label={label}
              value={form[name]}
              onChange={(text) => onChange({ ...form, [name]: text })}
              error={check.fieldErrors[name]}
            />
          ))}
        </div>
        {check.problems.map((problem) => (
          <FieldError key={problem}>{problem}</FieldError>
        ))}
        <HeatSinkDrawing sink={drawn} />
      </CardContent>
    </Card>
  )
}
