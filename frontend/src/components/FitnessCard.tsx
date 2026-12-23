import { useQuery } from "@tanstack/react-query"
import { useState } from "react"
import { Area, CartesianGrid, ComposedChart, Legend, Line, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts"
import { AXIS_LINE, TICK, TOOLTIP_STYLE } from "@/components/chartStyle"
import { Choice } from "@/components/Choice"
import { SectionTitle } from "@/components/PageState"
import { Panel } from "@/components/Panel"
import { Skeleton } from "@/components/ui/skeleton"
import { fetchFitness, type Fitness } from "@/lib/api"
import { formatDay } from "@/lib/format"

const RANGES = [
  { days: 90, label: "3 months" },
  { days: 180, label: "6 months" },
  { days: 365, label: "1 year" },
]

const ZONES: Record<NonNullable<Fitness["zone"]>, { title: string; meaning: string }> = {
  overreaching: { title: "Overreaching", meaning: "Fatigue is far ahead of fitness. Back off for a few days." },
  building: { title: "Building", meaning: "Enough load to get fitter, and tired in proportion." },
  steady: { title: "Steady", meaning: "Load matches what you're used to: fitness is holding." },
  fresh: { title: "Fresh", meaning: "Rested, with fitness intact. A good time to race or go hard." },
  detraining: { title: "Very fresh", meaning: "Fully rested, and fitness is starting to fade." },
}

function Reading({ label, value, hint }: { label: string; value: string; hint?: string }) {
  return (
    <div>
      <p className="text-xs text-[var(--color-ink-muted)]">{label}</p>
      <p className="text-xl font-semibold tabular-nums">{value}</p>
      {hint ? <p className="text-xs text-[var(--color-ink-secondary)]">{hint}</p> : null}
    </div>
  )
}

const signed = (value: number) => `${value > 0 ? "+" : ""}${value}`

export function FitnessCard() {
  const [days, setDays] = useState(180)
  const query = useQuery({ queryKey: ["fitness", days], queryFn: () => fetchFitness(days) })
  const now = query.data?.days.at(-1)
  return (
    <Panel>
      <div className="flex flex-wrap items-start justify-between gap-2">
        <SectionTitle hint="Fitness is your six-week average training load, fatigue your last week's. Form is the difference.">
          Fitness and form
        </SectionTitle>
        <div className="flex gap-1.5" role="group" aria-label="Range">
          {RANGES.map((range) => (
            <Choice key={range.days} on={days === range.days} onToggle={() => setDays(range.days)}>
              {range.label}
            </Choice>
          ))}
        </div>
      </div>
      {query.isError ? <p className="text-sm text-[var(--color-danger)]">Couldn't load your training load.</p> : null}
      {query.isPending ? <Skeleton className="h-64 w-full" /> : null}
      {query.data && !now ? (
        <p className="text-sm text-[var(--color-ink-secondary)]">
          No training load yet. Garmin adds it to activities recorded with heart rate.
        </p>
      ) : null}
      {query.data && now ? (
        <>
          <div className="mb-4 flex flex-wrap gap-x-8 gap-y-3">
            {query.data.zone ? (
              <div className="max-w-64">
                <p className="text-xs text-[var(--color-ink-muted)]">Right now</p>
                <p className="text-xl font-semibold">{ZONES[query.data.zone].title}</p>
                <p className="text-xs text-[var(--color-ink-secondary)]">{ZONES[query.data.zone].meaning}</p>
              </div>
            ) : null}
            <Reading
              label="Fitness"
              value={now.fitness.toFixed(0)}
              hint={query.data.change_28d != null ? `${signed(query.data.change_28d)} in 4 weeks` : undefined}
            />
            <Reading label="Fatigue" value={now.fatigue.toFixed(0)} />
            <Reading label="Form" value={signed(Math.round(now.form))} />
          </div>
          {query.data.settled_from && !query.data.zone ? (
            <p className="mb-3 text-xs text-[var(--color-ink-secondary)]">
              These averages need six weeks of activities to settle. They are reliable from{" "}
              {formatDay(query.data.settled_from)}.
            </p>
          ) : null}
          <ResponsiveContainer width="100%" height={260}>
            <ComposedChart data={query.data.days}>
              <CartesianGrid stroke="var(--color-hairline)" vertical={false} />
              <XAxis
                dataKey="date"
                tick={TICK}
                tickLine={false}
                axisLine={AXIS_LINE}
                minTickGap={40}
                tickFormatter={(d: string) => formatDay(d)}
              />
              <YAxis tick={TICK} tickLine={false} axisLine={false} width={38} />
              <Tooltip contentStyle={TOOLTIP_STYLE} labelFormatter={(d) => formatDay(String(d))} />
              <Legend wrapperStyle={{ fontSize: 11 }} />
              <Area
                dataKey="fitness"
                name="Fitness"
                stroke="var(--color-series-1)"
                fill="var(--color-series-1)"
                fillOpacity={0.12}
                strokeWidth={2}
                isAnimationActive={false}
              />
              <Line dataKey="fatigue" name="Fatigue" stroke="var(--color-series-3)" strokeWidth={1.5} dot={false} isAnimationActive={false} />
              <Line dataKey="form" name="Form" stroke="var(--color-series-2)" strokeWidth={1.5} dot={false} isAnimationActive={false} />
            </ComposedChart>
          </ResponsiveContainer>
        </>
      ) : null}
    </Panel>
  )
}
