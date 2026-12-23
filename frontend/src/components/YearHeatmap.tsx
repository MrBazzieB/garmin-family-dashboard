import { useMemo } from "react"
import { useNavigate } from "react-router"
import type { Year } from "@/lib/api"
import { toISODate } from "@/lib/dates"
import { formatDay, formatDuration } from "@/lib/format"

const CELL = 12
const GAP = 2
const LEFT = 26
const TOP = 16
const STEPS = [0.3, 0.5, 0.75, 1]

type Cell = { date: string; week: number; weekday: number; minutes: number }

function cells(year: number, days: Year["days"]): Cell[] {
  const minutes = new Map(days.map((d) => [d.date, d.minutes]))
  const first = new Date(year, 0, 1)
  // Monday-first, like every other week in the app.
  const offset = (first.getDay() + 6) % 7
  const out: Cell[] = []
  for (let n = 0; new Date(year, 0, 1 + n).getFullYear() === year; n++) {
    const date = toISODate(new Date(year, 0, 1 + n))
    out.push({
      date,
      week: Math.floor((n + offset) / 7),
      weekday: (n + offset) % 7,
      minutes: minutes.get(date) ?? 0,
    })
  }
  return out
}

// Shade by quarter of this person's own active days, so a walker's year is as
// readable as a marathoner's.
function shades(days: Year["days"]): (minutes: number) => number {
  const sorted = days.map((d) => d.minutes).sort((a, b) => a - b)
  const cut = (q: number) => sorted[Math.floor(sorted.length * q)] ?? 0
  const cuts = [cut(0.25), cut(0.5), cut(0.75)]
  return (minutes) => STEPS[cuts.filter((c) => minutes > c).length]
}

export function YearHeatmap({ year, days }: { year: number; days: Year["days"] }) {
  const navigate = useNavigate()
  const grid = useMemo(() => cells(year, days), [year, days])
  const shade = useMemo(() => shades(days), [days])
  const width = LEFT + 54 * (CELL + GAP)
  const height = TOP + 7 * (CELL + GAP)
  return (
    <div className="overflow-x-auto">
      <svg viewBox={`0 0 ${width} ${height}`} className="w-full min-w-[680px]" role="img" aria-label={`${days.length} active days in ${year}`}>
        {grid
          .filter((c) => c.date.endsWith("-01"))
          .map((c) => (
            <text key={c.date} x={LEFT + c.week * (CELL + GAP)} y={10} fontSize={9} fill="var(--color-ink-muted)">
              {new Date(year, Number(c.date.slice(5, 7)) - 1, 1).toLocaleString("en", { month: "short" })}
            </text>
          ))}
        {["Mon", "Wed", "Fri"].map((day, i) => (
          <text key={day} x={0} y={TOP + i * 2 * (CELL + GAP) + 10} fontSize={9} fill="var(--color-ink-muted)">
            {day}
          </text>
        ))}
        {grid.map((c) => (
          <rect
            key={c.date}
            x={LEFT + c.week * (CELL + GAP)}
            y={TOP + c.weekday * (CELL + GAP)}
            width={CELL}
            height={CELL}
            rx={2.5}
            fill={c.minutes ? "var(--color-series-2)" : "var(--color-hairline)"}
            fillOpacity={c.minutes ? shade(c.minutes) : 0.5}
            style={{ cursor: c.minutes ? "pointer" : undefined }}
            onClick={c.minutes ? () => navigate(`/day/${c.date}`) : undefined}
          >
            <title>{`${formatDay(c.date)}: ${c.minutes ? formatDuration(c.minutes * 60) : "no activity"}`}</title>
          </rect>
        ))}
      </svg>
    </div>
  )
}
