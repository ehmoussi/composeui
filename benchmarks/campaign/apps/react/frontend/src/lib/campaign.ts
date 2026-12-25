/** The runs of a campaign, as the server packs them, and the columns that they have. */

/** The columns, in the order of the table and of the packed runs, with their decimals. */
export const COLUMNS = [
  { name: "Fins", decimals: 0 },
  { name: "Fin thickness (mm)", decimals: 2 },
  { name: "Fin height (mm)", decimals: 1 },
  { name: "Base thickness (mm)", decimals: 1 },
  { name: "Air speed (m/s)", decimals: 2 },
  { name: "Power (W)", decimals: 0 },
  { name: "Final temperature (°C)", decimals: 1 },
  { name: "Mass (g)", decimals: 1 },
  { name: "Pressure drop (Pa)", decimals: 2 },
  { name: "Cost (€)", decimals: 2 },
] as const

export type ColumnName = (typeof COLUMNS)[number]["name"]

/** What a failed run has for a result: over every value of a campaign. */
export const MISSING = 0xffff

export interface Column {
  /**
   * The value of the run n is at n - 1. It is an integer, in units of the last decimal: a
   * comparison is then exact, which `0.5 + 7 * 0.1 <= 1.2` is not.
   */
  values: Uint16Array
  /** Units for 1: 100 for two decimals. */
  scale: number
  decimals: number
}

export type Size = 5000 | 50000

export interface Campaign {
  size: Size
  columns: Record<ColumnName, Column>
}

export function unpackCampaign(size: Size, packed: ArrayBuffer): Campaign {
  const columns = COLUMNS.map(({ name, decimals }, index) => [
    name,
    {
      values: new Uint16Array(packed, index * size * Uint16Array.BYTES_PER_ELEMENT, size),
      scale: 10 ** decimals,
      decimals,
    },
  ])
  return { size, columns: Object.fromEntries(columns) }
}

/** Get a value, or nothing for a result of a failed run. */
export function readValue({ values, scale }: Column, run: number): number | undefined {
  const value = values[run - 1]
  return value === MISSING ? undefined : value / scale
}

/** Write a value with the decimals of its column. */
export function formatValue(column: Column, run: number): string {
  return readValue(column, run)?.toFixed(column.decimals) ?? ""
}

export function hasFailed(campaign: Campaign, run: number): boolean {
  return campaign.columns["Mass (g)"].values[run - 1] === MISSING
}
