export const SIZES = ["Small", "Medium", "Large"] as const
export const FIELDS = [
  "Von Mises stress (MPa)",
  "Axial stress (MPa)",
  "Displacement (mm)",
] as const
export const LAST_STEP = 20
export const OUTER_RADIUS = 80 // mm
export const LENGTH = 400 // mm

export type Size = (typeof SIZES)[number]
export type Field = (typeof FIELDS)[number]
/** The lowest and the highest value of a scale. */
export type Range = readonly [low: number, high: number]

/** The hexahedra to show: `cut` is the x where the plane is, `null` without a cut. */
export interface Selection {
  size: Size
  inner: boolean
  outer: boolean
  cut: number | null
}

/** What the server must send for an image. */
export interface View extends Selection {
  field: Field
  step: number
  isDeformed: boolean
}

/** What the user chooses. */
export interface Settings {
  size: Size
  field: Field
  step: number
  /** The ends of the scale, `null` for the limits of the field. */
  low: number | null
  high: number | null
  inner: boolean
  outer: boolean
  hasEdges: boolean
  isCut: boolean
  cutPosition: number
  deformation: number
  hasOutline: boolean
}

export const FIRST_SETTINGS: Settings = {
  size: "Small",
  field: "Von Mises stress (MPa)",
  step: LAST_STEP,
  low: null,
  high: null,
  inner: true,
  outer: true,
  hasEdges: false,
  isCut: false,
  cutPosition: 0,
  deformation: 0,
  hasOutline: false,
}

/** Write a value with the decimals that its field needs. */
export function format(value: number, field: Field): string {
  return value.toFixed(field === "Displacement (mm)" ? 3 : 1)
}
