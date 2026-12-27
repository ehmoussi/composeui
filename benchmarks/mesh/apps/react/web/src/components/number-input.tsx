import { NumberField } from "@base-ui/react/number-field"

import { Input } from "@/components/ui/input"

/** A field for a number, with the look of the other fields. */
export function NumberInput(props: NumberField.Root.Props) {
  return (
    <NumberField.Root {...props}>
      <NumberField.Input render={<Input className="tabular-nums" />} />
    </NumberField.Root>
  )
}
