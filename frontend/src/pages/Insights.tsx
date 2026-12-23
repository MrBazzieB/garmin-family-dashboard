import { useQuery } from "@tanstack/react-query"
import { ArrowRight } from "lucide-react"
import { Link } from "react-router"
import { FitnessCard } from "@/components/FitnessCard"
import { Page, SectionTitle } from "@/components/PageState"
import { Panel, panelClass } from "@/components/Panel"
import { RecordsCard } from "@/components/RecordsCard"
import { RelateCard } from "@/components/RelateCard"
import { TodayCard } from "@/components/TodayCard"
import { fetchToday } from "@/lib/api"
import { cn } from "@/lib/utils"

function Stat({ label, value, hint }: { label: string; value: string; hint?: string }) {
  return (
    <div>
      <p className="text-xs text-[var(--color-ink-muted)]">{label}</p>
      <p className="text-xl font-semibold tabular-nums">{value}</p>
      {hint ? <p className="text-xs text-[var(--color-ink-secondary)]">{hint}</p> : null}
    </div>
  )
}

function SleepWeek() {
  const { data } = useQuery({ queryKey: ["today"], queryFn: fetchToday })
  const sleep = data?.sleep
  if (!sleep) return null
  return (
    <Panel>
      <SectionTitle>Sleep this week</SectionTitle>
      <div className="flex flex-wrap gap-x-8 gap-y-3">
        <Stat
          label="Average"
          value={`${sleep.average_hours} h`}
          hint={sleep.need_hours != null ? `Garmin suggests ${sleep.need_hours} h` : undefined}
        />
        {sleep.shortfall_hours != null ? (
          <Stat label="Short by" value={`${sleep.shortfall_hours} h`} hint={`over ${sleep.nights} nights`} />
        ) : null}
        {sleep.usual_bedtime ? (
          <Stat label="Asleep around" value={sleep.usual_bedtime} hint={`give or take ${sleep.bedtime_spread_minutes} min`} />
        ) : null}
        {sleep.usual_wake ? <Stat label="Awake around" value={sleep.usual_wake} /> : null}
      </div>
    </Panel>
  )
}

export default function Insights() {
  const year = new Date().getFullYear()
  return (
    <Page title="Insights">
      <TodayCard />
      <Link
        to={`/year/${year}`}
        className={cn(
          panelClass,
          "flex items-center justify-between gap-3 transition-[box-shadow,border-color] hover:border-[var(--color-accent-brand)]/50 hover:shadow-[var(--shadow-card-hover)]",
        )}
      >
        <span>
          <span className="block text-sm font-semibold">Your {year} in review</span>
          <span className="text-xs text-[var(--color-ink-secondary)]">
            Every active day, your totals by sport, and the best of the year.
          </span>
        </span>
        <ArrowRight className="size-4 shrink-0" aria-hidden="true" />
      </Link>
      <FitnessCard />
      <SleepWeek />
      <RecordsCard />
      <RelateCard />
    </Page>
  )
}
