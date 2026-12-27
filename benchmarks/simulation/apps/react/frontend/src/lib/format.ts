/** Write a number as Python's `:g` format does: 6 significant digits, without the last zeros. */
export function formatG(value: number): string {
  const [digits, power] = value.toExponential(5).split("e")
  const exponent = Number(power)
  if (exponent < -4 || exponent >= 6) {
    const sign = exponent < 0 ? "-" : "+"
    return `${Number(digits)}e${sign}${String(Math.abs(exponent)).padStart(2, "0")}`
  }
  return String(Number(value.toPrecision(6)))
}
