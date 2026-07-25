export function StatTile({
  label,
  value,
  unit,
  deltaPct,
}: {
  label: string
  value: number | null
  unit?: string
  deltaPct?: number | null
}) {
  const display = value === null || value === undefined ? "—" : value.toLocaleString()
  const up = (deltaPct ?? 0) > 0
  return (
    <div className="rounded-lg border border-[var(--color-hairline)] bg-[var(--color-surface)] p-4">
      <p className="text-[10px] uppercase tracking-wide text-[var(--color-ink-muted)]">{label}</p>
      <p className="mt-1 text-2xl font-semibold">
        {display}
        {unit && value !== null ? (
          <span className="ml-1 text-sm font-normal text-[var(--color-ink-secondary)]">{unit}</span>
        ) : null}
      </p>
      {deltaPct !== null && deltaPct !== undefined ? (
        <p
          aria-label={`${Math.abs(deltaPct)}% ${up ? "increase" : "decrease"} versus last week`}
          className="mt-1 text-[11px] text-[var(--color-ink-secondary)]"
        >
          {up ? "▲" : "▼"} {Math.abs(deltaPct)}% vs last week
        </p>
      ) : null}
    </div>
  )
}
