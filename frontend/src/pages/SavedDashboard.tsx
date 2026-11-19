import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { useState } from "react"
import { Link, useParams } from "react-router"
import { AppHeader } from "@/components/AppHeader"
import { ChartCard } from "@/components/ChartCard"
import { ChartForm } from "@/components/ChartForm"
import { Button } from "@/components/ui/button"
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
import {
  fetchCoachSettings,
  fetchDashboard,
  updateDashboard,
  type Dashboard,
  type DashboardChart,
} from "@/lib/api"
import { useDrillDown } from "@/lib/drillDown"
import { QueryState } from "@/lib/queryState"
import { BuildChartDialog } from "@/components/BuildChartDialog"

export default function SavedDashboard() {
  const { id = "" } = useParams()
  const dashboard = useQuery({
    queryKey: ["dashboard", id],
    queryFn: () => fetchDashboard(id),
  })
  // Fetched alongside the dashboard rather than after it, to avoid a waterfall.
  const coachSettings = useQuery({
    queryKey: ["coachSettings"],
    queryFn: fetchCoachSettings,
  })
  return (
    <QueryState
      query={dashboard}
      notFound={
        <div className="mx-auto max-w-2xl p-4 sm:p-6">
          <p>
            Dashboard not found.{" "}
            <Link to="/dashboards" className="underline">Back to dashboards</Link>.
          </p>
        </div>
      }
      error={
        <div className="mx-auto max-w-2xl p-4 sm:p-6">
          <p className="text-sm text-[var(--color-ink-muted)]">Something went wrong loading this dashboard.</p>
          <Link to="/dashboards" className="text-sm underline">Back to dashboards</Link>
        </div>
      }
    >
      {(data) => (
        <SavedDashboardView
          id={id}
          dashboard={data}
          coachConfigured={coachSettings.data?.configured === true}
        />
      )}
    </QueryState>
  )
}

// `id` is the route param, which keys the ["dashboard", id] query.
function SavedDashboardView({
  id,
  dashboard,
  coachConfigured,
}: {
  id: string
  dashboard: Dashboard
  coachConfigured: boolean
}) {
  const queryClient = useQueryClient()
  const [formOpen, setFormOpen] = useState(false)
  const [buildOpen, setBuildOpen] = useState(false)
  const [editIndex, setEditIndex] = useState<number | null>(null)

  const save = useMutation({
    mutationFn: (charts: DashboardChart[]) =>
      updateDashboard(dashboard.id, { name: dashboard.name, charts }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["dashboard", id] })
      queryClient.invalidateQueries({ queryKey: ["dashboards"] })
    },
  })

  const charts = dashboard.charts
  // Saved dashboards can repeat a metric, so drill-down is keyed by chart
  // *index*, unlike the main dashboard's metric key.
  const drillDown = useDrillDown(charts.map((chart, index) => ({ key: String(index), ...chart })))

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

  const pageActions = (
    <>
      <Button size="sm" onClick={() => setFormOpen(true)}>
        Add chart
      </Button>
      {coachConfigured && (
        <Button size="sm" variant="ghost" onClick={() => setBuildOpen(true)}>
          Build with AI
        </Button>
      )}
    </>
  )

  return (
    <div className="min-h-screen">
      <AppHeader title={dashboard.name} actions={pageActions} />

      <main className="p-4 sm:p-6">
        {save.error && (
          <p className="mb-4 text-sm text-[var(--color-danger)]">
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
                  onOpen={() => drillDown.open(String(index))}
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

      {drillDown.dialog}
    </div>
  )
}
