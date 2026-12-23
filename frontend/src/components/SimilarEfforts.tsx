import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts"
import { useNavigate } from "react-router"
import { AXIS_LINE, TICK, TOOLTIP_STYLE } from "@/components/chartStyle"
import { SectionTitle } from "@/components/PageState"
import { Panel } from "@/components/Panel"
import type { LoggedActivity, Sport } from "@/lib/api"
import { formatDay, formatSpeedValue, speedStyle, speedValue } from "@/lib/format"

function rank(efforts: LoggedActivity[], id: string): string {
  const faster = [...efforts].sort((a, b) => (b.avg_speed_mps ?? 0) - (a.avg_speed_mps ?? 0))
  const place = faster.findIndex((e) => e.activity_id === id) + 1
  const rest = `last ${efforts.length} at about this distance`
  if (place === 1) return `Your fastest of the ${rest}.`
  // Most training is meant to be slow, so only a good placing is worth saying.
  return place <= 3 ? `Number ${place} for speed of your ${rest}.` : `Your ${rest}.`
}

// This activity among others like it. A dot opens that activity.
export function SimilarEfforts({ id, sport, efforts }: { id: string; sport: Sport; efforts: LoggedActivity[] }) {
  const navigate = useNavigate()
  if (efforts.length < 2) return null
  const style = speedStyle(sport)
  const data = efforts.map((e) => ({
    id: e.activity_id,
    date: e.date,
    speed: speedValue(sport, e.avg_speed_mps),
    heartRate: e.avg_hr,
  }))
  return (
    <Panel>
      <SectionTitle hint={rank(efforts, id)}>Similar efforts</SectionTitle>
      <ResponsiveContainer width="100%" height={180}>
        <LineChart data={data} margin={{ right: 12 }}>
          <CartesianGrid stroke="var(--color-hairline)" vertical={false} />
          <XAxis
            dataKey="id"
            tick={TICK}
            tickLine={false}
            axisLine={AXIS_LINE}
            minTickGap={32}
            tickFormatter={(v: string) => formatDay(data.find((d) => d.id === v)?.date ?? "")}
          />
          <YAxis
            tick={TICK}
            tickLine={false}
            axisLine={false}
            width={44}
            domain={["auto", "auto"]}
            reversed={style.metres !== null}
            tickFormatter={(v: number) => formatSpeedValue(sport, v)}
          />
          <Tooltip
            contentStyle={TOOLTIP_STYLE}
            labelFormatter={(v) => {
              const effort = data.find((d) => d.id === v)
              return effort ? `${formatDay(effort.date)} · ${effort.heartRate ?? "—"} bpm` : ""
            }}
            formatter={(v) => [`${formatSpeedValue(sport, Number(v))} ${style.unit}`, style.label]}
          />
          <Line
            dataKey="speed"
            stroke="var(--color-series-1)"
            strokeWidth={2}
            isAnimationActive={false}
            dot={({ cx, cy, payload }) => {
              const current = payload.id === id
              return (
                <circle
                  key={payload.id}
                  cx={cx}
                  cy={cy}
                  r={current ? 6 : 4}
                  fill={current ? "var(--color-series-3)" : "var(--color-series-1)"}
                  stroke="var(--color-surface)"
                  strokeWidth={2}
                  style={{ cursor: current ? undefined : "pointer" }}
                  onClick={() => navigate(`/activity/${payload.id}`)}
                />
              )
            }}
          />
        </LineChart>
      </ResponsiveContainer>
    </Panel>
  )
}
