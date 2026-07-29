import type { ZoneRow } from "@/lib/api"

function zoneTime(seconds: number) {
  const minutes = Math.round(seconds / 60)
  if (minutes < 60) return `${minutes}m`
  return `${Math.floor(minutes / 60)}h ${minutes % 60}m`
}

// Time-in-zone is a magnitude comparison, so one hue carries all bars and
// the row label carries identity — no legend, per the dataviz rules.
export function ZoneBars({
  title,
  zones,
  color,
}: {
  title: string
  zones: ZoneRow[]
  color: string
}) {
  const max = Math.max(...zones.map((z) => z.secs_in_zone ?? 0), 0)
  if (zones.length === 0 || max === 0) return null
  return (
    <section>
      <p className="mb-2 text-xs font-semibold">{title}</p>
      <div className="space-y-1.5">
        {zones.map((zone) => {
          const secs = zone.secs_in_zone ?? 0
          return (
            <div key={zone.zone_number} className="flex items-center gap-2 text-xs">
              <span className="w-12 shrink-0 text-[var(--color-ink-secondary)]">
                Zone {zone.zone_number}
              </span>
              <div className="h-4 flex-1 rounded-sm bg-[var(--color-hairline)]/40">
                <div
                  data-zone-bar
                  className="h-full rounded-sm"
                  style={{ width: `${(secs / max) * 100}%`, background: color }}
                />
              </div>
              <span className="w-14 shrink-0 text-right tabular-nums text-[var(--color-ink-muted)]">
                {zoneTime(secs)}
              </span>
            </div>
          )
        })}
      </div>
    </section>
  )
}
