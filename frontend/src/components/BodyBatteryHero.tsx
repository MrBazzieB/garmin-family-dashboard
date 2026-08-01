import { Line, LineChart, ResponsiveContainer } from "recharts"
import type { SeriesPoint } from "@/lib/api"
import { Panel } from "@/components/Panel"

export function BodyBatteryHero({
  value,
  sparkline,
}: {
  value: number | null
  sparkline: SeriesPoint[]
}) {
  return (
    <Panel>
      <p className="text-[11px] font-medium tracking-wider uppercase text-[var(--color-ink-muted)]">
        Body Battery
      </p>
      <p className="text-5xl font-semibold leading-tight">{value ?? "—"}</p>
      <div className="mt-2 h-10">
        {sparkline.length > 1 ? (
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={sparkline}>
              <Line
                type="monotone"
                dataKey="value"
                stroke="var(--color-series-1)"
                strokeWidth={2}
                dot={false}
              />
            </LineChart>
          </ResponsiveContainer>
        ) : null}
      </div>
    </Panel>
  )
}
