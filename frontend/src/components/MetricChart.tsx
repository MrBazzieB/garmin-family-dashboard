import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts"
import type { ActiveDotProps, BarRectangleItem } from "recharts"
import type { Series } from "@/lib/api"

const COLORS = [
  "var(--color-series-1)",
  "var(--color-series-2)",
  "var(--color-series-3)",
  "var(--color-series-4)",
]

type Row = { date: string } & Record<string, number | null | string>

function toRows(series: Series[]): Row[] {
  const byDate = new Map<string, Row>()
  for (const s of series) {
    for (const point of s.points) {
      const row = byDate.get(point.date) ?? { date: point.date }
      row[s.metric] = point.value
      byDate.set(point.date, row)
    }
  }
  return [...byDate.values()].sort((a, b) => a.date.localeCompare(b.date))
}

export function MetricChart({
  series,
  chart,
  height = 240,
  onDateClick,
}: {
  series: Series[]
  chart: "line" | "bar" | "area" | "stacked_bar"
  height?: number
  onDateClick?: (date: string) => void
}) {
  const rows = toRows(series)
  if (rows.length === 0) {
    return (
      <div
        style={{ height }}
        className="flex items-center justify-center text-sm text-[var(--color-ink-muted)]"
      >
        No data yet — run a sync to pull your history.
      </div>
    )
  }

  const axes = (
    <>
      <CartesianGrid stroke="var(--color-hairline)" vertical={false} />
      <XAxis
        dataKey="date"
        tick={{ fontSize: 11, fill: "var(--color-ink-muted)" }}
        tickLine={false}
        axisLine={{ stroke: "var(--color-hairline)" }}
        minTickGap={24}
      />
      <YAxis
        tick={{ fontSize: 11, fill: "var(--color-ink-muted)" }}
        tickLine={false}
        axisLine={false}
        width={44}
      />
      <Tooltip
        contentStyle={{
          background: "var(--color-surface)",
          border: "1px solid var(--color-hairline)",
          borderRadius: 8,
          fontSize: 12,
          color: "var(--color-ink)",
        }}
      />
      {series.length > 1 ? <Legend wrapperStyle={{ fontSize: 11 }} /> : null}
    </>
  )

  return (
    <ResponsiveContainer width="100%" height={height}>
      {chart === "line" ? (
        <LineChart data={rows}>
          {axes}
          {series.map((s, i) => (
            <Line
              key={s.metric}
              type="monotone"
              dataKey={s.metric}
              name={s.label}
              stroke={COLORS[i % COLORS.length]}
              strokeWidth={2}
              dot={false}
              activeDot={(dotProps: ActiveDotProps) => {
                const date = (dotProps.payload as { date?: string } | undefined)?.date
                return (
                  <circle
                    cx={dotProps.cx}
                    cy={dotProps.cy}
                    r={4}
                    strokeWidth={2}
                    stroke="var(--color-surface)"
                    fill={dotProps.fill}
                    style={{ cursor: onDateClick && date ? "pointer" : undefined }}
                    onClick={() => {
                      if (onDateClick && date) onDateClick(date)
                    }}
                  />
                )
              }}
            />
          ))}
        </LineChart>
      ) : chart === "area" ? (
        <AreaChart data={rows}>
          {axes}
          {series.map((s, i) => (
            <Area
              key={s.metric}
              type="monotone"
              dataKey={s.metric}
              name={s.label}
              stroke={COLORS[i % COLORS.length]}
              strokeWidth={2}
              fill={COLORS[i % COLORS.length]}
              fillOpacity={0.1}
              activeDot={(dotProps: ActiveDotProps) => {
                const date = (dotProps.payload as { date?: string } | undefined)?.date
                return (
                  <circle
                    cx={dotProps.cx}
                    cy={dotProps.cy}
                    r={4}
                    strokeWidth={2}
                    stroke="var(--color-surface)"
                    fill={dotProps.fill}
                    style={{ cursor: onDateClick && date ? "pointer" : undefined }}
                    onClick={() => {
                      if (onDateClick && date) onDateClick(date)
                    }}
                  />
                )
              }}
            />
          ))}
        </AreaChart>
      ) : (
        <BarChart data={rows}>
          {axes}
          {series.map((s, i) => (
            <Bar
              key={s.metric}
              dataKey={s.metric}
              name={s.label}
              stackId={chart === "stacked_bar" ? "a" : undefined}
              fill={COLORS[i % COLORS.length]}
              maxBarSize={24}
              radius={[4, 4, 0, 0]}
              cursor={onDateClick ? "pointer" : undefined}
              onClick={(barData: BarRectangleItem) => {
                const date = (barData?.payload as { date?: string } | undefined)?.date
                if (onDateClick && date) onDateClick(date)
              }}
            />
          ))}
        </BarChart>
      )}
    </ResponsiveContainer>
  )
}
