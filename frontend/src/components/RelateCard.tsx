import { useQuery } from "@tanstack/react-query"
import { useState } from "react"
import { CartesianGrid, ResponsiveContainer, Scatter, ScatterChart, Tooltip, XAxis, YAxis } from "recharts"
import { AXIS_LINE, TICK, TOOLTIP_STYLE } from "@/components/chartStyle"
import { SectionTitle } from "@/components/PageState"
import { Panel } from "@/components/Panel"
import { Label } from "@/components/ui/label"
import { Skeleton } from "@/components/ui/skeleton"
import { fetchCatalog, fetchRelation, type MetricInfo, type Relation } from "@/lib/api"
import { formatDay } from "@/lib/format"

const SELECT_CLASS = "h-8 w-full rounded-lg border border-input bg-[var(--color-surface)] px-2 text-sm"

function describe(relation: Relation, x: string, y: string): string {
  const { strength, correlation, pairs } = relation
  if (strength === "too_few_days") {
    return pairs.length < 14
      ? `Only ${pairs.length} days have both. Two weeks is the least that says anything.`
      : "One of these never changes, so there is nothing to compare."
  }
  if (strength === "none") return `No clear link in ${pairs.length} days.`
  const direction = (correlation ?? 0) > 0 ? "higher" : "lower"
  return `A ${strength} link over ${pairs.length} days: when ${x} is higher, ${y} tends to be ${direction}. That doesn't prove one causes the other.`
}

// "Resting heart rate" reads as lower case mid-sentence; "HRV" keeps its caps.
const inline = (label: string) => (/^.[A-Z0-9]/.test(label) ? label : label[0].toLowerCase() + label.slice(1))

export function RelateCard() {
  const catalog = useQuery({ queryKey: ["catalog"], queryFn: fetchCatalog })
  const [x, setX] = useState("sleep_hours")
  const [y, setY] = useState("training_readiness")
  const [lag, setLag] = useState<0 | 1>(0)
  const query = useQuery({
    queryKey: ["relate", x, y, lag],
    queryFn: () => fetchRelation({ x, y, lag_days: lag }),
  })
  const metrics = catalog.data?.metrics ?? []
  const info = (name: string): MetricInfo | undefined => metrics.find((m) => m.name === name)
  const [xLabel, yLabel] = [info(x)?.label ?? x, info(y)?.label ?? y]

  const picker = (id: string, label: string, value: string, onChange: (v: string) => void) => (
    <div className="min-w-40 flex-1 space-y-1">
      <Label htmlFor={id}>{label}</Label>
      <select id={id} className={SELECT_CLASS} value={value} onChange={(e) => onChange(e.target.value)}>
        {metrics.map((m) => (
          <option key={m.name} value={m.name}>
            {m.label}
          </option>
        ))}
      </select>
    </div>
  )

  return (
    <Panel>
      <SectionTitle hint="Pick any two measurements from the last six months. Each dot is one day.">
        What goes with what
      </SectionTitle>
      <div className="flex flex-wrap gap-3">
        {picker("relate-x", "When this changes", x, setX)}
        {picker("relate-y", "What happens to this", y, setY)}
        <div className="min-w-32 space-y-1">
          <Label htmlFor="relate-lag">Compared on</Label>
          <select
            id="relate-lag"
            className={SELECT_CLASS}
            value={lag}
            onChange={(e) => setLag(e.target.value === "1" ? 1 : 0)}
          >
            <option value={0}>the same day</option>
            <option value={1}>the next day</option>
          </select>
        </div>
      </div>
      {query.isError ? <p className="mt-4 text-sm text-[var(--color-danger)]">Couldn't compare these.</p> : null}
      {query.isPending ? <Skeleton className="mt-4 h-64 w-full" /> : null}
      {query.data ? (
        <>
          <p className="my-4 max-w-prose text-sm">
            {describe(query.data, inline(xLabel), inline(yLabel) + (lag ? " the next day" : ""))}
          </p>
          {query.data.pairs.length > 0 ? (
            <ResponsiveContainer width="100%" height={260}>
              <ScatterChart margin={{ bottom: 12, right: 8 }}>
                <CartesianGrid stroke="var(--color-hairline)" />
                <XAxis
                  dataKey="x"
                  name={xLabel}
                  type="number"
                  domain={["auto", "auto"]}
                  tick={TICK}
                  tickLine={false}
                  axisLine={AXIS_LINE}
                  label={{ value: xLabel, position: "insideBottom", offset: -8, ...TICK }}
                />
                <YAxis dataKey="y" name={yLabel} type="number" domain={["auto", "auto"]} tick={TICK} tickLine={false} axisLine={false} width={44} />
                <Tooltip
                  cursor={false}
                  contentStyle={TOOLTIP_STYLE}
                  formatter={(value) => Number(Number(value).toFixed(1)).toLocaleString()}
                  labelFormatter={(_, payload) => formatDay(String(payload?.[0]?.payload?.date ?? ""))}
                />
                <Scatter data={query.data.pairs} fill="var(--color-series-1)" fillOpacity={0.55} isAnimationActive={false} />
              </ScatterChart>
            </ResponsiveContainer>
          ) : null}
        </>
      ) : null}
    </Panel>
  )
}
