// Local type — not exported. A typo'd key (e.g. "time21K") is a compile error.
type PredictionKey = "time5K" | "time10K" | "timeHalfMarathon" | "timeMarathon"

const DISTANCES: { key: PredictionKey; label: string }[] = [
  { key: "time5K", label: "5K" },
  { key: "time10K", label: "10K" },
  { key: "timeHalfMarathon", label: "Half marathon" },
  { key: "timeMarathon", label: "Marathon" },
]

function formatDuration(seconds: number): string {
  const total = Math.round(seconds)
  const hours = Math.floor(total / 3600)
  const minutes = Math.floor((total % 3600) / 60)
  const secs = total % 60
  const pad = (n: number) => String(n).padStart(2, "0")
  return hours > 0 ? `${hours}:${pad(minutes)}:${pad(secs)}` : `${minutes}:${pad(secs)}`
}

export function RacePredictions({
  predictions,
}: {
  predictions: Record<string, number> | null
}) {
  const rows = DISTANCES.filter(({ key }) => typeof predictions?.[key] === "number")
  if (rows.length === 0) return null
  return (
    <div className="rounded-lg border border-[var(--color-hairline)] bg-[var(--color-surface)] p-4">
      <p className="text-[10px] uppercase tracking-wide text-[var(--color-ink-muted)]">
        Race predictions
      </p>
      <dl className="mt-2 space-y-1">
        {rows.map(({ key, label }) => (
          <div key={key} className="flex items-baseline justify-between text-sm">
            <dt className="text-[var(--color-ink-secondary)]">{label}</dt>
            <dd className="font-medium tabular-nums">
              {formatDuration(predictions![key])}
            </dd>
          </div>
        ))}
      </dl>
    </div>
  )
}
