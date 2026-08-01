import { useQuery, useQueryClient } from "@tanstack/react-query"
import { useState } from "react"
import { Navigate } from "react-router"
import { AppHeader } from "@/components/AppHeader"
import { MetricChart } from "@/components/MetricChart"
import {
  ApiError,
  fetchCatalog,
  fetchDashboard,
  fetchDashboards,
  fetchLayout,
  fetchSeries,
  saveLayout,
  updateDashboard,
  type ChartSpec,
  type LayoutCard,
  type MetricInfo,
} from "@/lib/api"
import { DEFAULT_LAYOUT } from "@/lib/layout"
import { cn } from "@/lib/utils"
import { panelClass } from "@/components/Panel"

// Fixed category render order per spec.
const CATEGORY_ORDER = [
  "Daily activity",
  "Sleep",
  "Performance & readiness",
  "Body composition",
  "Activities",
]

function groupByCategory(metrics: MetricInfo[]): [string, MetricInfo[]][] {
  const map = new Map<string, MetricInfo[]>()
  for (const m of metrics) {
    const list = map.get(m.category) ?? []
    list.push(m)
    map.set(m.category, list)
  }
  // Render in fixed order; append any unknown categories at the end.
  const ordered: [string, MetricInfo[]][] = []
  for (const cat of CATEGORY_ORDER) {
    if (map.has(cat)) ordered.push([cat, map.get(cat)!])
  }
  for (const [cat, items] of map) {
    if (!CATEGORY_ORDER.includes(cat)) ordered.push([cat, items])
  }
  return ordered
}

function MetricRow({ metric }: { metric: MetricInfo }) {
  const queryClient = useQueryClient()
  const [expanded, setExpanded] = useState(false)
  const [added, setAdded] = useState(false)
  const [addError, setAddError] = useState<string | null>(null)
  const [selectedDashId, setSelectedDashId] = useState<string>("")
  const [dashAdded, setDashAdded] = useState(false)
  const [dashError, setDashError] = useState<string | null>(null)

  const series = useQuery({
    queryKey: ["explorer-series", metric.name],
    queryFn: () => fetchSeries({ metric: metric.name, range: "30d", chart: "line" }),
    enabled: expanded,
  })

  const dashboards = useQuery({
    queryKey: ["dashboards"],
    queryFn: fetchDashboards,
  })

  const hasSavedDashboards = (dashboards.data?.dashboards?.length ?? 0) > 0

  async function handleAddToMyDashboard() {
    setAddError(null)
    try {
      const layoutData = await fetchLayout()
      const existing: LayoutCard[] = layoutData.cards ?? DEFAULT_LAYOUT
      const newCard: LayoutCard = {
        kind: "custom",
        title: metric.label,
        spec: { metric: metric.name, range: "30d", chart: "line" },
      }
      await saveLayout([...existing, newCard])
      await queryClient.invalidateQueries({ queryKey: ["layout"] })
      setAdded(true)
    } catch (err) {
      setAddError(err instanceof Error ? err.message : "Failed to save")
    }
  }

  async function handleAddToSavedDashboard() {
    if (!selectedDashId) return
    setDashError(null)
    try {
      const dash = await fetchDashboard(selectedDashId)
      const newChart: { title: string; spec: ChartSpec } = {
        title: metric.label,
        spec: { metric: metric.name, range: "30d", chart: "line" },
      }
      await updateDashboard(dash.id, {
        name: dash.name,
        charts: [...dash.charts, newChart],
      })
      await queryClient.invalidateQueries({ queryKey: ["dashboards"] })
      await queryClient.invalidateQueries({ queryKey: ["dashboard", selectedDashId] })
      setDashAdded(true)
    } catch (err) {
      setDashError(err instanceof Error ? err.message : "Failed to save")
    }
  }

  return (
    <div className="border-b border-[var(--color-hairline)] last:border-b-0">
      <button
        type="button"
        className="flex w-full items-start gap-3 px-4 py-3 text-left hover:bg-[var(--color-plane)]"
        onClick={() => setExpanded((v) => !v)}
        aria-expanded={expanded}
      >
        <div className="flex-1 min-w-0">
          <span className="text-sm font-medium">
            {metric.label}
            <span className="ml-1.5 rounded bg-[var(--color-hairline)] px-1.5 py-0.5 text-[10px] font-normal text-[var(--color-ink-muted)]">
              {metric.unit}
            </span>
          </span>
          <p className="mt-0.5 text-xs text-[var(--color-ink-muted)]">{metric.description}</p>
        </div>
        <span className="mt-1 text-xs text-[var(--color-ink-muted)]">{expanded ? "▲" : "▼"}</span>
      </button>

      {expanded && (
        <div className="px-4 pb-4 pt-1">
          {series.isError ? (
            <p className="text-sm text-[var(--color-danger)]">Failed to load preview</p>
          ) : series.data ? (
            <MetricChart series={series.data.series} chart="line" height={160} />
          ) : (
            <div className="flex h-40 items-center justify-center text-sm text-[var(--color-ink-muted)]">
              Loading…
            </div>
          )}

          <div className="mt-3 flex flex-wrap items-center gap-3">
            {added ? (
              <span className="text-sm text-[var(--color-good)]">Added ✓</span>
            ) : (
              <button
                type="button"
                className="rounded border border-[var(--color-hairline)] px-3 py-1.5 text-sm hover:bg-[var(--color-plane)]"
                onClick={handleAddToMyDashboard}
              >
                Add to my dashboard
              </button>
            )}
            {addError && <span className="text-xs text-[var(--color-danger)]">{addError}</span>}

            {hasSavedDashboards && (
              <div className="flex items-center gap-2">
                <select
                  className="rounded border border-[var(--color-hairline)] bg-[var(--color-surface)] px-2 py-1.5 text-sm"
                  value={selectedDashId}
                  onChange={(e) => {
                    setSelectedDashId(e.target.value)
                    setDashAdded(false)
                    setDashError(null)
                  }}
                >
                  <option value="">Add to a saved dashboard…</option>
                  {dashboards.data!.dashboards.map((d) => (
                    <option key={d.id} value={String(d.id)}>
                      {d.name}
                    </option>
                  ))}
                </select>
                {selectedDashId && !dashAdded && (
                  <button
                    type="button"
                    className="rounded border border-[var(--color-hairline)] px-3 py-1.5 text-sm hover:bg-[var(--color-plane)]"
                    onClick={handleAddToSavedDashboard}
                  >
                    Add
                  </button>
                )}
                {dashAdded && <span className="text-sm text-[var(--color-good)]">Added ✓</span>}
                {dashError && <span className="text-xs text-[var(--color-danger)]">{dashError}</span>}
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  )
}

export default function DataExplorer() {
  const catalog = useQuery({
    queryKey: ["catalog"],
    queryFn: fetchCatalog,
  })

  const grouped = catalog.data ? groupByCategory(catalog.data.metrics) : []

  if (catalog.error instanceof ApiError && catalog.error.status === 401) {
    return <Navigate to="/login" replace />
  }

  return (
    <div className="min-h-screen">
      <AppHeader title="Browse data" />

      <main className="mx-auto max-w-3xl p-4 sm:p-6 space-y-8">
        {catalog.isError && (
          <p className="text-sm text-[var(--color-danger)]">Failed to load metric catalog</p>
        )}

        {grouped.map(([category, metrics]) => (
          <section key={category}>
            <h2 className="mb-2 text-sm font-semibold uppercase tracking-wide text-[var(--color-ink-muted)]">
              {category}
            </h2>
            <div className={cn(panelClass, "p-0")}>
              {metrics.map((m) => (
                <MetricRow key={m.name} metric={m} />
              ))}
            </div>
          </section>
        ))}

        {/* Beyond metrics — static section */}
        <section>
          <h2 className="mb-2 text-sm font-semibold uppercase tracking-wide text-[var(--color-ink-muted)]">
            Beyond metrics
          </h2>
          <div className={cn(panelClass, "p-0 divide-y divide-[var(--color-hairline)]")}>
            <div className="px-4 py-3">
              <p className="text-sm font-medium">Per-activity detail</p>
              <p className="mt-0.5 text-xs text-[var(--color-ink-muted)]">
                Splits, heart-rate zones, weather, exercise sets — open any activity
              </p>
            </div>
            <div className="px-4 py-3">
              <p className="text-sm font-medium">Intraday series</p>
              <p className="mt-0.5 text-xs text-[var(--color-ink-muted)]">
                Minute-level heart rate, stress, body battery, respiration, SpO2 for the last week — open any day view
              </p>
            </div>
            <div className="px-4 py-3">
              <p className="text-sm font-medium">Gear</p>
              <p className="mt-0.5 text-xs text-[var(--color-ink-muted)]">
                Shoe and device mileage, replacement reminders
              </p>
            </div>
            <div className="px-4 py-3">
              <p className="text-sm font-medium">Race predictions</p>
              <p className="mt-0.5 text-xs text-[var(--color-ink-muted)]">
                Garmin&rsquo;s estimated finish times for 5 K, 10 K, half, and full marathon
              </p>
            </div>
            <div className="px-4 py-3">
              <p className="text-sm font-medium">AI Coach</p>
              <p className="mt-0.5 text-xs text-[var(--color-ink-muted)]">
                Ask questions, get chart explanations, and set training goals
              </p>
            </div>
          </div>
        </section>
      </main>
    </div>
  )
}
