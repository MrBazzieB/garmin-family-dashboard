import { useQuery } from "@tanstack/react-query"
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts"
import { Link, useNavigate, useParams } from "react-router"
import { AXIS_LINE, TICK, TOOLTIP_STYLE } from "@/components/chartStyle"
import { LoadError, LoadingBlocks, Page, SectionTitle } from "@/components/PageState"
import { Panel } from "@/components/Panel"
import { formatRecord } from "@/components/RecordsCard"
import { YearHeatmap } from "@/components/YearHeatmap"
import { fetchYear, type Year } from "@/lib/api"
import { formatDay, formatDuration, formatKm } from "@/lib/format"
import { QueryState } from "@/lib/queryState"
import { SPORTS } from "@/lib/sports"

function change(now: number, before: number | undefined): string | undefined {
  if (!before) return undefined
  const pct = Math.round(((now - before) / before) * 100)
  return pct === 0 ? "same as the year before" : `${Math.abs(pct)}% ${pct > 0 ? "more" : "less"} than the year before`
}

function Big({ value, label, hint }: { value: string; label: string; hint?: string }) {
  return (
    <div>
      <p className="text-3xl font-semibold tracking-tight tabular-nums">{value}</p>
      <p className="text-sm text-[var(--color-ink-secondary)]">{label}</p>
      {hint ? <p className="text-xs text-[var(--color-ink-muted)]">{hint}</p> : null}
    </div>
  )
}

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]

function Review({ data }: { data: Year }) {
  const { totals, previous } = data
  if (totals.count === 0 && data.steps === 0) {
    return (
      <Panel>
        <p className="text-sm text-[var(--color-ink-secondary)]">Nothing synced for {data.year}.</p>
      </Panel>
    )
  }
  const most = Math.max(...data.sports.map((s) => s.totals.duration_seconds), 1)
  return (
    <>
      <Panel className="grid grid-cols-2 gap-6 p-5 sm:grid-cols-4">
        <Big
          value={String(Math.round(totals.duration_seconds / 3600))}
          label="hours active"
          hint={change(totals.duration_seconds, previous?.duration_seconds)}
        />
        <Big
          value={Math.round(totals.distance_m / 1000).toLocaleString()}
          label="kilometres"
          hint={change(totals.distance_m, previous?.distance_m)}
        />
        <Big value={String(data.active_days)} label="active days" hint={`${totals.count} activities`} />
        <Big value={`${(data.steps / 1_000_000).toFixed(1)}M`} label="steps" />
      </Panel>

      <Panel>
        <SectionTitle hint="One square per day; darker is longer. Pick a day to open it.">Every day</SectionTitle>
        <YearHeatmap year={data.year} days={data.days} />
      </Panel>

      <div className="grid gap-4 md:grid-cols-2">
        <Panel>
          <SectionTitle>By sport</SectionTitle>
          <ul className="space-y-3">
            {data.sports.map(({ sport, totals: t }) => {
              const { icon: Icon, label } = SPORTS[sport]
              return (
                <li key={sport}>
                  <div className="flex items-baseline justify-between text-sm">
                    <Link className="inline-flex items-center gap-2 hover:underline" to={`/activities?sport=${sport}`}>
                      <Icon className="size-4 self-center text-[var(--color-accent-brand)]" aria-hidden="true" />
                      {label}
                    </Link>
                    <span className="text-xs text-[var(--color-ink-secondary)] tabular-nums">
                      {[`${t.count}×`, formatDuration(t.duration_seconds), formatKm(t.distance_m, 0)].filter(Boolean).join(" · ")}
                    </span>
                  </div>
                  <div className="mt-1 h-1.5 rounded-full bg-[var(--color-hairline)]/60">
                    <div
                      className="h-full rounded-full bg-[var(--color-series-1)]"
                      style={{ width: `${(t.duration_seconds / most) * 100}%` }}
                    />
                  </div>
                </li>
              )
            })}
          </ul>
        </Panel>
        <Panel>
          <SectionTitle>Hours by month</SectionTitle>
          <ResponsiveContainer width="100%" height={210}>
            <BarChart data={data.months.map((m) => ({ ...m, name: MONTHS[m.month - 1] }))}>
              <CartesianGrid stroke="var(--color-hairline)" vertical={false} />
              <XAxis dataKey="name" tick={TICK} tickLine={false} axisLine={AXIS_LINE} />
              <YAxis tick={TICK} tickLine={false} axisLine={false} width={30} />
              <Tooltip
                cursor={{ fill: "var(--color-hairline)", fillOpacity: 0.4 }}
                contentStyle={TOOLTIP_STYLE}
                formatter={(value, _name, item) => [`${value} h, ${item.payload.distance_km} km`, `${item.payload.count} activities`]}
              />
              <Bar dataKey="hours" fill="var(--color-series-1)" radius={[4, 4, 0, 0]} maxBarSize={28} isAnimationActive={false} />
            </BarChart>
          </ResponsiveContainer>
        </Panel>
      </div>

      {data.highlights.length > 0 ? (
        <div className="grid gap-4 sm:grid-cols-3">
          {data.highlights.map((h) => (
            <Panel key={h.label}>
              <p className="text-xs text-[var(--color-ink-muted)]">{h.label}</p>
              <Link className="mt-1 block truncate font-semibold hover:underline" to={`/activity/${h.activity_id}`}>
                {h.name ?? SPORTS[h.sport].label}
              </Link>
              <p className="text-xs text-[var(--color-ink-secondary)] tabular-nums">
                {[formatDay(h.date), formatKm(h.distance_m), formatDuration(h.duration_seconds)].filter(Boolean).join(" · ")}
              </p>
            </Panel>
          ))}
        </div>
      ) : null}

      <div className="grid gap-4 md:grid-cols-2">
        {data.averages.length > 0 ? (
          <Panel>
            <SectionTitle>An average day</SectionTitle>
            <dl className="divide-y divide-[var(--color-hairline)]">
              {data.averages.map((a) => (
                <div key={a.metric} className="flex items-baseline justify-between py-2 text-sm">
                  <dt>{a.label}</dt>
                  <dd className="text-right tabular-nums">
                    <span className="font-semibold">
                      {a.value.toLocaleString(undefined, { maximumFractionDigits: a.value >= 1000 ? 0 : 1 })}
                    </span>{" "}
                    <span className="text-xs text-[var(--color-ink-secondary)]">{a.unit === "score" ? "" : a.unit}</span>
                    {a.previous_year != null ? (
                      <span className="block text-xs text-[var(--color-ink-muted)]">
                        {a.previous_year.toLocaleString(undefined, { maximumFractionDigits: a.value >= 1000 ? 0 : 1 })} the year before
                      </span>
                    ) : null}
                  </dd>
                </div>
              ))}
            </dl>
          </Panel>
        ) : null}
        {data.records.length > 0 ? (
          <Panel>
            <SectionTitle>Personal bests set this year</SectionTitle>
            <ul className="divide-y divide-[var(--color-hairline)]">
              {data.records.map((r) => (
                <li key={r.key} className="flex items-baseline justify-between py-2 text-sm">
                  <span>{r.label}</span>
                  <span className="font-semibold tabular-nums">{formatRecord(r, r.value)}</span>
                </li>
              ))}
            </ul>
          </Panel>
        ) : null}
      </div>
    </>
  )
}

export default function YearReview() {
  const params = useParams<{ year: string }>()
  const navigate = useNavigate()
  const year = Number(params.year)
  const query = useQuery({ queryKey: ["year", year], queryFn: () => fetchYear(year), enabled: Number.isInteger(year) })
  const years = query.data?.years ?? []
  const picker =
    years.length > 1 ? (
      <select
        aria-label="Year"
        className="h-7 rounded-lg border border-input bg-[var(--color-surface)] px-2 text-sm"
        value={year}
        onChange={(e) => navigate(`/year/${e.target.value}`)}
      >
        {years.map((y) => (
          <option key={y}>{y}</option>
        ))}
      </select>
    ) : null
  const missing = (
    <p className="text-sm text-[var(--color-ink-secondary)]">
      There is no such year. <Link className="underline" to="/insights">Back to insights</Link>
    </p>
  )
  return (
    <Page title={Number.isInteger(year) ? `${year} in review` : "Year in review"} actions={picker}>
      {Number.isInteger(year) ? (
        <QueryState query={query} loading={<LoadingBlocks heights={[100, 160, 240]} />} notFound={missing} error={<LoadError what="this year" />}>
          {(data) => <Review data={data} />}
        </QueryState>
      ) : (
        missing
      )}
    </Page>
  )
}
