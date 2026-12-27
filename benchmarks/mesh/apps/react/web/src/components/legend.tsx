import { COLORS } from "@/lib/colors"
import { type Field, format, type Range } from "@/lib/pipe"

const BAR = { x: 8, y: 34, width: 18, height: 260 }
const TICKS = 5

/** The scale of colors. An SVG with its own fonts and colors, to draw it in the saved image too. */
export function Legend({
  field,
  range: [low, high],
  ref,
}: {
  field: Field
  range: Range
  ref: React.Ref<SVGSVGElement>
}) {
  return (
    <svg
      ref={ref}
      xmlns="http://www.w3.org/2000/svg"
      width={190}
      height={310}
      fontFamily="system-ui, sans-serif"
      fontSize={13}
      fill="#1f2937"
      className="pointer-events-none absolute top-4 right-4"
    >
      <defs>
        <linearGradient id="scale" x1="0" y1="1" x2="0" y2="0">
          {COLORS.map((color, index) => (
            <stop
              key={color}
              offset={index / (COLORS.length - 1)}
              stopColor={color}
            />
          ))}
        </linearGradient>
      </defs>
      <text x={BAR.x} y={18} fontWeight={600}>
        {field}
      </text>
      <rect {...BAR} fill="url(#scale)" />
      {Array.from({ length: TICKS }, (_, index) => {
        const share = index / (TICKS - 1)
        const y = BAR.y + BAR.height * (1 - share)
        return (
          <g key={index}>
            <path
              d={`M${BAR.x + BAR.width} ${y}h6`}
              stroke="#1f2937"
              strokeWidth={1}
            />
            <text x={BAR.x + BAR.width + 11} y={y + 4.5}>
              {format(low + share * (high - low), field)}
            </text>
          </g>
        )
      })}
    </svg>
  )
}
