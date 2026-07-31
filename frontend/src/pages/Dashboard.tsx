import { useQuery, useQueryClient } from "@tanstack/react-query"
import { useState } from "react"
import { Link, useSearchParams } from "react-router"
import { ActivityList } from "@/components/ActivityList"
import { BodyBatteryHero } from "@/components/BodyBatteryHero"
import { ChartCard } from "@/components/ChartCard"
import { DetailDialog, PRESETS, type RangePatch } from "@/components/DetailDialog"
import { GearCard } from "@/components/GearCard"
import { GoalsCard } from "@/components/GoalsCard"
import { RacePredictions } from "@/components/RacePredictions"
import { StatTile } from "@/components/StatTile"
import { Vo2MaxTile } from "@/components/Vo2MaxTile"
import { Button } from "@/components/ui/button"
import {
  fetchActivities,
  fetchCoachSettings,
  fetchGear,
  fetchSummary,
  logout,
  runSync,
  type ChartSpec,
  type User,
} from "@/lib/api"
import { isISODate } from "@/lib/dates"
import { useTheme } from "@/lib/theme"

const CARDS: { title: string; spec: ChartSpec }[] = [
  { title: "Steps — last 30 days", spec: { metric: "steps", range: "30d", chart: "bar" } },
  { title: "Sleep — last 30 days", spec: { metric: "sleep_hours", range: "30d", chart: "line" } },
  {
    title: "Resting heart rate — 90 days",
    spec: { metric: "resting_hr", range: "90d", chart: "line" },
  },
  {
    title: "Training load — 30 days",
    spec: { metric: "training_load", range: "30d", chart: "bar" },
  },
  {
    title: "Training readiness — 30 days",
    spec: { metric: "training_readiness", range: "30d", chart: "line" },
  },
  { title: "VO2 max — 1 year", spec: { metric: "vo2_max", range: "1y", chart: "line" } },
  {
    title: "HRV overnight — 30 days",
    spec: { metric: "hrv_last_night", range: "30d", chart: "line" },
  },
  {
    title: "Endurance score — 90 days",
    spec: { metric: "endurance_score", range: "90d", chart: "line" },
  },
]

// The URL is user-editable and shareable, so nothing here is trusted. An
// invalid value degrades to the card's own default rather than reaching the
// API, which would answer 422. chart_spec.py validates again server-side.
function readRange(
  params: URLSearchParams,
  fallback: ChartSpec,
): Pick<ChartSpec, "range" | "start" | "end"> {
  const raw = params.get("range")
  if (raw === "custom") {
    const start = params.get("start")
    const end = params.get("end")
    if (isISODate(start) && isISODate(end) && start <= end) {
      return { range: "custom", start, end }
    }
    return { range: fallback.range }
  }
  if (raw && (PRESETS as readonly string[]).includes(raw)) return { range: raw as ChartSpec["range"] }
  return { range: fallback.range }
}

export default function Dashboard({ user }: { user: User }) {
  const queryClient = useQueryClient()
  const { theme, toggle } = useTheme()
  const [syncing, setSyncing] = useState(false)
  const [searchParams, setSearchParams] = useSearchParams()
  const detailMetric = searchParams.get("detail")
  const detailCard = CARDS.find((card) => card.spec.metric === detailMetric) ?? null

  function openDetail(card: { title: string; spec: ChartSpec }) {
    const next = new URLSearchParams(searchParams)
    next.set("detail", card.spec.metric)
    next.set("range", card.spec.range ?? "30d")
    next.delete("start")
    next.delete("end")
    setSearchParams(next)
  }

  function closeDetail() {
    const next = new URLSearchParams(searchParams)
    for (const key of ["detail", "range", "start", "end"]) next.delete(key)
    setSearchParams(next)
  }

  function setDetailRange(patch: RangePatch) {
    const next = new URLSearchParams(searchParams)
    next.set("range", patch.range ?? "30d")
    if (patch.range === "custom" && patch.start && patch.end) {
      next.set("start", patch.start)
      next.set("end", patch.end)
    } else {
      next.delete("start")
      next.delete("end")
    }
    setSearchParams(next)
  }

  const summary = useQuery({ queryKey: ["summary"], queryFn: fetchSummary })
  const activities = useQuery({ queryKey: ["activities"], queryFn: () => fetchActivities(10) })
  const gear = useQuery({ queryKey: ["gear"], queryFn: fetchGear })
  const coachSettings = useQuery({ queryKey: ["coachSettings"], queryFn: fetchCoachSettings })

  async function doSync() {
    setSyncing(true)
    try {
      await runSync()
      await queryClient.invalidateQueries()
    } finally {
      setSyncing(false)
    }
  }

  return (
    <div className="min-h-screen">
      <header className="flex items-center justify-between border-b border-[var(--color-hairline)] bg-[var(--color-surface)] px-6 py-3">
        <h1 className="text-sm font-bold">{user.display_name ?? user.username}</h1>
        <div className="flex items-center gap-2">
          {coachSettings.data?.configured && (
            <Link to="/coach"><Button variant="ghost" size="sm">Coach</Button></Link>
          )}
          <Link to="/dashboards"><Button variant="ghost" size="sm">Dashboards</Button></Link>
          <Link to="/settings"><Button variant="ghost" size="sm">Settings</Button></Link>
          <Button variant="ghost" size="sm" onClick={toggle}>
            {theme === "light" ? "Dark" : "Light"}
          </Button>
          <Button size="sm" onClick={doSync} disabled={syncing}>
            {syncing ? "Syncing…" : "Sync now"}
          </Button>
          <Button
            variant="ghost"
            size="sm"
            onClick={() => logout().then(() => location.assign("/login"))}
          >
            Sign out
          </Button>
        </div>
      </header>

      {user.garmin_linked === false || user.last_sync_error ? (
        <div className="mx-6 mt-4 rounded-lg border border-[var(--color-hairline)] bg-[var(--color-surface)] p-3 text-sm">
          {user.garmin_linked
            ? `Last sync problem: ${user.last_sync_error}`
            : "Your Garmin account isn't linked yet."}{" "}
          <a className="underline" href="/setup">
            Reconnect Garmin
          </a>
        </div>
      ) : null}

      <main className="space-y-4 p-6">
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <BodyBatteryHero
            value={summary.data?.body_battery ?? null}
            sparkline={summary.data?.body_battery_sparkline ?? []}
          />
          <StatTile
            label="Steps today"
            value={summary.data?.steps ?? null}
            deltaPct={summary.data?.steps_delta_pct ?? null}
          />
          <StatTile
            label="Sleep last night"
            value={summary.data?.sleep_hours ? Number(summary.data.sleep_hours.toFixed(1)) : null}
            unit="h"
          />
          <StatTile
            label="Resting heart rate"
            value={summary.data?.resting_hr ?? null}
            unit="bpm"
          />
          {summary.data ? <Vo2MaxTile summary={summary.data} /> : null}
        </div>

        <div className="grid gap-3 lg:grid-cols-2">
          {CARDS.map((card) => (
            <ChartCard
              key={card.title}
              title={card.title}
              spec={card.spec}
              onOpen={() => openDetail(card)}
            />
          ))}
        </div>

        <div className="grid gap-3 lg:grid-cols-2">
          <GoalsCard />
          <RacePredictions predictions={summary.data?.race_predictions ?? null} />
          <GearCard gear={gear.data?.gear ?? []} />
        </div>

        <section className="rounded-lg border border-[var(--color-hairline)] bg-[var(--color-surface)] p-4">
          <h2 className="mb-2 text-xs font-semibold">Recent activities</h2>
          <ActivityList activities={activities.data?.activities ?? []} />
        </section>
      </main>

      {detailCard ? (
        <DetailDialog
          open
          title={detailCard.title}
          spec={{ ...detailCard.spec, ...readRange(searchParams, detailCard.spec) }}
          onRangeChange={setDetailRange}
          onClose={closeDetail}
        />
      ) : null}
    </div>
  )
}
