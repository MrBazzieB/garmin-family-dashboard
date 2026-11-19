import { useQuery } from "@tanstack/react-query"
import { useState } from "react"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { fetchCatalog, type ChartSpec, type DashboardChart } from "@/lib/api"
import { CHART_KINDS, GRANULARITIES, RANGE_PRESETS } from "@/lib/chartSpecEnums"

// Manual chart form: dropdowns over the metric catalogue. This is the
// zero-LLM path — saved dashboards must be fully usable with no coach
// configured. Also reused (prefilled) as the per-chart Edit form.
export function ChartForm({
  initial,
  onSubmit,
  onCancel,
}: {
  initial?: DashboardChart
  onSubmit: (chart: DashboardChart) => void
  onCancel: () => void
}) {
  const catalog = useQuery({ queryKey: ["catalog"], queryFn: fetchCatalog })
  const metrics = catalog.data?.metrics ?? []
  const [metric, setMetric] = useState(initial?.spec.metric ?? "steps")
  const [compareTo, setCompareTo] = useState(initial?.spec.compare_to ?? "")
  const [range, setRange] = useState<ChartSpec["range"]>(initial?.spec.range ?? "30d")
  const [granularity, setGranularity] = useState<ChartSpec["granularity"]>(
    initial?.spec.granularity ?? "day",
  )
  const [chart, setChart] = useState<ChartSpec["chart"]>(initial?.spec.chart ?? "line")
  const [title, setTitle] = useState(initial?.title ?? "")

  // When an AI-built chart with a custom range (start+end) is loaded for
  // editing, the range select has no date-picker, so we preserve the original
  // start/end if the user leaves range as "custom". If they switch to a
  // preset the dates are intentionally dropped.
  const initialCustomStart = initial?.spec.range === "custom" ? initial.spec.start : undefined
  const initialCustomEnd = initial?.spec.range === "custom" ? initial.spec.end : undefined

  const label = (name: string) => metrics.find((m) => m.name === name)?.label ?? name

  return (
    <form
      className="space-y-3"
      onSubmit={(e) => {
        e.preventDefault()
        const spec: ChartSpec = { metric, range, granularity, chart }
        if (compareTo) spec.compare_to = compareTo
        if (range === "custom" && initialCustomStart && initialCustomEnd) {
          spec.start = initialCustomStart
          spec.end = initialCustomEnd
        }
        onSubmit({ title: title.trim() || label(metric), spec })
      }}
    >
      <div className="space-y-1">
        <Label htmlFor="chart-metric">Metric</Label>
        <select
          id="chart-metric"
          className="w-full rounded-md border border-[var(--color-hairline)] bg-transparent p-2 text-sm"
          value={metric}
          onChange={(e) => setMetric(e.target.value)}
        >
          {metrics.map((m) => (
            <option key={m.name} value={m.name}>
              {m.label}
            </option>
          ))}
        </select>
      </div>
      <div className="space-y-1">
        <Label htmlFor="chart-compare">Compare to (optional)</Label>
        <select
          id="chart-compare"
          className="w-full rounded-md border border-[var(--color-hairline)] bg-transparent p-2 text-sm"
          value={compareTo}
          onChange={(e) => setCompareTo(e.target.value)}
        >
          <option value="">None</option>
          {metrics
            .filter((m) => m.name !== metric)
            .map((m) => (
              <option key={m.name} value={m.name}>
                {m.label}
              </option>
            ))}
        </select>
      </div>
      <div className="grid grid-cols-3 gap-2">
        <div className="space-y-1">
          <Label htmlFor="chart-range">Range</Label>
          <select
            id="chart-range"
            className="w-full rounded-md border border-[var(--color-hairline)] bg-transparent p-2 text-sm"
            value={range}
            onChange={(e) => setRange(e.target.value as ChartSpec["range"])}
          >
            {RANGE_PRESETS.map((r) => (
              <option key={r} value={r}>
                {r}
              </option>
            ))}
            {initialCustomStart && initialCustomEnd && (
              <option value="custom">custom (kept)</option>
            )}
          </select>
        </div>
        <div className="space-y-1">
          <Label htmlFor="chart-granularity">Buckets</Label>
          <select
            id="chart-granularity"
            className="w-full rounded-md border border-[var(--color-hairline)] bg-transparent p-2 text-sm"
            value={granularity}
            onChange={(e) => setGranularity(e.target.value as ChartSpec["granularity"])}
          >
            {GRANULARITIES.map((g) => (
              <option key={g} value={g}>
                {g}
              </option>
            ))}
          </select>
        </div>
        <div className="space-y-1">
          <Label htmlFor="chart-type">Chart</Label>
          <select
            id="chart-type"
            className="w-full rounded-md border border-[var(--color-hairline)] bg-transparent p-2 text-sm"
            value={chart}
            onChange={(e) => setChart(e.target.value as ChartSpec["chart"])}
          >
            {CHART_KINDS.map((c) => (
              <option key={c} value={c}>
                {c}
              </option>
            ))}
          </select>
        </div>
      </div>
      <div className="space-y-1">
        <Label htmlFor="chart-title">Title</Label>
        <Input
          id="chart-title"
          value={title}
          maxLength={120}
          placeholder={label(metric)}
          onChange={(e) => setTitle(e.target.value)}
        />
      </div>
      <div className="flex justify-end gap-2">
        <Button type="button" variant="ghost" onClick={onCancel}>
          Cancel
        </Button>
        <Button type="submit">Save</Button>
      </div>
    </form>
  )
}
