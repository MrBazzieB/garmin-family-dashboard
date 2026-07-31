import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { useState } from "react"
import { Navigate, useNavigate, useParams } from "react-router"
import { AppHeader } from "@/components/AppHeader"
import { Markdown } from "@/components/Markdown"
import { MetricChart } from "@/components/MetricChart"
import { Button } from "@/components/ui/button"
import {
  acceptPlan,
  ApiError,
  deletePlan,
  fetchCoachSettings,
  fetchPlan,
  fetchSeries,
  setPlanState,
  suggestWorkouts,
  type Plan,
  type PlanTarget,
} from "@/lib/api"

function formatValue(value: number, unit: string): string {
  const rounded = Number.isInteger(value)
    ? value.toLocaleString()
    : value.toLocaleString(undefined, { maximumFractionDigits: 1 })
  return unit ? `${rounded} ${unit}` : rounded
}

function TargetCell({ target }: { target: PlanTarget }) {
  // met == null is a distinct "no data yet" state — never render 0% or false-met.
  const status =
    target.met == null ? "no data yet" : target.met ? "met" : "not met"
  const color =
    target.met == null
      ? "var(--color-ink-muted)"
      : target.met
        ? "var(--color-good)"
        : "var(--color-series-3)"
  return (
    <div className="rounded border border-[var(--color-hairline)] px-2 py-1 text-xs">
      <span>
        {target.label} {target.comparison === "at_least" ? "≥" : "≤"}{" "}
        {formatValue(target.target, target.unit)}
      </span>
      <span className="ml-2 tabular-nums text-[var(--color-ink-secondary)]">
        {target.actual != null ? formatValue(target.actual, "") : "—"}
      </span>
      <span className="ml-2" style={{ color }}>
        {status}
      </span>
    </div>
  )
}

export default function PlanDetail() {
  const { id } = useParams<{ id: string }>()
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const [suggestion, setSuggestion] = useState<string | null>(null)
  const plan = useQuery({ queryKey: ["plan", id], queryFn: () => fetchPlan(id!) })
  const coachSettings = useQuery({
    queryKey: ["coachSettings"],
    queryFn: fetchCoachSettings,
  })

  const invalidate = () => {
    queryClient.invalidateQueries({ queryKey: ["plan", id] })
    queryClient.invalidateQueries({ queryKey: ["plans"] })
    queryClient.invalidateQueries({ queryKey: ["goals"] })
  }
  const accept = useMutation({ mutationFn: () => acceptPlan(Number(id)), onSuccess: invalidate })
  const discard = useMutation({
    mutationFn: () => deletePlan(Number(id)),
    onSuccess: () => {
      invalidate()
      navigate("/plans")
    },
  })
  const transition = useMutation({
    mutationFn: (state: "completed" | "abandoned") => setPlanState(Number(id), state),
    onSuccess: invalidate,
  })
  const suggest = useMutation({
    mutationFn: (week: number) => suggestWorkouts(Number(id), week),
    onSuccess: (r) => setSuggestion(r.suggestion),
  })

  if (plan.error instanceof ApiError && plan.error.status === 401) {
    return <Navigate to="/login" replace />
  }
  if (plan.error instanceof ApiError && plan.error.status === 404) {
    return (
      <div className="min-h-screen">
        <AppHeader title="Training plan" />
        <div className="mx-auto max-w-3xl p-6">
          <p className="text-sm text-[var(--color-ink-muted)]">Plan not found.</p>
        </div>
      </div>
    )
  }
  if (plan.error) {
    return (
      <div className="min-h-screen">
        <AppHeader title="Training plan" />
        <div className="mx-auto max-w-3xl p-6">
          <p className="text-sm text-[var(--color-ink-muted)]">
            Something went wrong loading this plan.
          </p>
        </div>
      </div>
    )
  }
  if (!plan.data) return null
  const p: Plan = plan.data
  const coachConfigured = coachSettings.data?.configured === true

  const headerActions =
    p.state === "proposed" ? (
      <>
        <Button size="sm" onClick={() => accept.mutate()} disabled={accept.isPending}>
          Accept
        </Button>
        <Button
          size="sm"
          variant="ghost"
          onClick={() => discard.mutate()}
          disabled={discard.isPending}
        >
          Discard
        </Button>
      </>
    ) : p.state === "active" ? (
      <>
        <Button
          size="sm"
          variant="ghost"
          onClick={() => transition.mutate("completed")}
          disabled={transition.isPending}
        >
          Mark completed
        </Button>
        <Button
          size="sm"
          variant="ghost"
          onClick={() => {
            if (window.confirm(`Abandon "${p.name}"?`)) transition.mutate("abandoned")
          }}
          disabled={transition.isPending}
        >
          Abandon
        </Button>
      </>
    ) : null

  const metrics = [...new Set(p.weeks.flatMap((w) => w.targets.map((t) => t.metric)))]

  return (
    <div className="min-h-screen">
      <AppHeader title="Training plan" actions={headerActions} />
      <div className="mx-auto max-w-3xl space-y-6 p-6">
        <div>
          <h2 className="text-lg font-bold">{p.name}</h2>
          <p className="text-xs text-[var(--color-ink-muted)]">
            {p.state} · {p.start_date} – {p.end_date} · goal: {p.goal.label}{" "}
            {p.goal.comparison === "at_least" ? "≥" : "≤"}{" "}
            {formatValue(p.goal.target, p.goal.unit)} per {p.goal.period}
          </p>
          {p.rationale ? (
            <p className="mt-2 text-sm text-[var(--color-ink-secondary)]">{p.rationale}</p>
          ) : null}
          {p.state === "proposed" ? (
            <p className="mt-2 text-xs text-[var(--color-ink-muted)]">
              Want changes? Refine it in the coach chat before accepting.
            </p>
          ) : null}
        </div>

        <ul className="space-y-2">
          {p.weeks.map((w) => (
            <li
              key={w.week}
              data-current={w.current ? "true" : undefined}
              className={
                "rounded-lg border p-3 " +
                (w.current
                  ? "border-[var(--color-series-1)] bg-[var(--color-surface)]"
                  : "border-[var(--color-hairline)] bg-[var(--color-surface)]")
              }
            >
              <div className="flex items-baseline justify-between">
                <p className="text-sm font-semibold">
                  Week {w.week}
                  {w.current ? (
                    <span className="ml-2 text-[11px] text-[var(--color-series-1)]">
                      current
                    </span>
                  ) : null}
                </p>
                <span className="text-xs text-[var(--color-ink-muted)]">
                  {w.start} – {w.end}
                </span>
              </div>
              {w.targets.length === 0 ? (
                <p className="mt-1 text-xs text-[var(--color-ink-muted)]">
                  Rest week — no targets.
                </p>
              ) : (
                <div className="mt-2 flex flex-wrap gap-2">
                  {w.targets.map((t) => (
                    <TargetCell key={`${t.metric}-${t.comparison}`} target={t} />
                  ))}
                </div>
              )}
              {w.current && p.state === "active" && coachConfigured ? (
                <Button
                  size="sm"
                  variant="ghost"
                  className="mt-2"
                  disabled={suggest.isPending}
                  onClick={() => suggest.mutate(w.week)}
                >
                  {suggest.isPending ? "Asking the coach…" : "Suggest workouts for this week"}
                </Button>
              ) : null}
            </li>
          ))}
        </ul>

        {suggest.error ? (
          <p className="text-sm text-red-500">
            {suggest.error instanceof Error ? suggest.error.message : "Suggestion failed"}
          </p>
        ) : null}
        {suggestion ? (
          <div className="rounded-lg border border-[var(--color-hairline)] bg-[var(--color-surface)] p-4">
            <p className="mb-2 text-[10px] uppercase tracking-wide text-[var(--color-ink-muted)]">
              Suggested workouts
            </p>
            <Markdown>{suggestion}</Markdown>
          </div>
        ) : null}

        <div className="grid gap-4 sm:grid-cols-2">
          {metrics.map((metric) => (
            <HorizonChart key={metric} metric={metric} start={p.start_date} end={p.end_date} />
          ))}
        </div>
      </div>
    </div>
  )
}

function HorizonChart({
  metric,
  start,
  end,
}: {
  metric: string
  start: string
  end: string
}) {
  const spec = { metric, range: "custom" as const, start, end, chart: "line" as const }
  const { data } = useQuery({ queryKey: ["series", spec], queryFn: () => fetchSeries(spec) })
  // Horizon chart is supplementary context — hide when there is no data to show.
  if (!data?.series?.length) return null
  const label = data.series[0].label ?? metric
  return (
    <div className="rounded-lg border border-[var(--color-hairline)] bg-[var(--color-surface)] p-4">
      <p className="mb-2 text-xs font-semibold">{label} over the plan</p>
      <MetricChart series={data.series} chart="line" height={160} />
    </div>
  )
}
