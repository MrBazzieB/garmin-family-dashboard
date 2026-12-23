import { keepPreviousData, useInfiniteQuery } from "@tanstack/react-query"
import { useEffect, useState } from "react"
import { Link, useSearchParams } from "react-router"
import { Choice } from "@/components/Choice"
import { LoadError, LoadingBlocks, Page } from "@/components/PageState"
import { Panel, panelClass } from "@/components/Panel"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import {
  fetchActivityLog,
  type ActivityFilters,
  type ActivitySort,
  type ActivityTotals,
  type LoggedActivity,
} from "@/lib/api"
import { fromISODate } from "@/lib/dates"
import { formatDay, formatDuration, formatKm, formatSpeed } from "@/lib/format"
import { SPORTS } from "@/lib/sports"
import { cn } from "@/lib/utils"

const PAGE = 50

const SORTS: { value: ActivitySort; label: string }[] = [
  { value: "newest", label: "Newest first" },
  { value: "farthest", label: "Farthest first" },
  { value: "longest", label: "Longest first" },
  { value: "hardest", label: "Hardest first" },
]

// The URL is user-editable: an unknown sport or sort falls back to the default.
function readFilters(params: URLSearchParams): ActivityFilters {
  const sport = params.get("sport")
  const sort = params.get("sort")
  return {
    sport: sport && Object.hasOwn(SPORTS, sport) ? (sport as ActivityFilters["sport"]) : undefined,
    q: params.get("q") ?? undefined,
    sort: SORTS.find((s) => s.value === sort)?.value,
  }
}

function monthOf(date: string): string {
  return fromISODate(date).toLocaleString("en", { month: "long", year: "numeric" })
}

function groupByMonth(activities: LoggedActivity[]): [string, LoggedActivity[]][] {
  const groups = new Map<string, LoggedActivity[]>()
  for (const activity of activities) {
    const month = monthOf(activity.date)
    groups.set(month, [...(groups.get(month) ?? []), activity])
  }
  return [...groups]
}

function Totals({ totals }: { totals: ActivityTotals }) {
  const items = [
    [totals.count.toLocaleString(), totals.count === 1 ? "activity" : "activities"],
    [formatDuration(totals.duration_seconds), "total time"],
    [formatKm(totals.distance_m, 0), "distance"],
    [totals.elevation_gain_m ? `${Math.round(totals.elevation_gain_m).toLocaleString()} m` : null, "climbed"],
  ].filter(([value]) => value)
  return (
    <Panel className="flex flex-wrap gap-x-8 gap-y-3">
      {items.map(([value, label]) => (
        <div key={label}>
          <p className="text-xl font-semibold tracking-tight tabular-nums">{value}</p>
          <p className="text-xs text-[var(--color-ink-muted)]">{label}</p>
        </div>
      ))}
    </Panel>
  )
}

export function ActivityRow({ activity }: { activity: LoggedActivity }) {
  const { icon: Icon, label } = SPORTS[activity.sport]
  const facts = [
    formatKm(activity.distance_m),
    formatDuration(activity.duration_seconds),
    activity.distance_m ? formatSpeed(activity.sport, activity.avg_speed_mps) : null,
    activity.avg_hr ? `${activity.avg_hr} bpm` : null,
  ].filter(Boolean)
  return (
    <Link
      to={`/activity/${activity.activity_id}`}
      className="flex items-center gap-3 px-4 py-3 transition-colors hover:bg-[var(--color-plane)]"
    >
      <Icon className="size-5 shrink-0 text-[var(--color-accent-brand)]" aria-label={label} />
      <div className="min-w-0 flex-1">
        <p className="truncate text-sm font-medium">{activity.name ?? label}</p>
        <p className="text-xs text-[var(--color-ink-secondary)] tabular-nums">{facts.join(" · ")}</p>
      </div>
      <span className="shrink-0 text-xs text-[var(--color-ink-muted)]">{formatDay(activity.date)}</span>
    </Link>
  )
}

export default function Activities() {
  const [params, setParams] = useSearchParams()
  const filters = readFilters(params)
  const [text, setText] = useState(filters.q ?? "")

  function setParam(key: string, value: string | undefined) {
    setParams(
      (current) => {
        const next = new URLSearchParams(current)
        if (value) next.set(key, value)
        else next.delete(key)
        return next
      },
      { replace: true },
    )
  }

  // Search as you type, once typing pauses.
  useEffect(() => {
    const wanted = text.trim()
    if (wanted === (filters.q ?? "")) return
    const timer = setTimeout(() => setParam("q", wanted || undefined), 250)
    return () => clearTimeout(timer)
  })

  const log = useInfiniteQuery({
    queryKey: ["activity-log", filters],
    queryFn: ({ pageParam }) => fetchActivityLog(filters, pageParam, PAGE),
    initialPageParam: 0,
    getNextPageParam: (last, pages) => {
      const loaded = pages.reduce((n, page) => n + page.activities.length, 0)
      return loaded < last.totals.count && last.activities.length > 0 ? loaded : undefined
    },
    placeholderData: keepPreviousData,
  })
  const latest = log.data?.pages[0]
  const activities = log.data?.pages.flatMap((page) => page.activities) ?? []
  const byDate = (filters.sort ?? "newest") === "newest"
  const groups: [string, LoggedActivity[]][] = byDate ? groupByMonth(activities) : [["", activities]]
  const filtered = Boolean(filters.sport || filters.q)

  return (
    <Page title="Activities">
      {latest && latest.sports.length > 1 ? (
        <div className="flex flex-wrap gap-2" role="group" aria-label="Sport">
          <Choice on={!filters.sport} onToggle={() => setParam("sport", undefined)}>
            All
          </Choice>
          {latest.sports.map((sport) => {
            const { icon: Icon, label } = SPORTS[sport]
            return (
              <Choice
                key={sport}
                on={filters.sport === sport}
                onToggle={() => setParam("sport", filters.sport === sport ? undefined : sport)}
              >
                <Icon className="size-4" aria-hidden="true" />
                {label}
              </Choice>
            )
          })}
        </div>
      ) : null}

      <div className="flex gap-2">
        <Input
          type="search"
          aria-label="Search activities by name"
          placeholder="Search by name"
          value={text}
          onChange={(e) => setText(e.target.value)}
        />
        <select
          aria-label="Sort"
          className="h-8 rounded-lg border border-input bg-[var(--color-surface)] px-2 text-sm"
          value={filters.sort ?? "newest"}
          onChange={(e) => setParam("sort", e.target.value === "newest" ? undefined : e.target.value)}
        >
          {SORTS.map((s) => (
            <option key={s.value} value={s.value}>
              {s.label}
            </option>
          ))}
        </select>
      </div>

      {log.isError ? <LoadError what="your activities" /> : null}
      {log.isPending ? <LoadingBlocks heights={[70, 400]} /> : null}
      {latest && latest.totals.count > 0 ? <Totals totals={latest.totals} /> : null}
      {latest && latest.totals.count === 0 ? (
        <Panel>
          <p className="text-sm text-[var(--color-ink-secondary)]">
            {filtered
              ? "No activities match. Try another sport or search."
              : "No activities yet. Record one on your watch and it shows up here after a sync."}
          </p>
        </Panel>
      ) : null}

      {groups.map(([month, items]) =>
        items.length === 0 ? null : (
          <section key={month}>
            {month ? <h2 className="mb-2 text-sm font-semibold">{month}</h2> : null}
            <div className={cn(panelClass, "divide-y divide-[var(--color-hairline)] overflow-hidden p-0")}>
              {items.map((activity) => (
                <ActivityRow key={activity.activity_id} activity={activity} />
              ))}
            </div>
          </section>
        ),
      )}

      {log.hasNextPage ? (
        <Button variant="outline" onClick={() => log.fetchNextPage()} disabled={log.isFetchingNextPage}>
          {log.isFetchingNextPage ? "Loading…" : "Show more"}
        </Button>
      ) : null}
    </Page>
  )
}
