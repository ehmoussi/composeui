/** The state of the page that nobody else sees, and what changes it. */

import { type Campaign } from "@/lib/campaign"
import {
  type FilterName,
  type Filters,
  findBounds,
  isInside,
  NO_FILTERS,
  type PointsTitle,
  type Range,
  type Selection,
  type Selections,
} from "@/lib/filters"

export interface View {
  filters: Filters
  selections: Selections
}

export interface ExplorerState extends View {
  campaign: Campaign
  current: number | null
  pointed: number | null
}

export type ExplorerAction =
  | { type: "filter"; name: FilterName; range: Range }
  | { type: "select"; title: PointsTitle; selection: Selection | null }
  | { type: "reset" }
  | { type: "point"; run: number | null }
  | { type: "pick"; run: number }

export function startExplorer({ campaign, view }: { campaign: Campaign; view: View }) {
  return { ...view, campaign, current: null, pointed: null } satisfies ExplorerState
}

export function changeExplorer(state: ExplorerState, action: ExplorerAction): ExplorerState {
  switch (action.type) {
    case "filter":
      return leaveHidden({
        ...state,
        filters: { ...state.filters, [action.name]: action.range },
      })
    case "select": {
      if (!action.selection && !state.selections[action.title]) return state
      const selections = { ...state.selections, [action.title]: action.selection ?? undefined }
      return leaveHidden({ ...state, selections })
    }
    case "reset":
      return { ...state, filters: NO_FILTERS, selections: {} }
    case "point":
      return action.run === state.pointed ? state : { ...state, pointed: action.run }
    case "pick":
      return { ...state, current: action.run }
  }
}

/** A run that is no longer shown is neither current nor pointed, also when it comes back. */
function leaveHidden(state: ExplorerState): ExplorerState {
  const bounds = findBounds(state.campaign, state.filters, state.selections)
  const keep = (run: number | null) => (run !== null && isInside(bounds, run) ? run : null)
  return { ...state, current: keep(state.current), pointed: keep(state.pointed) }
}
