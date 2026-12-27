import { useEffect, useReducer, useRef } from "react"

import type { Status, Study, StudyRequest, StudyUpdate } from "@/lib/study"

type State = {
  isConnected: boolean
  status: Status
  study: Study | null
  /** Why nothing started, or why the page no longer works. */
  message: string | null
}

type Action =
  | StudyUpdate
  | { type: "connected" }
  | { type: "disconnected" }
  /** The user changed what the message was about. */
  | { type: "edited" }

const FIRST_STATE: State = { isConnected: false, status: "Ready", study: null, message: null }

function reduce(state: State, action: Action): State {
  switch (action.type) {
    case "connected":
      return { ...state, isConnected: true }
    case "disconnected":
      return {
        ...state,
        isConnected: false,
        message: "The page lost the server: reload it to start again",
      }
    case "edited":
      return state.isConnected && state.message ? { ...state, message: null } : state
    case "refused":
      return { ...state, message: action.message }
    case "started": {
      const number = (state.study?.number ?? 0) + 1
      const study = { number, inputs: action.inputs, axes: action.axes, results: [] }
      return { ...state, status: "Running", study, message: null }
    }
    case "progress": {
      if (!state.study) return state
      const results = [...state.study.results, ...action.results]
      return { ...state, status: action.status, study: { ...state.study, results } }
    }
  }
}

/** Follow the study of this page, over a WebSocket that is its session on the server. */
export function useStudy() {
  const [state, dispatch] = useReducer(reduce, FIRST_STATE)
  const socketRef = useRef<WebSocket>(null)

  useEffect(() => {
    const socket = new WebSocket("/api/session")
    socket.onopen = () => dispatch({ type: "connected" })
    socket.onmessage = (event) => dispatch(JSON.parse(event.data) as StudyUpdate)
    socket.onclose = () => dispatch({ type: "disconnected" })
    socketRef.current = socket
    return () => {
      socket.onclose = null
      socket.close()
    }
  }, [])

  return {
    ...state,
    send: (request: StudyRequest) => socketRef.current?.send(JSON.stringify(request)),
    refuse: (message: string) => dispatch({ type: "refused", message }),
    noteEdit: () => dispatch({ type: "edited" }),
  }
}
