import { useQuery } from "@tanstack/react-query"
import { Link, Navigate, useParams } from "react-router"
import { IntradayChart } from "@/components/IntradayChart"
import { Skeleton } from "@/components/ui/skeleton"
import { ApiError, fetchDay } from "@/lib/api"
import { fromISODate, isISODate, toISODate } from "@/lib/dates"

const SERIES_COLORS: Record<string, string> = {
  heart_rate: "var(--color-series-1)",
  stress: "var(--color-series-2)",
  body_battery: "var(--color-series-3)",
  spo2: "var(--color-series-4)",
  respiration: "var(--color-series-1)",
}

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <p className="text-xs text-[var(--color-ink-muted)]">{label}</p>
      <p className="text-lg font-semibold tabular-nums">{value}</p>
    </div>
  )
}

function shiftDay(date: string, days: number): string {
  const d = fromISODate(date)
  d.setDate(d.getDate() + days)
  return toISODate(d)
}

export default function DayDetail() {
  const { date } = useParams<{ date: string }>()
  const validDate = isISODate(date)

  const { data, isLoading, error } = useQuery({
    queryKey: ["day", date],
    queryFn: () => fetchDay(date!),
    enabled: validDate,
  })

  if (!validDate) {
    return (
      <main className="mx-auto max-w-3xl p-6">
        <p className="text-sm text-[var(--color-ink-muted)]">
          That's not a valid date.
        </p>
        <Link className="text-sm underline" to="/">
          Back to dashboard
        </Link>
      </main>
    )
  }
  if (error instanceof ApiError && error.status === 401) {
    return <Navigate to="/login" replace />
  }
  if (error) {
    return (
      <main className="mx-auto max-w-3xl p-6">
        <p className="text-sm text-[var(--color-ink-muted)]">
          Something went wrong loading this day.
        </p>
        <Link className="text-sm underline" to="/">
          Back to dashboard
        </Link>
      </main>
    )
  }
  if (isLoading || !data) {
    return (
      <main className="mx-auto max-w-3xl space-y-4 p-6">
        <Skeleton className="h-8 w-64" />
        <Skeleton className="h-[140px] w-full" />
        <Skeleton className="h-[140px] w-full" />
      </main>
    )
  }

  const { aggregates, activities } = data
  const populated = data.series.filter((s) => s.points.length > 0)

  return (
    <main className="mx-auto max-w-3xl space-y-6 p-6">
      <header className="space-y-1">
        <Link className="text-xs text-[var(--color-ink-muted)] underline" to="/">
          ← Dashboard
        </Link>
        <div className="flex items-center justify-between">
          <h1 className="text-xl font-semibold">{data.date}</h1>
          <nav className="flex gap-2 text-sm">
            <Link
              aria-label="Previous day"
              className="rounded border border-[var(--color-hairline)] px-2 py-1"
              to={`/day/${shiftDay(data.date, -1)}`}
            >
              ←
            </Link>
            <Link
              aria-label="Next day"
              className="rounded border border-[var(--color-hairline)] px-2 py-1"
              to={`/day/${shiftDay(data.date, 1)}`}
            >
              →
            </Link>
          </nav>
        </div>
      </header>

      <section className="grid grid-cols-3 gap-4 rounded-lg border border-[var(--color-hairline)] bg-[var(--color-surface)] p-4 sm:grid-cols-4">
        {aggregates.steps != null && (
          <Stat label="Steps" value={aggregates.steps.toLocaleString("en-US")} />
        )}
        {aggregates.sleep_hours != null && (
          <Stat label="Sleep" value={`${aggregates.sleep_hours.toFixed(1)} h`} />
        )}
        {aggregates.sleep_score != null && (
          <Stat label="Sleep score" value={String(aggregates.sleep_score)} />
        )}
        {aggregates.resting_hr != null && (
          <Stat label="Resting HR" value={`${aggregates.resting_hr} bpm`} />
        )}
        {aggregates.readiness_score != null && (
          <Stat label="Readiness" value={String(aggregates.readiness_score)} />
        )}
        {aggregates.avg_stress != null && (
          <Stat label="Avg stress" value={String(aggregates.avg_stress)} />
        )}
        {aggregates.body_battery_high != null && (
          <Stat
            label="Body Battery"
            value={
              aggregates.body_battery_low != null
                ? `${aggregates.body_battery_low}–${aggregates.body_battery_high}`
                : String(aggregates.body_battery_high)
            }
          />
        )}
      </section>

      {activities.length > 0 && (
        <section className="rounded-lg border border-[var(--color-hairline)] bg-[var(--color-surface)] p-4">
          <h2 className="mb-2 text-xs font-semibold">Activities</h2>
          <ul className="space-y-1">
            {activities.map((a) => (
              <li key={a.activity_id}>
                <Link
                  className="text-sm underline"
                  to={`/activity/${a.activity_id}`}
                >
                  {a.name ?? a.activity_type ?? "Activity"}
                </Link>
                {a.start_time_local && (
                  <span className="ml-2 text-xs text-[var(--color-ink-muted)]">
                    {a.start_time_local.split(" ")[1]?.slice(0, 5)}
                  </span>
                )}
              </li>
            ))}
          </ul>
        </section>
      )}

      {populated.map((s) => (
        <IntradayChart
          key={s.series}
          series={s}
          activities={activities}
          color={SERIES_COLORS[s.series] ?? "var(--color-series-1)"}
        />
      ))}

      {!data.has_intraday &&
        (data.aged_out ? (
          <p className="text-sm text-[var(--color-ink-muted)]">
            Minute-level detail is kept for {data.retention_days} days. This day
            has aged out — the daily aggregates above are unaffected.
          </p>
        ) : (
          <p className="text-sm text-[var(--color-ink-muted)]">
            No intraday data for this day yet — run a sync to pull it.
          </p>
        ))}
    </main>
  )
}
