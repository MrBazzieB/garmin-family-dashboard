import { fromISODate, isISODate } from "@/lib/dates"
import type { Summary } from "@/lib/api"

// Garmin's readiness feedback arrives as SCREAMING_SNAKE constants.
function humanise(value: string | null): string | null {
  if (!value) return null
  return value
    .toLowerCase()
    .split("_")
    .join(" ")
    .replace(/^./, (c) => c.toUpperCase())
}

function measuredLabel(iso: string | null): string | null {
  // fromISODate parses as a local calendar day; new Date(iso) would shift the
  // day west of UTC. isISODate rejects the malformed values it would accept.
  if (!isISODate(iso)) return null
  const day = fromISODate(iso)
  return `measured ${day.getDate()} ${day.toLocaleString("en", { month: "short" })}`
}

export function Vo2MaxTile({ summary }: { summary: Summary }) {
  const measured = measuredLabel(summary.vo2_max_measured_on)
  // typeof, not === null: a test or a stale API response can hand us undefined,
  // and calling toFixed on it would blank the whole dashboard.
  const hasValue = typeof summary.vo2_max === "number"
  return (
    <div className="rounded-lg border border-[var(--color-hairline)] bg-[var(--color-surface)] p-4">
      <p className="text-[10px] uppercase tracking-wide text-[var(--color-ink-muted)]">
        VO2 max
      </p>
      {!hasValue ? (
        <>
          <p className="mt-1 text-sm font-medium">No VO2 max yet</p>
          <p className="mt-1 text-[11px] text-[var(--color-ink-secondary)]">
            Garmin needs an outdoor run or ride with heart rate.
          </p>
        </>
      ) : (
        <>
          <p className="mt-1 text-2xl font-semibold">
            {/* One decimal: the rounded value Garmin also returns hides most
                real movement in a metric that changes by tenths. */}
            {summary.vo2_max!.toFixed(1)}
            <span className="ml-1 text-sm font-normal text-[var(--color-ink-secondary)]">
              ml/kg/min
            </span>
          </p>
          {measured ? (
            <p className="mt-1 text-[11px] text-[var(--color-ink-secondary)]">{measured}</p>
          ) : null}
        </>
      )}
      {summary.hrv_status ? (
        <p className="mt-2 text-[11px] text-[var(--color-ink-secondary)]">
          HRV {humanise(summary.hrv_status)}
        </p>
      ) : null}
    </div>
  )
}
