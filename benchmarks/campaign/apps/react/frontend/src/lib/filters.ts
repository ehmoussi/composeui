/** What the user narrows the runs with, and the runs that are left. */

import { type Campaign, type ColumnName } from "@/lib/campaign"

/** The lowest and the highest value to show. */
export type Range = readonly [low: number, high: number]

export const FILTERS = [
  { name: "Final temperature (°C)", limits: [25, 180], step: 1, decimals: 0 },
  { name: "Mass (g)", limits: [0, 500], step: 5, decimals: 0 },
  { name: "Pressure drop (Pa)", limits: [0, 400], step: 5, decimals: 0 },
  { name: "Cost (€)", limits: [0, 20], step: 0.5, decimals: 1 },
  { name: "Fins", limits: [4, 30], step: 1, decimals: 0 },
  { name: "Air speed (m/s)", limits: [0.5, 8], step: 0.1, decimals: 1 },
] as const satisfies { name: ColumnName; limits: Range; step: number; decimals: number }[]

export type FilterName = (typeof FILTERS)[number]["name"]
export type Filters = Record<FilterName, Range>

export const NO_FILTERS = Object.fromEntries(
  FILTERS.map(({ name, limits }) => [name, limits])
) as unknown as Filters

/** The charts of points. Their axes go over the limits of the filters of the same names. */
export const POINTS_CHARTS = [
  { title: "Mass and temperature", x: "Mass (g)", y: "Final temperature (°C)" },
  { title: "Pressure and cost", x: "Pressure drop (Pa)", y: "Cost (€)" },
] as const

export type PointsTitle = (typeof POINTS_CHARTS)[number]["title"]

/** The rectangle that the user drew in a chart of points. */
export interface Selection {
  x: Range
  y: Range
}
export type Selections = Partial<Record<PointsTitle, Selection>>

/** A condition on a column, in the units of its values. */
interface Bound {
  values: Uint16Array
  low: number
  high: number
}

/** Get the conditions of the filters and of the selections. A filter at its limits has none. */
export function findBounds(campaign: Campaign, filters: Filters, selections: Selections): Bound[] {
  const bounds: Bound[] = []
  for (const { name, limits } of FILTERS) {
    const [low, high] = filters[name]
    if (low === limits[0] && high === limits[1]) continue
    const { values, scale } = campaign.columns[name]
    bounds.push({ values, low: Math.round(low * scale), high: Math.round(high * scale) })
  }
  for (const { title, ...axes } of POINTS_CHARTS) {
    const selection = selections[title]
    if (!selection) continue
    for (const axis of ["x", "y"] as const) {
      const { values, scale } = campaign.columns[axes[axis]]
      const [low, high] = selection[axis]
      bounds.push({ values, low: low * scale, high: high * scale })
    }
  }
  return bounds
}

export function isInside(bounds: Bound[], run: number): boolean {
  return bounds.every(({ values, low, high }) => values[run - 1] >= low && values[run - 1] <= high)
}

/** Which runs are shown: 1 at n - 1 when the run n is. */
export interface Shown {
  mask: Uint8Array
  count: number
}

export function findShown(campaign: Campaign, bounds: Bound[]): Shown {
  const mask = new Uint8Array(campaign.size).fill(1)
  // a column after another, which the browser reads faster than a run after another
  for (const { values, low, high } of bounds) {
    for (let index = 0; index < mask.length; index++) {
      if (values[index] < low || values[index] > high) mask[index] = 0
    }
  }
  return { mask, count: mask.reduce((count, one) => count + one, 0) }
}

/** Count the runs shown in bars of the same width. The last bar has its upper edge too. */
export function countInBars(
  campaign: Campaign,
  { mask }: Shown,
  name: ColumnName,
  [first, last]: Range,
  bars: number
): number[] {
  const { values, scale } = campaign.columns[name]
  const counts = new Array<number>(bars).fill(0)
  const start = first * scale
  const width = ((last - first) * scale) / bars
  for (let index = 0; index < mask.length; index++) {
    if (mask[index]) counts[Math.min(Math.floor((values[index] - start) / width), bars - 1)]++
  }
  return counts
}
