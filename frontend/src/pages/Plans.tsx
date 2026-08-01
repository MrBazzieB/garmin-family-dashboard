import { useQuery } from "@tanstack/react-query"
import { Link, Navigate } from "react-router"
import { AppHeader } from "@/components/AppHeader"
import { Skeleton } from "@/components/ui/skeleton"
import { ApiError, fetchPlans, type PlanListItem } from "@/lib/api"
import { cn } from "@/lib/utils"
import { panelClass } from "@/components/Panel"

function formatValue(value: number, unit: string): string {
  const rounded = Number.isInteger(value)
    ? value.toLocaleString()
    : value.toLocaleString(undefined, { maximumFractionDigits: 1 })
  return unit ? `${rounded} ${unit}` : rounded
}

const STATE_LABEL: Record<PlanListItem["state"], string> = {
  proposed: "proposed",
  active: "active",
  completed: "completed",
  abandoned: "abandoned",
}

export default function Plans() {
  const list = useQuery({ queryKey: ["plans"], queryFn: fetchPlans })

  if (list.error instanceof ApiError && list.error.status === 401) {
    return <Navigate to="/login" replace />
  }
  if (list.error) {
    return (
      <div className="mx-auto max-w-2xl p-4 sm:p-6">
        <p className="text-sm text-[var(--color-ink-muted)]">
          Something went wrong loading your plans.
        </p>
      </div>
    )
  }

  const plans = list.data?.plans ?? []

  return (
    <div className="min-h-screen">
      <AppHeader title="Training plans" />
      <div className="mx-auto max-w-2xl p-4 sm:p-6">
        {list.isLoading ? (
          <ul className="space-y-2">
            {[0, 1, 2].map((i) => (
              <li key={i} className={cn(panelClass, "p-3")}>
                <Skeleton className="mb-2 h-4 w-1/3" />
                <Skeleton className="h-3 w-2/3" />
              </li>
            ))}
          </ul>
        ) : plans.length === 0 ? (
          <p className="text-sm opacity-70">
            No training plans yet. Ask the coach for a training plan in the
            chat — describe your objective, refine the proposal, then accept
            it here.
          </p>
        ) : (
          <ul className="space-y-2">
            {plans.map((p) => (
              <li
                key={p.id}
                className={cn(panelClass, "p-3 transition-colors hover:bg-[var(--color-plane)]")}
              >
                <Link to={`/plans/${p.id}`} className="block">
                  <span className="text-sm font-semibold">{p.name}</span>
                  <span className="ml-2 text-xs opacity-70">{STATE_LABEL[p.state]}</span>
                  <p className="mt-1 text-xs text-[var(--color-ink-secondary)]">
                    {p.start_date} – {p.end_date}
                    {p.current_week != null
                      ? ` · week ${p.current_week} of ${p.weeks}`
                      : ` · ${p.weeks} weeks`}
                    {" · "}goal: {p.goal.label}{" "}
                    {p.goal.comparison === "at_least" ? "≥" : "≤"}{" "}
                    {formatValue(p.goal.target, p.goal.unit ?? "")} per {p.goal.period}
                  </p>
                </Link>
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  )
}
