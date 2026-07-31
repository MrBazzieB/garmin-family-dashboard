import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { useState } from "react"
import { Link, Navigate, useParams, useSearchParams } from "react-router"
import { ChartCard } from "@/components/ChartCard"
import { ChartForm } from "@/components/ChartForm"
import { DetailDialog, PRESETS, type RangePatch } from "@/components/DetailDialog"
import { Button } from "@/components/ui/button"
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
import {
  ApiError,
  fetchCoachSettings,
  fetchDashboard,
  updateDashboard,
  type ChartSpec,
  type DashboardChart,
} from "@/lib/api"
import { isISODate } from "@/lib/dates"
import { BuildChartDialog } from "@/components/BuildChartDialog"

// Same re-validation discipline as Dashboard.tsx: the URL is user-editable,
// so invalid values degrade to the chart's own saved range.
function readRange(
  params: URLSearchParams,
  fallback: ChartSpec,
): Pick<ChartSpec, "range" | "start" | "end"> {
  const raw = params.get("range")
  if (raw === "custom") {
    const start = params.get("start")
    const end = params.get("end")
    if (isISODate(start) && isISODate(end) && start <= end) {
      return { range: "custom", start, end }
    }
    return { range: fallback.range }
  }
  if (raw && (PRESETS as readonly string[]).includes(raw)) return { range: raw as ChartSpec["range"] }
  return { range: fallback.range }
}

export default function SavedDashboard() {
  const { id = "" } = useParams()
  const queryClient = useQueryClient()
  const [searchParams, setSearchParams] = useSearchParams()
  const [formOpen, setFormOpen] = useState(false)
  const [buildOpen, setBuildOpen] = useState(false)
  const [editIndex, setEditIndex] = useState<number | null>(null)

  const dashboard = useQuery({
    queryKey: ["dashboard", id],
    queryFn: () => fetchDashboard(id),
  })
  const coachSettings = useQuery({
    queryKey: ["coachSettings"],
    queryFn: fetchCoachSettings,
  })

  const save = useMutation({
    mutationFn: (charts: DashboardChart[]) =>
      updateDashboard(Number(id), { name: dashboard.data!.name, charts }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["dashboard", id] })
      queryClient.invalidateQueries({ queryKey: ["dashboards"] })
    },
  })

  if (dashboard.error instanceof ApiError && dashboard.error.status === 401) {
    return <Navigate to="/login" replace />
  }
  if (dashboard.error instanceof ApiError && dashboard.error.status === 404) {
    return (
      <div className="mx-auto max-w-2xl p-6">
        <p>
          Dashboard not found.{" "}
          <Link to="/dashboards" className="underline">Back to dashboards</Link>.
        </p>
      </div>
    )
  }
  if (dashboard.error) {
    return (
      <div className="mx-auto max-w-2xl p-6">
        <p className="text-sm text-[var(--color-ink-muted)]">Something went wrong loading this dashboard.</p>
        <Link to="/dashboards" className="text-sm underline">Back to dashboards</Link>
      </div>
    )
  }
  if (!dashboard.data) return null

  const charts = dashboard.data.charts
  // Saved dashboards can repeat a metric, so drill-down state is keyed by
  // chart *index*, unlike the main dashboard's metric key.
  const detailRaw = searchParams.get("detail")
  const detailIndex =
    detailRaw !== null && /^\d+$/.test(detailRaw) ? Number(detailRaw) : null
  const detailChart =
    detailIndex !== null && detailIndex < charts.length ? charts[detailIndex] : null

  function openDetail(index: number) {
    const next = new URLSearchParams(searchParams)
    next.set("detail", String(index))
    next.set("range", charts[index].spec.range ?? "30d")
    next.delete("start")
    next.delete("end")
    setSearchParams(next)
  }

  function closeDetail() {
    const next = new URLSearchParams(searchParams)
    for (const key of ["detail", "range", "start", "end"]) next.delete(key)
    setSearchParams(next)
  }

  function setDetailRange(patch: RangePatch) {
    const next = new URLSearchParams(searchParams)
    next.set("range", patch.range ?? "30d")
    if (patch.range === "custom" && patch.start && patch.end) {
      next.set("start", patch.start)
      next.set("end", patch.end)
    } else {
      next.delete("start")
      next.delete("end")
    }
    setSearchParams(next)
  }

  function addChart(chart: DashboardChart) {
    save.mutate([...charts, chart], {
      onSuccess: () => setFormOpen(false),
    })
  }

  function editChart(index: number, chart: DashboardChart) {
    save.mutate(charts.map((c, i) => (i === index ? chart : c)), {
      onSuccess: () => setEditIndex(null),
    })
  }

  function removeChart(index: number) {
    if (!window.confirm(`Remove "${charts[index].title}"?`)) return
    save.mutate(charts.filter((_, i) => i !== index))
  }

  function move(index: number, delta: -1 | 1) {
    const target = index + delta
    if (target < 0 || target >= charts.length) return
    const next = [...charts]
    ;[next[index], next[target]] = [next[target], next[index]]
    save.mutate(next)
  }

  return (
    <div className="min-h-screen">
      <header className="flex items-center justify-between border-b border-[var(--color-hairline)] bg-[var(--color-surface)] px-6 py-3">
        <h1 className="text-sm font-bold">{dashboard.data.name}</h1>
        <div className="flex items-center gap-2">
          <Button size="sm" onClick={() => setFormOpen(true)}>
            Add chart
          </Button>
          {coachSettings.data?.configured && (
            <Button size="sm" variant="ghost" onClick={() => setBuildOpen(true)}>
              Build with AI
            </Button>
          )}
          <Link to="/dashboards"><Button variant="ghost" size="sm">Dashboards</Button></Link>
          <Link to="/"><Button variant="ghost" size="sm">Dashboard</Button></Link>
        </div>
      </header>

      <main className="p-6">
        {save.error && (
          <p className="mb-4 text-sm text-red-500">
            {save.error instanceof Error ? save.error.message : "Save failed"}
          </p>
        )}
        {charts.length === 0 ? (
          <p className="text-sm opacity-70">
            No charts yet. Add one by hand or build one with AI.
          </p>
        ) : (
          <div className="grid gap-3 lg:grid-cols-2">
            {charts.map((chart, index) => (
              <div key={`${chart.title}-${index}`} className="space-y-1">
                <div className="flex justify-end gap-1">
                  <Button variant="ghost" size="sm" aria-label={`Move up ${chart.title}`} disabled={index === 0 || save.isPending} onClick={() => move(index, -1)}>
                    ↑<span className="sr-only"> move up</span>
                  </Button>
                  <Button variant="ghost" size="sm" aria-label={`Move down ${chart.title}`} disabled={index === charts.length - 1 || save.isPending} onClick={() => move(index, 1)}>
                    ↓<span className="sr-only"> move down</span>
                  </Button>
                  <Button variant="ghost" size="sm" disabled={save.isPending} onClick={() => setEditIndex(index)}>
                    Edit
                  </Button>
                  <Button variant="ghost" size="sm" disabled={save.isPending} onClick={() => removeChart(index)}>
                    Remove
                  </Button>
                </div>
                <ChartCard
                  title={chart.title}
                  spec={chart.spec}
                  onOpen={() => openDetail(index)}
                />
              </div>
            ))}
          </div>
        )}
      </main>

      <Dialog open={formOpen || editIndex !== null} onOpenChange={(open) => {
        if (!open) {
          setFormOpen(false)
          setEditIndex(null)
        }
      }}>
        <DialogContent className="sm:max-w-lg">
          <DialogHeader>
            <DialogTitle>{editIndex !== null ? "Edit chart" : "Add chart"}</DialogTitle>
          </DialogHeader>
          <ChartForm
            key={editIndex ?? "new"}
            initial={editIndex !== null ? charts[editIndex] : undefined}
            onSubmit={(chart) =>
              editIndex !== null ? editChart(editIndex, chart) : addChart(chart)
            }
            onCancel={() => {
              setFormOpen(false)
              setEditIndex(null)
            }}
          />
        </DialogContent>
      </Dialog>

      {buildOpen && (
        <BuildChartDialog
          onClose={() => setBuildOpen(false)}
          onAdd={(chart) => {
            save.mutate([...charts, chart])
            setBuildOpen(false)
          }}
        />
      )}

      {detailChart ? (
        <DetailDialog
          open
          title={detailChart.title}
          spec={{ ...detailChart.spec, ...readRange(searchParams, detailChart.spec) }}
          onRangeChange={setDetailRange}
          onClose={closeDetail}
        />
      ) : null}
    </div>
  )
}
