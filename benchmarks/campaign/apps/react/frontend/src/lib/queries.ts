/** What the page asks of the server, and keeps. */

import { QueryClient, queryOptions, skipToken } from "@tanstack/react-query"

import { type Campaign, hasFailed, type Size, unpackCampaign } from "@/lib/campaign"

export interface Curve {
  times: number[]
  temperatures: number[]
}

export const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      // the runs and their curves never change
      staleTime: Infinity,
      gcTime: Infinity,
      // the server can be on this computer, which needs no network
      networkMode: "always",
    },
  },
})

export const campaignQuery = (size: Size) =>
  queryOptions({
    queryKey: ["campaign", size],
    queryFn: async () => {
      const response = await fetchChecked(`/api/campaigns/${size}/runs`)
      return unpackCampaign(size, await response.arrayBuffer())
    },
    structuralSharing: false,
  })

export const curveQuery = ({ size, ...campaign }: Campaign, run: number | null) =>
  queryOptions({
    queryKey: ["curve", size, run],
    queryFn:
      run === null || hasFailed({ size, ...campaign }, run)
        ? skipToken
        : ({ signal }): Promise<Curve> =>
            inTurn(signal, async () => {
              const response = await fetchChecked(`/api/campaigns/${size}/curves/${run}`)
              return response.json()
            }),
  })

async function fetchChecked(address: string): Promise<Response> {
  const response = await fetch(address)
  if (!response.ok) throw new Error(`${address}: ${response.status}`)
  return response
}

/** The browser opens 6 connections to a server at most. */
const AT_ONCE = 4
let running = 0
const waiting: (() => void)[] = []

/**
 * Do a request when fewer than `AT_ONCE` are running, unless `signal` stops it before.
 *
 * A pointer that crosses the cloud points at dozens of runs a second. The curves of those that it
 * has left are never asked for, and do not hold the last one. A request that is sent goes to its
 * end: to stop it would close its connection, and the next one would wait for a new one.
 */
async function inTurn<Result>(
  signal: AbortSignal,
  request: () => Promise<Result>
): Promise<Result> {
  while (running >= AT_ONCE) {
    await new Promise<void>((resolve) => waiting.push(resolve))
    signal.throwIfAborted()
  }
  running++
  try {
    return await request()
  } finally {
    running--
    waiting.splice(0).forEach((resume) => resume())
  }
}
