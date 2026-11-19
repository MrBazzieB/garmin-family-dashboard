import { useQuery } from "@tanstack/react-query"
import type { ReactNode } from "react"
import { Link } from "react-router"
import { AppHeader } from "@/components/AppHeader"
import { Skeleton } from "@/components/ui/skeleton"
import { fetchPlans, type PlanListItem } from "@/lib/api"
import { describeGoal } from "@/lib/goalFormat"
import { QueryState } from "@/lib/queryState"
import { cn } from "@/lib/utils"
import { panelClass } from "@/components/Panel"

const STATE_LABEL: Record<PlanListItem["state"], string> = {
  proposed: "proposed",
  active: "active",
  completed: "completed",
  abandoned: "abandoned",
}

export default function Plans() {
  const list = useQuery({ queryKey: ["plans"], queryFn: fetchPlans })

  const page = (content: ReactNode) => (
    <div className="min-h-screen">
      <AppHeader title="Training plans" />
      <div className="mx-auto max-w-2xl p-4 sm:p-6">{content}</div>
    </div>
  )

  return (
    <QueryState
      query={list}
      loading={page(
        <ul className="space-y-2">
          {[0, 1, 2].map((i) => (
            <li key={i} className={cn(panelClass, "p-3")}>
              <Skeleton className="mb-2 h-4 w-1/3" />
              <Skeleton className="h-3 w-2/3" />
            </li>
          ))}
        </ul>,
      )}
      error={
        <div className="mx-auto max-w-2xl p-4 sm:p-6">
          <p className="text-sm text-[var(--color-ink-muted)]">
            Something went wrong loading your plans.
          </p>
        </div>
      }
    >
      {({ plans }) =>
        page(
          plans.length === 0 ? (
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
                      {" · "}goal: {describeGoal(p.goal)}
                    </p>
                  </Link>
                </li>
              ))}
            </ul>
          ),
        )
      }
    </QueryState>
  )
}
