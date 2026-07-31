import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { useState } from "react"
import { Link, Navigate, useNavigate } from "react-router"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import {
  ApiError,
  createDashboard,
  deleteDashboard,
  fetchDashboards,
} from "@/lib/api"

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
      <div className="mx-auto max-w-2xl p-6">
        <p className="text-sm text-[var(--color-ink-muted)]">Something went wrong loading your dashboards.</p>
      </div>
    )
  }

  return (
    <div className="mx-auto max-w-2xl p-6">
      <header className="mb-4 flex items-center justify-between">
        <h1 className="text-lg font-bold">Saved dashboards</h1>
        <Link to="/" className="text-sm underline">Dashboard</Link>
      </header>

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
        <p className="mb-4 text-sm text-red-500">
          {create.error instanceof Error ? create.error.message : "Create failed"}
        </p>
      )}

      {list.isLoading ? null : dashboards.length === 0 ? (
        <p className="text-sm opacity-70">
          No saved dashboards yet. Create one above, then add charts by hand or
          build them with AI.
        </p>
      ) : (
        <ul className="space-y-2">
          {dashboards.map((d) => (
            <li
              key={d.id}
              className="flex items-center justify-between rounded-lg border border-[var(--color-hairline)] bg-[var(--color-surface)] p-3"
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
  )
}
