import type { GearItem } from "@/lib/api"

export function GearCard({ gear }: { gear: GearItem[] }) {
  if (gear.length === 0) return null
  return (
    <div className="rounded-lg border border-[var(--color-hairline)] bg-[var(--color-surface)] p-4">
      <p className="text-[10px] uppercase tracking-wide text-[var(--color-ink-muted)]">
        Gear
      </p>
      <ul className="mt-2 space-y-2">
        {gear.map((item) => (
          <li key={item.gear_uuid} className="flex items-baseline justify-between text-sm">
            <span className="truncate">
              {item.display_name ?? item.gear_type ?? "Unnamed"}
              {item.status === "retired" ? (
                <span className="ml-1 text-[11px] text-[var(--color-ink-muted)]">retired</span>
              ) : null}
            </span>
            <span className="ml-2 shrink-0 tabular-nums text-[var(--color-ink-secondary)]">
              {item.total_distance != null
                ? `${Math.round(item.total_distance / 1000).toLocaleString()} km · ${item.total_activities ?? 0} activities`
                : null}
              {/* --color-series-3 is the amber in both themes' palettes.
                  index.css defines no warning token; do not invent one. */}
              {item.needs_replacement ? (
                <span className="ml-2 font-medium text-[var(--color-series-3)]">
                  Replace
                </span>
              ) : null}
            </span>
          </li>
        ))}
      </ul>
    </div>
  )
}
