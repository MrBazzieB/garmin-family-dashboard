import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { useState } from "react"
import { Link, Navigate, useNavigate } from "react-router"
import { AppHeader } from "@/components/AppHeader"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Skeleton } from "@/components/ui/skeleton"
import {
  ApiError,
  createDashboard,
  deleteDashboard,
  fetchDashboards,
} from "@/lib/api"
import { cn } from "@/lib/utils"
import { panelClass } from "@/components/Panel"

export default function Dashboards() {
  const queryClient = useQueryClient()
  const navigate = useNavigate()
  const [name, setName] = useState("")
  const list = useQuery({ queryKey: ["dashboards"], queryFn: fetchDashboards })

  const create = useMutation({
    mutationFn: (dashboardName: string) => createDashboard(dashboardName),
    onSuccess: (dashboard) => {
      queryClient.invalidateQueries({ queryKey: ["dashboards"] })
      navigate(`/dashboards/${dashboard.id}`)
    },
  })

  const remove = useMutation({
    mutationFn: (id: number) => deleteDashboard(id),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["dashboards"] }),
  })

  if (list.error instanceof ApiError && list.error.status === 401) {
    return <Navigate to="/login" replace />
  }

  const dashboards = list.data?.dashboards ?? []

  if (list.error) {
    return (
      <div className="mx-auto max-w-2xl p-4 sm:p-6">
        <p className="text-sm text-[var(--color-ink-muted)]">Something went wrong loading your dashboards.</p>
      </div>
    )
  }

  return (
    <div className="min-h-screen">
      <AppHeader title="Saved dashboards" />
      <div className="mx-auto max-w-2xl p-4 sm:p-6">

      <form
        className="mb-6 flex gap-2"
        onSubmit={(e) => {
          e.preventDefault()
          if (name.trim() && !create.isPending) create.mutate(name.trim())
        }}
      >
        <Input
          value={name}
          maxLength={80}
          onChange={(e) => setName(e.target.value)}
          placeholder="Dashboard name"
        />
        <Button type="submit" disabled={create.isPending || !name.trim()}>
          Create
        </Button>
      </form>
      {create.error && (
        <p className="mb-4 text-sm text-[var(--color-danger)]">
          {create.error instanceof Error ? create.error.message : "Create failed"}
        </p>
      )}

      {list.isLoading ? (
        <ul className="space-y-2">
          {[0, 1, 2].map((i) => (
            <li key={i} className={cn(panelClass, "flex items-center justify-between p-3")}>
              <Skeleton className="h-4 w-1/2" />
            </li>
          ))}
        </ul>
      ) : dashboards.length === 0 ? (
        <p className="text-sm opacity-70">
          No saved dashboards yet. Create one above, then add charts by hand or
          build them with AI.
        </p>
      ) : (
        <ul className="space-y-2">
          {dashboards.map((d) => (
            <li
              key={d.id}
              className={cn(panelClass, "flex items-center justify-between p-3 transition-colors hover:bg-[var(--color-plane)]")}
            >
              <Link to={`/dashboards/${d.id}`} className="flex-1">
                <span className="text-sm font-semibold">{d.name}</span>
                <span className="ml-2 text-xs opacity-70">
                  {d.chart_count} chart{d.chart_count === 1 ? "" : "s"}
                </span>
              </Link>
              <Button
                variant="ghost"
                size="sm"
                onClick={() => {
                  if (window.confirm(`Delete "${d.name}"?`)) remove.mutate(d.id)
                }}
              >
                Delete
              </Button>
            </li>
          ))}
        </ul>
      )}
      </div>
    </div>
  )
}
