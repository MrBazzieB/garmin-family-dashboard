import { useQuery } from "@tanstack/react-query"
import { Flame, Trophy } from "lucide-react"
import { Link } from "react-router"
import { SectionTitle } from "@/components/PageState"
import { Panel } from "@/components/Panel"
import { Skeleton } from "@/components/ui/skeleton"
import { fetchRecords, type PersonalRecord, type Records } from "@/lib/api"
import { formatClock, formatDay, formatKm } from "@/lib/format"

export function formatRecord(record: Pick<PersonalRecord, "format" | "unit">, value: number): string {
  switch (record.format) {
    case "duration":
      return formatClock(value)
    case "distance":
      return formatKm(value, 2) ?? "—"
    case "elevation":
      return `${Math.round(value).toLocaleString()} m`
    case "number":
      return `${Number(value.toFixed(1)).toLocaleString()} ${record.unit === "score" ? "" : record.unit}`.trim()
  }
}

function RecordRow({ record }: { record: PersonalRecord }) {
  const recent = Date.now() - new Date(`${record.date}T12:00`).getTime() < 14 * 86_400_000
  const when = record.activity_id ? (
    <Link className="underline underline-offset-4" to={`/activity/${record.activity_id}`}>
      {formatDay(record.date)}
    </Link>
  ) : (
    <Link className="underline underline-offset-4" to={`/day/${record.date}`}>
      {formatDay(record.date)}
    </Link>
  )
  return (
    <li className="flex items-baseline justify-between gap-3 py-2 text-sm">
      <span>
        {record.label}
        {recent && record.previous != null ? (
          <span className="ml-2 rounded bg-[var(--color-good)]/12 px-1.5 py-0.5 text-[11px] font-medium text-[var(--color-good)]">
            New
          </span>
        ) : null}
      </span>
      <span className="text-right">
        <span className="font-semibold tabular-nums">{formatRecord(record, record.value)}</span>
        <span className="block text-xs text-[var(--color-ink-muted)]">
          {when}
          {record.previous != null
            ? `, was ${formatRecord({ format: record.format, unit: "" }, record.previous)}`
            : ""}
        </span>
      </span>
    </li>
  )
}

function StreakTile({ label, unit, streak }: { label: string; unit: string; streak: Records["step_goal_streak"] }) {
  return (
    <div className="flex items-center gap-3">
      <Flame
        className="size-7"
        style={{ color: streak.current > 0 ? "var(--color-series-3)" : "var(--color-ink-muted)" }}
        aria-hidden="true"
      />
      <div>
        <p className="text-lg font-semibold tabular-nums">
          {streak.current} {unit}
        </p>
        <p className="text-xs text-[var(--color-ink-secondary)]">
          {label}. Best: {streak.best}
        </p>
      </div>
    </div>
  )
}

const GROUPS: PersonalRecord["group"][] = ["Fastest runs", "Biggest efforts", "Daily bests"]

export function RecordsCard() {
  const query = useQuery({ queryKey: ["records"], queryFn: fetchRecords })
  if (query.isError) return null
  if (!query.data) return <Skeleton className="h-80 w-full rounded-xl" />
  const { records, step_goal_streak, active_weeks_streak } = query.data
  return (
    <Panel>
      <SectionTitle hint="From everything synced so far. A fastest 5 km inside a longer run counts.">
        <span className="inline-flex items-center gap-1.5">
          <Trophy className="size-4 text-[var(--color-series-3)]" aria-hidden="true" />
          Personal bests
        </span>
      </SectionTitle>
      {step_goal_streak.best > 0 || active_weeks_streak.best > 0 ? (
        <div className="mb-4 flex flex-wrap gap-x-10 gap-y-3">
          <StreakTile label="In a row at your step goal" unit={step_goal_streak.current === 1 ? "day" : "days"} streak={step_goal_streak} />
          <StreakTile label="In a row with an activity" unit={active_weeks_streak.current === 1 ? "week" : "weeks"} streak={active_weeks_streak} />
        </div>
      ) : null}
      {records.length === 0 ? (
        <p className="text-sm text-[var(--color-ink-secondary)]">Your bests appear here once activities have synced.</p>
      ) : (
        <div className="grid gap-x-8 gap-y-4 md:grid-cols-3">
          {GROUPS.map((group) => {
            const rows = records.filter((r) => r.group === group)
            return rows.length ? (
              <div key={group}>
                <h3 className="text-xs font-medium text-[var(--color-ink-secondary)]">{group}</h3>
                <ul className="divide-y divide-[var(--color-hairline)]">
                  {rows.map((record) => (
                    <RecordRow key={record.key} record={record} />
                  ))}
                </ul>
              </div>
            ) : null
          })}
        </div>
      )}
    </Panel>
  )
}
