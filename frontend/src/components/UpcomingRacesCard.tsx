import type { RaceEvent } from "@/lib/api"
import { Panel } from "@/components/Panel"
import { fromISODate, toISODate } from "@/lib/dates"

function daysUntil(dateStr: string): number {
  // Local midnight to local midnight; never new Date("YYYY-MM-DD"), which
  // routes through UTC and shifts the day west of it.
  const today = fromISODate(toISODate(new Date()))
  return Math.round((fromISODate(dateStr).getTime() - today.getTime()) / 86_400_000)
}

function countdownLabel(days: number): string {
  if (days < 0) return "past"
  if (days === 0) return "today"
  if (days === 1) return "tomorrow"
  return `in ${days} days`
}

function targetLabel(value: number | null, unit: string | null): string | null {
  if (value == null) return null
  if (unit === "kilometer") return `${value} km`
  if (unit === "mile") return `${value} mi`
  return unit ? `${value} ${unit}` : `${value}`
}

export function UpcomingRacesCard({ races }: { races: RaceEvent[] }) {
  if (races.length === 0) return null
  return (
    <Panel>
      <p className="text-[11px] font-medium tracking-wider uppercase text-[var(--color-ink-muted)]">
        Upcoming races
      </p>
      <ul className="mt-2 space-y-2">
        {races.map((race) => {
          const details = [race.date, race.location, targetLabel(race.target_value, race.target_unit)]
            .filter(Boolean)
            .join(" · ")
          return (
            <li key={race.event_id} className="text-sm">
              <div className="flex items-baseline justify-between">
                <span className="truncate">{race.name}</span>
                <span className="ml-2 shrink-0 tabular-nums text-[var(--color-ink-secondary)]">
                  {countdownLabel(daysUntil(race.date))}
                </span>
              </div>
              <p className="text-xs text-[var(--color-ink-muted)]">{details}</p>
            </li>
          )
        })}
      </ul>
    </Panel>
  )
}
