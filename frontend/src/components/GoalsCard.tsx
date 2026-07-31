import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { useState } from "react"
import { Link } from "react-router"
import { Button } from "@/components/ui/button"
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import {
  acceptPlan,
  archiveGoal,
  createGoal,
  deletePlan,
  fetchCatalog,
  fetchGoals,
  fetchPlans,
  updateGoal,
  type Goal,
  type GoalPayload,
  type PlanListItem,
} from "@/lib/api"

const PERIOD_LABEL: Record<Goal["period"], string> = {
  day: "today",
  week: "this week",
  month: "this month",
  custom: "custom range",
}

function windowLabel(goal: Goal): string {
  if (goal.period === "custom" && goal.start_date && goal.end_date) {
    return `${goal.start_date} – ${goal.end_date}`
  }
  return PERIOD_LABEL[goal.period]
}

function formatValue(value: number, unit: string): string {
  const rounded = Number.isInteger(value) ? value.toLocaleString() : value.toLocaleString(undefined, { maximumFractionDigits: 1 })
  return unit ? `${rounded} ${unit}` : rounded
}

function GoalMeter({ goal }: { goal: Goal }) {
  const pct = goal.progress_pct ?? 0
  // Fill carries state; the track is a lighter step of the same color so the
  // whole bar reads as one meter (dataviz meter spec). Text stays in ink.
  const over = goal.comparison === "at_most" && !goal.achieved
  const fill = goal.achieved
    ? "var(--color-good)"
    : over
      ? "var(--color-series-3)"
      : "var(--color-series-1)"
  return (
    <div
      role="progressbar"
      aria-valuenow={pct}
      aria-valuemin={0}
      aria-valuemax={100}
      className="h-1.5 w-full rounded-full"
      style={{ background: `color-mix(in srgb, ${fill} 22%, transparent)` }}
    >
      <div
        className="h-full rounded-full"
        style={{ width: `${Math.min(pct, 100)}%`, background: fill }}
      />
    </div>
  )
}

function PlanProposal({ plan }: { plan: PlanListItem }) {
  const queryClient = useQueryClient()
  const invalidate = () => {
    queryClient.invalidateQueries({ queryKey: ["plans"] })
    queryClient.invalidateQueries({ queryKey: ["goals"] })
  }
  const accept = useMutation({ mutationFn: () => acceptPlan(plan.id), onSuccess: invalidate })
  const discard = useMutation({ mutationFn: () => deletePlan(plan.id), onSuccess: invalidate })
  const g = plan.goal
  return (
    <div className="rounded-lg border border-[var(--color-series-1)]/40 p-3 space-y-1">
      <p className="text-sm">
        <span className="font-semibold">{plan.name}</span>
        <span className="ml-2 text-[11px] text-[var(--color-ink-muted)]">
          proposed plan · {plan.weeks} weeks
        </span>
      </p>
      <p className="text-xs text-[var(--color-ink-secondary)]">
        {plan.start_date} – {plan.end_date} · goal: {g.label}{" "}
        {g.comparison === "at_least" ? "≥" : "≤"} {formatValue(g.target, g.unit)} per {g.period}
      </p>
      <div className="flex items-center gap-2">
        <Button size="sm" onClick={() => accept.mutate()} disabled={accept.isPending}>
          Accept
        </Button>
        <Button size="sm" variant="ghost" onClick={() => discard.mutate()} disabled={discard.isPending}>
          Discard
        </Button>
        <Link to={`/plans/${plan.id}`} className="text-[11px] underline text-[var(--color-ink-muted)]">
          Details
        </Link>
      </div>
      <p className="text-[11px] text-[var(--color-ink-muted)]">
        Want changes? Refine it in the coach chat before accepting.
      </p>
    </div>
  )
}

function GoalRow({
  goal,
  onEdit,
  planId,
}: {
  goal: Goal
  onEdit: (goal: Goal) => void
  planId?: number
}) {
  const queryClient = useQueryClient()
  const invalidate = () => queryClient.invalidateQueries({ queryKey: ["goals"] })
  const accept = useMutation({
    mutationFn: () => updateGoal(goal.id, { state: "active" }),
    onSuccess: invalidate,
  })
  const archive = useMutation({ mutationFn: () => archiveGoal(goal.id), onSuccess: invalidate })

  const targetText = `${goal.comparison === "at_least" ? "≥" : "≤"} ${formatValue(goal.target, goal.unit)} · ${windowLabel(goal)}`

  if (goal.state === "proposed") {
    return (
      <li className="space-y-1">
        <div className="flex items-baseline justify-between text-sm">
          <span>
            {goal.label}
            <span className="ml-2 text-[11px] text-[var(--color-ink-muted)]">
              proposed by coach
            </span>
          </span>
          <span className="ml-2 shrink-0 text-[var(--color-ink-secondary)]">{targetText}</span>
        </div>
        <div className="flex gap-2">
          <Button size="sm" onClick={() => accept.mutate()}>
            Accept
          </Button>
          <Button size="sm" variant="ghost" onClick={() => archive.mutate()}>
            Discard
          </Button>
        </div>
      </li>
    )
  }

  const status =
    goal.progress_pct == null
      ? "no data yet"
      : goal.comparison === "at_most"
        ? goal.achieved
          ? "on track"
          : "over"
        : `${Math.round(goal.progress_pct)}%`

  return (
    <li className="space-y-1">
      <div className="flex items-baseline justify-between gap-2 text-sm">
        <span className="truncate">{goal.label}</span>
        <span className="flex shrink-0 items-baseline gap-2 tabular-nums text-[var(--color-ink-secondary)]">
          <span>
            {goal.current_value != null ? `${formatValue(goal.current_value, "")} / ` : ""}
            {targetText}
          </span>
          <span className="text-[11px] text-[var(--color-ink-muted)]">{status}</span>
          <button
            className="text-[11px] underline text-[var(--color-ink-muted)]"
            onClick={() => onEdit(goal)}
          >
            Edit
          </button>
          <button
            className="text-[11px] underline text-[var(--color-ink-muted)]"
            onClick={() => archive.mutate()}
          >
            Archive
          </button>
          {planId != null ? (
            <Link to={`/plans/${planId}`} className="text-[11px] underline text-[var(--color-ink-muted)]">
              View plan →
            </Link>
          ) : null}
        </span>
      </div>
      {goal.progress_pct != null ? <GoalMeter goal={goal} /> : null}
    </li>
  )
}

const SELECT_CLASS =
  "h-8 w-full rounded-lg border border-input bg-transparent px-2.5 py-1 text-sm outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50"

function GoalForm({
  editing,
  onClose,
}: {
  editing: Goal | null
  onClose: () => void
}) {
  const queryClient = useQueryClient()
  const catalog = useQuery({ queryKey: ["catalog"], queryFn: fetchCatalog })
  const [metric, setMetric] = useState(editing?.metric ?? "steps")
  const [target, setTarget] = useState(editing ? String(editing.target) : "")
  const [comparison, setComparison] = useState<GoalPayload["comparison"]>(
    editing?.comparison ?? "at_least",
  )
  const [period, setPeriod] = useState<GoalPayload["period"]>(editing?.period ?? "week")
  const [startDate, setStartDate] = useState(editing?.start_date ?? "")
  const [endDate, setEndDate] = useState(editing?.end_date ?? "")
  const [error, setError] = useState<string | null>(null)

  const save = useMutation({
    mutationFn: (payload: GoalPayload) =>
      editing ? updateGoal(editing.id, payload) : createGoal(payload),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["goals"] })
      onClose()
    },
    onError: (err: Error) => setError(err.message),
  })

  function submit(event: React.FormEvent) {
    event.preventDefault()
    const parsed = Number(target)
    if (!Number.isFinite(parsed) || parsed <= 0) {
      setError("Target must be a number greater than 0")
      return
    }
    const payload: GoalPayload = { metric, target: parsed, comparison, period }
    if (period === "custom") {
      if (!startDate || !endDate) {
        setError("A custom period needs both dates")
        return
      }
      payload.start_date = startDate
      payload.end_date = endDate
    }
    save.mutate(payload)
  }

  return (
    <form className="space-y-3" onSubmit={submit}>
      <div className="space-y-1">
        <Label htmlFor="goal-metric">Metric</Label>
        <select
          id="goal-metric"
          className={SELECT_CLASS}
          value={metric}
          onChange={(e) => setMetric(e.target.value)}
        >
          {(catalog.data?.metrics ?? []).map((m) => (
            <option key={m.name} value={m.name}>
              {m.label}
              {m.unit ? ` (${m.unit})` : ""}
            </option>
          ))}
        </select>
      </div>
      <div className="grid grid-cols-2 gap-3">
        <div className="space-y-1">
          <Label htmlFor="goal-target">Target</Label>
          <Input
            id="goal-target"
            type="number"
            step="any"
            min="0"
            value={target}
            onChange={(e) => setTarget(e.target.value)}
            required
          />
        </div>
        <div className="space-y-1">
          <Label htmlFor="goal-comparison">Direction</Label>
          <select
            id="goal-comparison"
            className={SELECT_CLASS}
            value={comparison}
            onChange={(e) => setComparison(e.target.value as GoalPayload["comparison"])}
          >
            <option value="at_least">At least</option>
            <option value="at_most">At most</option>
          </select>
        </div>
      </div>
      <div className="space-y-1">
        <Label htmlFor="goal-period">Period</Label>
        <select
          id="goal-period"
          className={SELECT_CLASS}
          value={period}
          onChange={(e) => setPeriod(e.target.value as GoalPayload["period"])}
        >
          <option value="day">Today</option>
          <option value="week">This week</option>
          <option value="month">This month</option>
          <option value="custom">Custom range</option>
        </select>
      </div>
      {period === "custom" ? (
        <div className="grid grid-cols-2 gap-3">
          <div className="space-y-1">
            <Label htmlFor="goal-start">Start</Label>
            <Input
              id="goal-start"
              type="date"
              value={startDate}
              onChange={(e) => setStartDate(e.target.value)}
              required
            />
          </div>
          <div className="space-y-1">
            <Label htmlFor="goal-end">End</Label>
            <Input
              id="goal-end"
              type="date"
              value={endDate}
              onChange={(e) => setEndDate(e.target.value)}
              required
            />
          </div>
        </div>
      ) : null}
      {error ? <p className="text-sm text-destructive">{error}</p> : null}
      <div className="flex justify-end gap-2">
        <Button type="button" variant="ghost" size="sm" onClick={onClose}>
          Cancel
        </Button>
        <Button type="submit" size="sm" disabled={save.isPending}>
          Save
        </Button>
      </div>
    </form>
  )
}

export function GoalsCard() {
  const goals = useQuery({ queryKey: ["goals"], queryFn: fetchGoals })
  const plans = useQuery({ queryKey: ["plans"], queryFn: fetchPlans })
  const [formOpen, setFormOpen] = useState(false)
  const [editing, setEditing] = useState<Goal | null>(null)

  function openCreate() {
    setEditing(null)
    setFormOpen(true)
  }

  function openEdit(goal: Goal) {
    setEditing(goal)
    setFormOpen(true)
  }

  const planList = plans.data?.plans ?? []
  const pendingPlans = planList.filter((p) => p.state === "proposed")
  const pendingGoalIds = new Set(pendingPlans.map((p) => p.goal_id))
  const planByGoal = new Map(
    planList.filter((p) => p.state !== "proposed").map((p) => [p.goal_id, p.id]),
  )

  const list = (goals.data?.goals ?? []).filter(
    (g) => !(g.state === "proposed" && pendingGoalIds.has(g.id)),
  )

  return (
    <div className="rounded-lg border border-[var(--color-hairline)] bg-[var(--color-surface)] p-4">
      <div className="flex items-center justify-between">
        <p className="text-[10px] uppercase tracking-wide text-[var(--color-ink-muted)]">
          Goals
        </p>
        <Button variant="ghost" size="sm" onClick={openCreate}>
          New goal
        </Button>
      </div>
      {pendingPlans.length > 0 && (
        <div className="mt-2 space-y-2">
          {pendingPlans.map((plan) => (
            <PlanProposal key={plan.id} plan={plan} />
          ))}
        </div>
      )}
      {list.length === 0 && pendingPlans.length === 0 ? (
        <p className="mt-2 text-sm text-[var(--color-ink-muted)]">
          No goals yet — set one to track progress.
        </p>
      ) : list.length > 0 ? (
        <ul className="mt-2 space-y-3">
          {list.map((goal) => (
            <GoalRow key={goal.id} goal={goal} onEdit={openEdit} planId={planByGoal.get(goal.id)} />
          ))}
        </ul>
      ) : null}
      <Dialog open={formOpen} onOpenChange={(open) => !open && setFormOpen(false)}>
        <DialogContent className="sm:max-w-md">
          <DialogHeader>
            <DialogTitle>{editing ? "Edit goal" : "New goal"}</DialogTitle>
          </DialogHeader>
          {formOpen ? <GoalForm editing={editing} onClose={() => setFormOpen(false)} /> : null}
        </DialogContent>
      </Dialog>
    </div>
  )
}
