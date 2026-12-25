import { useEffect, useState } from "react"

/** Get a value once it has stopped changing for a while (ms). */
export function useLateValue<Value>(value: Value, delay: number): Value {
  const [late, setLate] = useState(value)
  useEffect(() => {
    const timer = setTimeout(() => setLate(value), delay)
    return () => clearTimeout(timer)
  }, [value, delay])
  return late
}
