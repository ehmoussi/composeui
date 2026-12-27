import { keepPreviousData, queryOptions } from "@tanstack/react-query"

import type { Field, Range, Selection, Size, View } from "@/lib/pipe"

/** The outside of the hexahedra of a selection. */
export interface Surface {
  selection: Selection
  points: Float32Array<ArrayBuffer>
  triangles: Uint32Array<ArrayBuffer>
  /** The two ends of each sharp edge. */
  outline: Float32Array<ArrayBuffer>
}

/** All that an image needs, for one view: it shows together. */
export interface Frame {
  view: View
  surface: Surface
  /** The lowest and the highest value of the field over all the steps. */
  limits: Range
  /** The value of each point, in the unit of the field. */
  values: Float32Array<ArrayBuffer>
  /** How far each point moves along x, y and z, in mm. */
  displacements: Float32Array<ArrayBuffer> | null
}

type Parameters = Record<string, string | number | boolean | null>

async function get(path: string, parameters: Parameters, signal?: AbortSignal) {
  const query = new URLSearchParams()
  for (const [name, value] of Object.entries(parameters)) {
    if (value !== null) query.set(name, String(value))
  }
  const response = await fetch(`/api/${path}?${query}`, { signal })
  if (!response.ok) throw new Error(`${response.status} for ${response.url}`)
  return response
}

async function getBuffer(
  path: string,
  parameters: Parameters,
  signal?: AbortSignal
) {
  return (await get(path, parameters, signal)).arrayBuffer()
}

function limitsOptions(size: Size) {
  return queryOptions({
    queryKey: ["limits", size],
    queryFn: async (): Promise<Record<Field, Range>> =>
      (await get("limits", { size })).json(),
  })
}

export function surfaceOptions({ size, inner, outer, cut }: Selection) {
  const selection = { size, inner, outer, cut }
  return queryOptions({
    queryKey: ["surface", selection],
    queryFn: async (): Promise<Surface> => {
      const buffer = await getBuffer("surface", { ...selection })
      const [points, triangles, outline] = new Uint32Array(buffer, 0, 3)
      const start = 3 * Uint32Array.BYTES_PER_ELEMENT
      return {
        selection,
        points: new Float32Array(buffer, start, points),
        triangles: new Uint32Array(buffer, start + 4 * points, triangles),
        outline: new Float32Array(
          buffer,
          start + 4 * (points + triangles),
          outline
        ),
      }
    },
    structuralSharing: false,
  })
}

export function edgesOptions(selection: Selection) {
  return queryOptions({
    queryKey: ["edges", selection],
    queryFn: async () =>
      new Uint32Array(await getBuffer("edges", { ...selection })),
    structuralSharing: false,
  })
}

export function frameOptions(view: View) {
  const { field, step, isDeformed, ...selection } = view
  return queryOptions({
    queryKey: ["frame", view],
    // A newer view aborts the requests for the values, not the one for the surface: the next
    // step needs it too.
    queryFn: async ({ client, signal }): Promise<Frame> => {
      const [surface, limits, values, moves] = await Promise.all([
        client.ensureQueryData(surfaceOptions(selection)),
        client.ensureQueryData(limitsOptions(selection.size)),
        getBuffer("values", { ...selection, field, step }, signal),
        isDeformed
          ? getBuffer("displacements", { ...selection, step }, signal)
          : null,
      ])
      return {
        view,
        surface,
        limits: limits[field],
        values: new Float32Array(values),
        displacements: moves && new Float32Array(moves),
      }
    },
    placeholderData: keepPreviousData,
    structuralSharing: false,
    // the browser's cache keeps the arrays longer, outside of the page's memory
    gcTime: 10_000,
  })
}
