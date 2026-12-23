import { useState } from "react"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import type { ChallengeSpec, Family } from "@/lib/api"
import { toISODate } from "@/lib/dates"

const SELECT_CLASS = "h-8 w-full rounded-lg border border-input bg-transparent px-2 text-sm"

function inDays(days: number): string {
  const date = new Date()
  date.setDate(date.getDate() + days)
  return toISODate(date)
}

export function ChallengeForm({
  metrics,
  pending,
  error,
  onSubmit,
  onCancel,
}: {
  metrics: Family["challenge_metrics"]
  pending: boolean
  error: string | null
  onSubmit: (spec: ChallengeSpec) => void
  onCancel: () => void
}) {
  const [name, setName] = useState("")
  const [metric, setMetric] = useState(metrics[0]?.name ?? "steps")
  const [mode, setMode] = useState<ChallengeSpec["mode"]>("race")
  const [target, setTarget] = useState("")
  const [start, setStart] = useState(inDays(0))
  const [end, setEnd] = useState(inDays(6))
  const unit = metrics.find((m) => m.name === metric)?.unit ?? ""

  function submit(event: React.FormEvent) {
    event.preventDefault()
    onSubmit({
      name,
      metric,
      mode,
      target: mode === "together" ? Number(target) : null,
      start_date: start,
      end_date: end,
    })
  }

  return (
    <form onSubmit={submit} className="space-y-3">
      <div className="space-y-1">
        <Label htmlFor="challenge-name">Name</Label>
        <Input id="challenge-name" value={name} maxLength={60} required placeholder="Holiday steps" onChange={(e) => setName(e.target.value)} />
      </div>
      <div className="grid grid-cols-2 gap-3">
        <div className="space-y-1">
          <Label htmlFor="challenge-metric">Counting</Label>
          <select id="challenge-metric" className={SELECT_CLASS} value={metric} onChange={(e) => setMetric(e.target.value)}>
            {metrics.map((m) => (
              <option key={m.name} value={m.name}>
                {m.label}
              </option>
            ))}
          </select>
        </div>
        <div className="space-y-1">
          <Label htmlFor="challenge-mode">How it works</Label>
          <select
            id="challenge-mode"
            className={SELECT_CLASS}
            value={mode}
            onChange={(e) => setMode(e.target.value as ChallengeSpec["mode"])}
          >
            <option value="race">Highest total wins</option>
            <option value="together">Reach a target together</option>
          </select>
        </div>
      </div>
      {mode === "together" ? (
        <div className="space-y-1">
          <Label htmlFor="challenge-target">Target ({unit})</Label>
          <Input id="challenge-target" type="number" min="0" step="any" required value={target} onChange={(e) => setTarget(e.target.value)} />
        </div>
      ) : null}
      <div className="grid grid-cols-2 gap-3">
        <div className="space-y-1">
          <Label htmlFor="challenge-start">First day</Label>
          <Input id="challenge-start" type="date" required value={start} onChange={(e) => setStart(e.target.value)} />
        </div>
        <div className="space-y-1">
          <Label htmlFor="challenge-end">Last day</Label>
          <Input id="challenge-end" type="date" required min={start} value={end} onChange={(e) => setEnd(e.target.value)} />
        </div>
      </div>
      <p className="text-xs text-[var(--color-ink-secondary)]">
        Everyone who joins shares this one total for these dates, whatever else they share.
      </p>
      {error ? (
        <p role="alert" className="text-sm text-[var(--color-danger)]">
          {error}
        </p>
      ) : null}
      <div className="flex justify-end gap-2">
        <Button type="button" variant="ghost" onClick={onCancel}>
          Cancel
        </Button>
        <Button type="submit" disabled={pending}>
          Start challenge
        </Button>
      </div>
    </form>
  )
}
