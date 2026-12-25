/** The address that shows the same campaign with the same filters and selections. */

import { type Size } from "@/lib/campaign"
import { type View } from "@/lib/explorer"
import { FILTERS, NO_FILTERS, POINTS_CHARTS, type Range } from "@/lib/filters"

export function makeLink(size: Size, { filters, selections }: View): string {
  const link = new URL(window.location.pathname, window.location.origin)
  link.searchParams.set("runs", `${size}`)
  for (const { name, limits } of FILTERS) {
    const [low, high] = filters[name]
    if (low !== limits[0] || high !== limits[1]) link.searchParams.set(name, `${low}~${high}`)
  }
  for (const { title } of POINTS_CHARTS) {
    const selection = selections[title]
    if (selection) link.searchParams.set(title, [...selection.x, ...selection.y].join("~"))
  }
  return link.href
}

/** Read the address of the page. What is wrong in it is left out. */
export function readLink(): { size: Size; view: View } {
  const params = new URLSearchParams(window.location.search)
  const readNumbers = (name: string, count: number) => {
    const numbers = (params.get(name) ?? "").split("~").map(Number)
    return numbers.length === count && numbers.every(Number.isFinite) ? numbers : null
  }
  const view: View = { filters: { ...NO_FILTERS }, selections: {} }
  for (const { name, limits } of FILTERS) {
    const range = readNumbers(name, 2)
    if (!range) continue
    const [low, high] = range.map((one) => Math.min(Math.max(one, limits[0]), limits[1]))
    if (low <= high) view.filters[name] = [low, high] satisfies Range
  }
  for (const { title } of POINTS_CHARTS) {
    const sides = readNumbers(title, 4)
    if (sides) view.selections[title] = { x: [sides[0], sides[1]], y: [sides[2], sides[3]] }
  }
  return { size: params.get("runs") === "50000" ? 50000 : 5000, view }
}
