import type { FieldName, HeatSinkForm } from "@/lib/heat-sink"

/** The highest temperature that the component accepts, in °C. */
export const LIMIT = 90

export const VARIED_INPUTS = [
  { label: "Fins", value: "fin_count" },
  { label: "Fin thickness (mm)", value: "fin_thickness" },
  { label: "Fin height (mm)", value: "fin_height" },
  { label: "Air speed (m/s)", value: "air_speed" },
  { label: "Air temperature (°C)", value: "air_temperature" },
  { label: "Power (W)", value: "power" },
] satisfies { label: string; value: FieldName }[]

export function getInputLabel(name: string): string {
  return VARIED_INPUTS.find((input) => input.value === name)?.label ?? name
}

export const NO_INPUT = "none"

/** An input that varies, with its texts as the user types them. */
export type VariedInput = { input: string; from: string; to: string; values: string }
export type StudyForm = { first: VariedInput; second: VariedInput }

export const FIRST_STUDY: StudyForm = {
  first: { input: "fin_count", from: "4", to: "40", values: "19" },
  second: { input: "fin_thickness", from: "0.5", to: "2", values: "16" },
}

/** What the page sends to the server. */
export type StudyRequest =
  | { action: "run"; form: HeatSinkForm; first: VariedInput; second: VariedInput | null }
  | { action: "stop" }
  | { action: "continue" }

export type Status = "Ready" | "Running" | "Stopped" | "Finished"
export type Result = { highest: number | null; error: string }

/** What the server sends to the page. */
export type StudyUpdate =
  | { type: "started"; inputs: string[]; axes: number[][] }
  | { type: "progress"; status: Status; results: Result[] }
  | { type: "refused"; message: string }

/** A study: the values of each input that varies, and the results of its first points. */
export type Study = { number: number; inputs: string[]; axes: number[][]; results: Result[] }

export type Point = {
  number: number
  /** The values of the inputs that vary, in the order of `Study.inputs`. */
  values: number[]
  highest?: number
  state: "Waiting" | "Done" | "Failed"
  error: string
}

/** Get every point of a study, in the order in which the server computes them. */
export function listPoints({ axes: [first, second], results }: Study): Point[] {
  const combinations = first.flatMap((x) => (second ? second.map((y) => [x, y]) : [[x]]))
  return combinations.map((values, index) => {
    const result = results[index]
    return {
      number: index + 1,
      values,
      highest: result?.highest ?? undefined,
      state: !result ? "Waiting" : result.highest === null ? "Failed" : "Done",
      error: result?.error ?? "",
    }
  })
}

export function writeCsv(inputs: string[], points: Point[]): string {
  const rows = points.map(({ number, values, highest, state, error }) => {
    const quoted = error && `"${error.replaceAll('"', '""')}"`
    return [number, ...values, highest ?? "", state, quoted]
  })
  const header = ["point", ...inputs, "highest", "state", "error"]
  return [header, ...rows].map((row) => `${row.join(",")}\r\n`).join("")
}
