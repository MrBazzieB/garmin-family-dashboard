import { useMemo, useState } from "react"
import { Area, AreaChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts"
import { AXIS_LINE, TICK, TOOLTIP_STYLE } from "@/components/chartStyle"
import { Panel } from "@/components/Panel"
import type { Sport, Track } from "@/lib/api"
import { formatClock, formatSpeedValue, speedStyle } from "@/lib/format"
import { routePoints, trackRows, type TrackRow } from "@/lib/track"

const MAP_WIDTH = 640
const MAP_HEIGHT = 300

// The route's outline, drawn from the stored coordinates alone. No map tiles:
// fetching them would tell a map server where the family lives.
function RouteMap({ track, active }: { track: Track; active: number | null }) {
  const points = useMemo(() => routePoints(track, MAP_WIDTH, MAP_HEIGHT), [track])
  if (points.length === 0) return null
  const path = points.map((p, i) => `${i ? "L" : "M"}${p.x.toFixed(1)} ${p.y.toFixed(1)}`).join("")
  const here = active === null ? null : points.find((p) => p.index >= active)
  const start = points[0]
  const end = points[points.length - 1]
  return (
    <Panel>
      <p className="mb-2 text-sm font-semibold">Route</p>
      <svg viewBox={`0 0 ${MAP_WIDTH} ${MAP_HEIGHT}`} className="w-full" role="img" aria-label="Outline of the route, north up">
        <path
          d={path}
          fill="none"
          stroke="var(--color-series-1)"
          strokeWidth={3}
          strokeLinejoin="round"
          strokeLinecap="round"
        />
        <circle cx={end.x} cy={end.y} r={6} fill="var(--color-surface)" stroke="var(--color-ink)" strokeWidth={2} />
        <circle cx={start.x} cy={start.y} r={5} fill="var(--color-good)" stroke="var(--color-surface)" strokeWidth={2} />
        {here ? (
          <circle cx={here.x} cy={here.y} r={7} fill="var(--color-series-3)" stroke="var(--color-surface)" strokeWidth={2} />
        ) : null}
      </svg>
      <p className="mt-2 text-xs text-[var(--color-ink-muted)]">
        Green is the start, the ring is the finish. Point at a chart below to see where you were.
      </p>
    </Panel>
  )
}

type Channel = {
  key: "heartRate" | "speed" | "elevation"
  label: string
  unit: string
  color: string
  format: (value: number) => string
  reversed?: boolean
}

function ChannelChart({
  rows,
  channel,
  byDistance,
  onActive,
}: {
  rows: TrackRow[]
  channel: Channel
  byDistance: boolean
  onActive: (index: number | null) => void
}) {
  return (
    <div>
      <p className="mb-1 text-xs text-[var(--color-ink-secondary)]">
        {channel.label} <span className="text-[var(--color-ink-muted)]">{channel.unit}</span>
      </p>
      <ResponsiveContainer width="100%" height={130}>
        <AreaChart
          data={rows}
          syncId="activity-track"
          onMouseMove={(state) => {
            const index = Number(state.activeTooltipIndex)
            onActive(Number.isInteger(index) ? index : null)
          }}
          onMouseLeave={() => onActive(null)}
        >
          <CartesianGrid stroke="var(--color-hairline)" vertical={false} />
          <XAxis
            dataKey={byDistance ? "km" : "seconds"}
            type="number"
            domain={["dataMin", "dataMax"]}
            tick={TICK}
            tickLine={false}
            axisLine={AXIS_LINE}
            minTickGap={40}
            tickFormatter={(v: number) => (byDistance ? `${Math.round(v * 10) / 10} km` : formatClock(v))}
          />
          <YAxis
            tick={TICK}
            tickLine={false}
            axisLine={false}
            width={44}
            domain={["auto", "auto"]}
            reversed={channel.reversed}
            tickFormatter={channel.format}
          />
          <Tooltip
            contentStyle={TOOLTIP_STYLE}
            labelFormatter={(v) => (byDistance ? `${Number(v).toFixed(2)} km` : formatClock(Number(v)))}
            formatter={(v) => [`${channel.format(Number(v))} ${channel.unit}`, channel.label]}
          />
          <Area
            type="monotone"
            dataKey={channel.key}
            stroke={channel.color}
            strokeWidth={2}
            fill={channel.color}
            // A reversed axis would fill the wrong side of the line.
            fillOpacity={channel.reversed ? 0 : 0.1}
            dot={false}
            isAnimationActive={false}
          />
        </AreaChart>
      </ResponsiveContainer>
    </div>
  )
}

const whole = (value: number) => String(Math.round(value))

export function ActivityTrack({ track, sport }: { track: Track; sport: Sport }) {
  const [active, setActive] = useState<number | null>(null)
  const rows = useMemo(() => trackRows(track, sport), [track, sport])
  const style = speedStyle(sport)
  const channels: Channel[] = [
    { key: "heartRate", label: "Heart rate", unit: "bpm", color: "var(--color-danger)", format: whole },
    {
      key: "speed",
      label: style.label,
      unit: style.unit,
      color: "var(--color-series-1)",
      format: (v) => formatSpeedValue(sport, v),
      reversed: style.metres !== null,
    },
    { key: "elevation", label: "Elevation", unit: "m", color: "var(--color-series-2)", format: whole },
  ]
  const shown = channels.filter((c) => rows.some((r) => r[c.key] !== null))
  const byDistance = (rows.at(-1)?.km ?? 0) > 0
  return (
    <>
      <RouteMap track={track} active={active} />
      {shown.length > 0 ? (
        <Panel className="space-y-4">
          {shown.map((channel) => (
            <ChannelChart
              key={channel.key}
              rows={rows}
              channel={channel}
              byDistance={byDistance}
              onActive={setActive}
            />
          ))}
        </Panel>
      ) : null}
    </>
  )
}
