import { useId } from "react"

import { Field, FieldError, FieldLabel } from "@/components/ui/field"
import { Input } from "@/components/ui/input"
import {
  Select,
  SelectContent,
  SelectGroup,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"

type FieldProps = {
  label: string
  value: string
  onChange: (value: string) => void
}

export function NumberField({
  label,
  value,
  onChange,
  error,
  disabled,
}: FieldProps & { error?: string; disabled?: boolean }) {
  const id = useId()
  return (
    <Field className="gap-1.5" data-invalid={Boolean(error)} data-disabled={disabled}>
      <FieldLabel htmlFor={id}>{label}</FieldLabel>
      <Input
        id={id}
        type="number"
        step="any"
        value={value}
        onChange={(event) => onChange(event.target.value)}
        aria-invalid={Boolean(error)}
        disabled={disabled}
      />
      {error && <FieldError className="text-xs">{error}</FieldError>}
    </Field>
  )
}

export function ChoiceField({
  label,
  value,
  onChange,
  choices,
}: FieldProps & { choices: { label: string; value: string }[] }) {
  const id = useId()
  return (
    <Field className="gap-1.5">
      <FieldLabel htmlFor={id}>{label}</FieldLabel>
      <Select items={choices} value={value} onValueChange={(choice) => choice && onChange(choice)}>
        <SelectTrigger id={id}>
          <SelectValue />
        </SelectTrigger>
        <SelectContent>
          <SelectGroup>
            {choices.map((choice) => (
              <SelectItem key={choice.value} value={choice.value}>
                {choice.label}
              </SelectItem>
            ))}
          </SelectGroup>
        </SelectContent>
      </Select>
    </Field>
  )
}
