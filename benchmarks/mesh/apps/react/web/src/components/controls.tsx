import { DownloadIcon, ViewIcon } from "lucide-react"
import { useId } from "react"

import { NumberInput } from "@/components/number-input"
import { Button } from "@/components/ui/button"
import { Checkbox } from "@/components/ui/checkbox"
import { Field, FieldGroup, FieldLabel } from "@/components/ui/field"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import { Separator } from "@/components/ui/separator"
import { Slider } from "@/components/ui/slider"
import {
  FIELDS,
  LAST_STEP,
  OUTER_RADIUS,
  type Range,
  type Settings,
  SIZES,
} from "@/lib/pipe"

/** The panel beside the view. */
export function Controls({
  settings,
  limits,
  onChange,
  onFrontView,
  onSaveImage,
}: {
  settings: Settings
  /** The limits of the field, once it shows. */
  limits: Range | undefined
  onChange: (changes: Partial<Settings>) => void
  onFrontView: () => void
  onSaveImage: () => void
}) {
  const low = settings.low ?? limits?.[0] ?? null
  const high = settings.high ?? limits?.[1] ?? null
  return (
    <aside className="w-72 shrink-0 overflow-y-auto border-r p-4">
      <h1 className="mb-4 text-lg font-semibold">Pipe in 3D</h1>
      <FieldGroup className="gap-4">
        <Choice
          label="Size"
          value={settings.size}
          choices={SIZES}
          onChange={(size) => onChange({ size })}
        />
        <Choice
          label="Field"
          value={settings.field}
          choices={FIELDS}
          onChange={(field) => onChange({ field, low: null, high: null })}
        />
        <NumberWithSlider
          label="Step"
          value={settings.step}
          min={0}
          max={LAST_STEP}
          onChange={(step) => onChange({ step: Math.round(step) })}
        />
        <div className="grid grid-cols-2 gap-3">
          <NumberField
            label="Low"
            value={low}
            min={limits?.[0]}
            max={high ?? undefined}
            onChange={(low) => onChange({ low })}
          />
          <NumberField
            label="High"
            value={high}
            min={low ?? undefined}
            max={limits?.[1]}
            onChange={(high) => onChange({ high })}
          />
        </div>
        <Separator />
        <div className="grid grid-cols-2 gap-3">
          <Toggle
            label="Inner layer"
            isOn={settings.inner}
            onChange={(inner) => onChange({ inner })}
          />
          <Toggle
            label="Outer layer"
            isOn={settings.outer}
            onChange={(outer) => onChange({ outer })}
          />
          <Toggle
            label="Edges"
            isOn={settings.hasEdges}
            onChange={(hasEdges) => onChange({ hasEdges })}
          />
          <Toggle
            label="Cut"
            isOn={settings.isCut}
            onChange={(isCut) => onChange({ isCut })}
          />
        </div>
        <NumberWithSlider
          label="Cut position (mm)"
          value={settings.cutPosition}
          min={-OUTER_RADIUS}
          max={OUTER_RADIUS}
          onChange={(cutPosition) => onChange({ cutPosition })}
        />
        <Separator />
        <NumberField
          label="Deformation"
          value={settings.deformation}
          min={0}
          max={200}
          onChange={(deformation) =>
            onChange({ deformation: deformation ?? 0 })
          }
        />
        <Toggle
          label="Undeformed shape"
          isOn={settings.hasOutline}
          onChange={(hasOutline) => onChange({ hasOutline })}
        />
        <Separator />
        <div className="grid grid-cols-2 gap-3">
          <Button variant="outline" onClick={onFrontView}>
            <ViewIcon /> Front view
          </Button>
          <Button variant="outline" onClick={onSaveImage}>
            <DownloadIcon /> Save image
          </Button>
        </div>
      </FieldGroup>
    </aside>
  )
}

function Choice<Value extends string>({
  label,
  value,
  choices,
  onChange,
}: {
  label: string
  value: Value
  choices: readonly Value[]
  onChange: (value: Value) => void
}) {
  const id = useId()
  return (
    <Field className="gap-1.5">
      <FieldLabel htmlFor={id}>{label}</FieldLabel>
      <Select
        value={value}
        onValueChange={(value) => value !== null && onChange(value)}
      >
        <SelectTrigger id={id}>
          <SelectValue />
        </SelectTrigger>
        <SelectContent>
          {choices.map((choice) => (
            <SelectItem key={choice} value={choice}>
              {choice}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
    </Field>
  )
}

function NumberField({
  label,
  value,
  min,
  max,
  onChange,
  children,
}: {
  label: string
  value: number | null
  min?: number
  max?: number
  onChange: (value: number | null) => void
  children?: React.ReactNode
}) {
  const id = useId()
  return (
    <Field className="gap-1.5">
      <FieldLabel htmlFor={id}>{label}</FieldLabel>
      <NumberInput
        id={id}
        value={value}
        min={min}
        max={max}
        onValueChange={onChange}
      />
      {children}
    </Field>
  )
}

function NumberWithSlider({
  label,
  value,
  min,
  max,
  onChange,
}: {
  label: string
  value: number
  min: number
  max: number
  onChange: (value: number) => void
}) {
  return (
    <NumberField
      label={label}
      value={value}
      min={min}
      max={max}
      onChange={(value) => value !== null && onChange(value)}
    >
      <Slider
        aria-label={label}
        className="py-1.5"
        value={value}
        min={min}
        max={max}
        onValueChange={(value) => onChange(value as number)}
      />
    </NumberField>
  )
}

function Toggle({
  label,
  isOn,
  onChange,
}: {
  label: string
  isOn: boolean
  onChange: (isOn: boolean) => void
}) {
  const id = useId()
  return (
    <Field orientation="horizontal">
      <Checkbox id={id} checked={isOn} onCheckedChange={onChange} />
      <FieldLabel htmlFor={id}>{label}</FieldLabel>
    </Field>
  )
}
