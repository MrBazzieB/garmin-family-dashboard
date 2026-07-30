import {
  Area,
  AreaChart,
  CartesianGrid,
  ReferenceArea,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts"
import type { DayActivity, IntradaySeries } from "@/lib/api"

const DAY_SECONDS = 86400
const TICKS = [0, 21600, 43200, 64800, 86400]

export function fmtClock(offset: number): string {
  const clamped = Math.max(0, Math.min(offset, DAY_SECONDS))
  const hours = String(Math.floor(clamped / 3600) % 24).padStart(2, "0")
  const minutes = String(Math.floor((clamped % 3600) / 60)).padStart(2, "0")
  // 86400 is the right edge of the axis, rendered as 24:00 rather than 00:00.
  return offset >= DAY_SECONDS ? "24:00" : `${hours}:${minutes}`
}

// start_time_local is "YYYY-MM-DD HH:MM:SS" — parse the clock digits directly;
// new Date(...) on it would route through the host timezone.
function activitySpan(a: DayActivity): { start: number; end: number } | null {
  const time = a.start_time_local?.split(" ")[1]
  if (!time) return null
  const [h, m, s] = time.split(":").map(Number)
  const start = h * 3600 + m * 60 + (s || 0)
  return { start, end: Math.min(start + (a.duration_seconds ?? 0), DAY_SECONDS) }
}

export function IntradayChart({
  series,
  activities,
  color = "var(--color-series-1)",
  height = 140,
}: {
  series: IntradaySeries
  activities: DayActivity[]
  color?: string
  height?: number
}) {
  if (series.points.length === 0) return null

  const data = series.points.map((p) => ({
    offset: p.offset_seconds,
    value: p.value,
  }))
  const spans = activities
    .map(activitySpan)
    .filter((s): s is { start: number; end: number } => s !== null)

  return (
    <div className="rounded-lg border border-[var(--color-hairline)] bg-[var(--color-surface)] p-4">
      <div className="mb-2 flex items-baseline justify-between">
        <p className="text-xs font-semibold">{series.label}</p>
        <p className="text-xs text-[var(--color-ink-muted)]">{series.unit}</p>
      </div>
      <ResponsiveContainer width="100%" height={height}>
        <AreaChart data={data}>
          <CartesianGrid stroke="var(--color-hairline)" vertical={false} />
          <XAxis
            dataKey="offset"
            type="number"
            domain={[0, DAY_SECONDS]}
            ticks={TICKS}
            tickFormatter={fmtClock}
            tick={{ fontSize: 11, fill: "var(--color-ink-muted)" }}
            tickLine={false}
            axisLine={{ stroke: "var(--color-hairline)" }}
          />
          <YAxis
            tick={{ fontSize: 11, fill: "var(--color-ink-muted)" }}
            tickLine={false}
            axisLine={false}
            width={44}
            domain={["auto", "auto"]}
          />
          <Tooltip
            labelFormatter={(offset) => fmtClock(Number(offset))}
            formatter={(value) => [
              typeof value === "number" ? `${Math.round(value * 10) / 10} ${series.unit}` : "—",
              series.label,
            ]}
            contentStyle={{
              background: "var(--color-surface)",
              border: "1px solid var(--color-hairline)",
              borderRadius: 8,
              fontSize: 12,
              color: "var(--color-ink)",
            }}
          />
          {spans.map((span, i) => (
            <ReferenceArea
              key={i}
              x1={span.start}
              x2={span.end}
              fill="var(--color-series-2)"
              fillOpacity={0.12}
            />
          ))}
          <Area
            type="monotone"
            dataKey="value"
            stroke={color}
            strokeWidth={2}
            fill={color}
            fillOpacity={0.08}
            dot={false}
            connectNulls={false}
            isAnimationActive={false}
          />
        </AreaChart>
      </ResponsiveContainer>
    </div>
  )
}
