import { useState } from "react"
import { useQuery, useQueryClient } from "@tanstack/react-query"

import { Explorer } from "@/components/explorer"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import { type Size } from "@/lib/campaign"
import { getDecisionBook } from "@/lib/decisions"
import { NO_FILTERS } from "@/lib/filters"
import { readLink } from "@/lib/link"
import { campaignQuery } from "@/lib/queries"

const CAMPAIGNS: { label: string; value: Size }[] = [
  { label: "5,000 runs", value: 5000 },
  { label: "50,000 runs", value: 50000 },
]

export default function App() {
  const [{ size, view }, setStart] = useState(readLink)
  const { data: campaign, error } = useQuery(campaignQuery(size))
  const queryClient = useQueryClient()

  const change = (next: Size | null) => {
    if (!next || next === size) return
    getDecisionBook(size).forgetSteps()
    // the filters of the address were those of the first campaign
    window.history.replaceState(null, "", window.location.pathname)
    setStart({ size: next, view: { filters: NO_FILTERS, selections: {} } })
  }

  return (
    <div className="flex h-svh min-h-170 min-w-300 flex-col">
      <header className="flex items-center gap-6 px-3 py-2">
        <h1 className="text-lg font-semibold">Campaign explorer</h1>
        <div className="flex items-center gap-2 text-sm">
          <span id="campaign">Campaign</span>
          <Select
            items={CAMPAIGNS}
            value={size}
            onValueChange={change}
            // the runs of the others start to come while the user chooses
            onOpenChange={() =>
              CAMPAIGNS.forEach(({ value }) => queryClient.prefetchQuery(campaignQuery(value)))
            }
          >
            <SelectTrigger size="sm" aria-labelledby="campaign">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {CAMPAIGNS.map(({ label, value }) => (
                <SelectItem key={value} value={value}>
                  {label}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
      </header>
      {campaign ? (
        <Explorer key={size} campaign={campaign} view={view} />
      ) : (
        <p role="status" className="px-3 text-sm text-muted-foreground">
          {error ? `The runs cannot be loaded: ${error.message}` : "Loading the runs…"}
        </p>
      )}
    </div>
  )
}
