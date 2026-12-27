import { formatG } from "@/lib/format"

export const MATERIALS = [
  { label: "Aluminium", value: "200" },
  { label: "Copper", value: "390" },
  { label: "Steel", value: "50" },
]

/** The number fields of the form, by the names of the model. The server checks their ranges too. */
export const NUMBER_FIELDS = [
  { name: "width", label: "Base width (mm)" },
  { name: "depth", label: "Base depth (mm)" },
  { name: "base_thickness", label: "Base thickness (mm)" },
  { name: "fin_count", label: "Fins" },
  { name: "fin_thickness", label: "Fin thickness (mm)" },
  { name: "fin_height", label: "Fin height (mm)" },
  { name: "source_width", label: "Component width (mm)" },
  { name: "power", label: "Power (W)" },
  { name: "air_speed", label: "Air speed (m/s)" },
  { name: "air_temperature", label: "Air temperature (°C)" },
] as const

type NumberFieldName = (typeof NUMBER_FIELDS)[number]["name"]
export type FieldName = "conductivity" | NumberFieldName
/** The texts of the form, as the user types them. */
export type HeatSinkForm = Record<FieldName, string>
export type HeatSink = Record<FieldName, number>

export const FIRST_FORM: HeatSinkForm = {
  conductivity: "200",
  width: "60",
  depth: "60",
  base_thickness: "5",
  fin_count: "12",
  fin_thickness: "1",
  fin_height: "30",
  source_width: "30",
  power: "60",
  air_speed: "2",
  air_temperature: "25",
}

export type FormCheck = {
  /** The numbers of the form, or `null` when it is wrong. */
  sink: HeatSink | null
  fieldErrors: Partial<Record<FieldName, string>>
  /** The problems of several fields together. */
  problems: string[]
}

function findFieldError(name: NumberFieldName, text: string): string | undefined {
  const value = text.trim() === "" ? NaN : Number(text)
  if (name === "fin_count") {
    const isAccepted = Number.isInteger(value) && value >= 1 && value <= 200
    return isAccepted ? undefined : "An integer from 1 to 200"
  }
  const low = name === "air_temperature" ? -273.15 : 0
  return value > low && value <= 10_000 ? undefined : `Over ${low}, up to 10,000`
}

export function checkForm(form: HeatSinkForm): FormCheck {
  const fieldErrors: FormCheck["fieldErrors"] = {}
  for (const { name } of NUMBER_FIELDS) {
    const error = findFieldError(name, form[name])
    if (error) fieldErrors[name] = error
  }
  const sink = Object.fromEntries(
    Object.entries(form).map(([name, text]) => [name, Number(text)])
  ) as HeatSink

  // a comparison of several fields says something only when each of them is right
  const areRight = (...names: FieldName[]) => names.every((name) => !(name in fieldErrors))
  const problems: string[] = []
  const fins = sink.fin_count * sink.fin_thickness
  if (areRight("fin_count", "fin_thickness", "width") && fins >= sink.width) {
    problems.push(
      `${sink.fin_count} fins take ${formatG(fins)} mm of the ${formatG(sink.width)} mm base`
    )
  }
  if (areRight("source_width", "width") && sink.source_width > sink.width) {
    problems.push("The component is wider than the base")
  }
  const isRight = problems.length === 0 && Object.keys(fieldErrors).length === 0
  return { sink: isRight ? sink : null, fieldErrors, problems }
}
