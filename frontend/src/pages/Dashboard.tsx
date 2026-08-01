import { useQuery, useQueryClient } from "@tanstack/react-query"
import { useState } from "react"
import { useSearchParams } from "react-router"
import { ActivityList } from "@/components/ActivityList"
import { AddCardPanel } from "@/components/AddCardPanel"
import { AppHeader } from "@/components/AppHeader"
import { BodyBatteryHero } from "@/components/BodyBatteryHero"
import { ChartCard } from "@/components/ChartCard"
import { DetailDialog, PRESETS, type RangePatch } from "@/components/DetailDialog"
import { GearCard } from "@/components/GearCard"
import { GoalsCard } from "@/components/GoalsCard"
import { RacePredictions } from "@/components/RacePredictions"
import { UpcomingRacesCard } from "@/components/UpcomingRacesCard"
import { StatTile } from "@/components/StatTile"
import { Vo2MaxTile } from "@/components/Vo2MaxTile"
import { Button } from "@/components/ui/button"
import {
  fetchActivities,
  fetchGear,
  fetchLayout,
  fetchRaces,
  fetchSummary,
  runSync,
  saveLayout,
  type ChartSpec,
  type LayoutCard,
  type User,
} from "@/lib/api"
import { isISODate } from "@/lib/dates"
import { BUILTIN_CARDS, DEFAULT_LAYOUT } from "@/lib/layout"
import { cn } from "@/lib/utils"
import { panelClass } from "@/components/Panel"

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

// Chart specs for builtin chart cards — used both for rendering and for drill-down.
const BUILTIN_CHART_SPECS: Record<string, { title: string; spec: ChartSpec }> = {
  chart_steps: { title: "Steps — last 30 days", spec: { metric: "steps", range: "30d", chart: "bar" } },
  chart_sleep: { title: "Sleep — last 30 days", spec: { metric: "sleep_hours", range: "30d", chart: "line" } },
  chart_resting_hr: { title: "Resting heart rate — 90 days", spec: { metric: "resting_hr", range: "90d", chart: "line" } },
  chart_training_load: { title: "Training load — 30 days", spec: { metric: "training_load", range: "30d", chart: "bar" } },
  chart_readiness: { title: "Training readiness — 30 days", spec: { metric: "training_readiness", range: "30d", chart: "line" } },
  chart_vo2max: { title: "VO2 max — 1 year", spec: { metric: "vo2_max", range: "1y", chart: "line" } },
  chart_hrv: { title: "HRV overnight — 30 days", spec: { metric: "hrv_last_night", range: "30d", chart: "line" } },
  chart_endurance: { title: "Endurance score — 90 days", spec: { metric: "endurance_score", range: "90d", chart: "line" } },
}

export default function Dashboard({ user }: { user: User }) {
  const queryClient = useQueryClient()
  const [syncing, setSyncing] = useState(false)
  const [searchParams, setSearchParams] = useSearchParams()
  const [editMode, setEditMode] = useState(false)
  const [draft, setDraft] = useState<LayoutCard[] | null>(null)
  const [addPanelOpen, setAddPanelOpen] = useState(false)
  const [saveError, setSaveError] = useState<string | null>(null)

  const summary = useQuery({ queryKey: ["summary"], queryFn: fetchSummary })
  const activities = useQuery({ queryKey: ["activities"], queryFn: () => fetchActivities(10) })
  const gear = useQuery({ queryKey: ["gear"], queryFn: fetchGear })
  const races = useQuery({ queryKey: ["races"], queryFn: fetchRaces })
  const layout = useQuery({ queryKey: ["layout"], queryFn: fetchLayout })

  const effectiveCards: LayoutCard[] = layout.data?.cards ?? DEFAULT_LAYOUT
  const activeCards: LayoutCard[] = editMode && draft !== null ? draft : effectiveCards

  // Drill-down for builtin chart cards (keyed by metric)
  const detailMetric = searchParams.get("detail")
  const detailBuiltinEntry = detailMetric
    ? Object.values(BUILTIN_CHART_SPECS).find((e) => e.spec.metric === detailMetric) ?? null
    : null

  // Drill-down for custom cards: ?detail=custom-<index>
  const customDetailMatch = detailMetric ? /^custom-(\d+)$/.exec(detailMetric) : null
  const customDetailIndex = customDetailMatch ? Number(customDetailMatch[1]) : null
  const customCards = activeCards.filter((c): c is Extract<LayoutCard, { kind: "custom" }> => c.kind === "custom")
  const detailCustomCard =
    customDetailIndex !== null && customDetailIndex < customCards.length
      ? customCards[customDetailIndex]
      : null

  function openBuiltinDetail(entry: { title: string; spec: ChartSpec }) {
    const next = new URLSearchParams(searchParams)
    next.set("detail", entry.spec.metric)
    next.set("range", entry.spec.range ?? "30d")
    next.delete("start")
    next.delete("end")
    setSearchParams(next)
  }

  function openCustomDetail(index: number) {
    const spec = customCards[index]?.spec
    const next = new URLSearchParams(searchParams)
    next.set("detail", `custom-${index}`)
    next.set("range", spec?.range ?? "30d")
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

  async function doSync() {
    setSyncing(true)
    try {
      await runSync()
      await queryClient.invalidateQueries()
    } finally {
      setSyncing(false)
    }
  }

  function enterEditMode() {
    setDraft([...effectiveCards])
    setSaveError(null)
    setEditMode(true)
  }

  function cancelEditMode() {
    setDraft(null)
    setEditMode(false)
    setSaveError(null)
  }

  async function doneEditMode() {
    if (draft === null) return
    try {
      await saveLayout(draft)
      await queryClient.invalidateQueries({ queryKey: ["layout"] })
      setDraft(null)
      setEditMode(false)
      setSaveError(null)
    } catch (err) {
      setSaveError(err instanceof Error ? err.message : "Save failed")
    }
  }

  function removeCard(index: number) {
    if (draft === null) return
    setDraft(draft.filter((_, i) => i !== index))
  }

  function addBuiltin(id: string) {
    if (draft === null) return
    setDraft([...draft, { kind: "builtin", id }])
  }

  function addCustomCard(chart: { title: string; spec: ChartSpec }) {
    if (draft === null) return
    setDraft([...draft, { kind: "custom", title: chart.title, spec: chart.spec }])
  }

  // Render a single builtin card by id. Returns null for unknown ids (silent skip).
  function renderBuiltin(id: string, cardIndex: number): React.ReactNode {
    const name = BUILTIN_CARDS.find((c) => c.id === id)?.name ?? id
    const removeBtn = editMode ? (
      <button
        type="button"
        className="absolute right-1 top-1 z-10 flex h-7 w-7 items-center justify-center rounded-full bg-[var(--color-surface)] text-xs leading-none shadow hover:opacity-80"
        aria-label={`Remove ${name}`}
        onClick={() => removeCard(cardIndex)}
      >
        ✕
      </button>
    ) : null

    const wrap = (content: React.ReactNode) => (
      <div key={`${id}-${cardIndex}`} className="relative">
        {removeBtn}
        {content}
      </div>
    )

    switch (id) {
      case "body_battery_hero":
        return wrap(
          <BodyBatteryHero
            value={summary.data?.body_battery ?? null}
            sparkline={summary.data?.body_battery_sparkline ?? []}
          />,
        )
      case "steps_tile":
        return wrap(
          <StatTile
            label="Steps today"
            value={summary.data?.steps ?? null}
            deltaPct={summary.data?.steps_delta_pct ?? null}
          />,
        )
      case "sleep_tile":
        return wrap(
          <StatTile
            label="Sleep last night"
            value={summary.data?.sleep_hours ? Number(summary.data.sleep_hours.toFixed(1)) : null}
            unit="h"
          />,
        )
      case "resting_hr_tile":
        return wrap(
          <StatTile
            label="Resting heart rate"
            value={summary.data?.resting_hr ?? null}
            unit="bpm"
          />,
        )
      case "vo2max_tile":
        return summary.data ? wrap(<Vo2MaxTile summary={summary.data} />) : null
      case "chart_steps":
      case "chart_sleep":
      case "chart_resting_hr":
      case "chart_training_load":
      case "chart_readiness":
      case "chart_vo2max":
      case "chart_hrv":
      case "chart_endurance": {
        const entry = BUILTIN_CHART_SPECS[id]
        if (!entry) return null
        return wrap(
          <ChartCard
            title={entry.title}
            spec={entry.spec}
            onOpen={() => openBuiltinDetail(entry)}
          />,
        )
      }
      case "goals":
        return wrap(<GoalsCard />)
      case "race_predictions":
        return wrap(<RacePredictions predictions={summary.data?.race_predictions ?? null} />)
      case "gear":
        // In normal mode, render GearCard (it returns null when there's no gear).
        // In edit mode, show a placeholder so the card is visible and removable.
        return wrap(
          editMode && !(gear.data && gear.data.gear.length > 0) ? (
            <div className={panelClass}>
              <p className="text-[11px] font-medium tracking-wider uppercase text-[var(--color-ink-muted)]">
                Gear
              </p>
            </div>
          ) : (
            <GearCard gear={gear.data?.gear ?? []} />
          ),
        )
      case "upcoming_races":
        // Same pattern as gear: the card returns null with no races, so edit
        // mode substitutes a placeholder to keep the card visible/removable.
        return wrap(
          editMode && !(races.data && races.data.races.length > 0) ? (
            <div className={panelClass}>
              <p className="text-[11px] font-medium tracking-wider uppercase text-[var(--color-ink-muted)]">
                Upcoming races
              </p>
            </div>
          ) : (
            <UpcomingRacesCard races={races.data?.races ?? []} />
          ),
        )
      case "recent_activities":
        return wrap(
          <section className={panelClass}>
            <h2 className="mb-2 text-sm font-semibold">Recent activities</h2>
            <ActivityList activities={activities.data?.activities ?? []} />
          </section>,
        )
      default:
        return null
    }
  }

  // Tile builtin ids (rendered in the tile grid)
  const TILE_IDS = new Set(["body_battery_hero", "steps_tile", "sleep_tile", "resting_hr_tile", "vo2max_tile"])
  // Chart builtin ids (rendered in the chart grid)
  const CHART_IDS = new Set(Object.keys(BUILTIN_CHART_SPECS))
  // Section builtin ids (rendered in the section grid)
  const SECTION_IDS = new Set(["goals", "race_predictions", "gear", "upcoming_races", "recent_activities"])

  // Group by kind: tiles first, then charts + custom cards, then sections.
  const tileCards = activeCards.filter(
    (c): c is Extract<LayoutCard, { kind: "builtin" }> => c.kind === "builtin" && TILE_IDS.has(c.id),
  )
  const chartAndCustomCards = activeCards.filter(
    (c) => (c.kind === "builtin" && CHART_IDS.has(c.id)) || c.kind === "custom",
  )
  const sectionCards = activeCards.filter(
    (c): c is Extract<LayoutCard, { kind: "builtin" }> => c.kind === "builtin" && SECTION_IDS.has(c.id),
  )

  // Current builtin ids in draft (for showing which are hidden in AddCardPanel)
  const draftBuiltinIds = new Set(
    (draft ?? effectiveCards).filter((c) => c.kind === "builtin").map((c) => c.id),
  )
  const hiddenBuiltins = BUILTIN_CARDS.filter((c) => !draftBuiltinIds.has(c.id))

  const syncAction = (
    <Button size="sm" onClick={doSync} disabled={syncing}>
      {syncing ? "Syncing…" : "Sync now"}
    </Button>
  )

  const editActions = editMode ? (
    <>
      <Button
        size="sm"
        variant="ghost"
        onClick={() => setAddPanelOpen(true)}
        aria-label="Add card"
      >
        Add card
      </Button>
      <Button size="sm" onClick={doneEditMode}>
        Done
      </Button>
      <Button size="sm" variant="ghost" onClick={cancelEditMode}>
        Cancel
      </Button>
    </>
  ) : (
    <Button size="sm" variant="ghost" onClick={enterEditMode} aria-label="Edit dashboard">
      Edit dashboard
    </Button>
  )

  const headerActions = (
    <>
      {syncAction}
      {editActions}
    </>
  )

  // Custom cards index is relative to the custom-only subset for URL keying
  let customCardCounter = 0

  return (
    <div className="min-h-screen">
      <AppHeader title={user.display_name ?? user.username} actions={headerActions} />

      {user.garmin_linked === false || user.last_sync_error ? (
        <div className={cn(panelClass, "mx-4 sm:mx-6 mt-4 p-3 text-sm")}>
          {user.garmin_linked
            ? `Last sync problem: ${user.last_sync_error}`
            : "Your Garmin account isn't linked yet."}{" "}
          <a className="underline" href="/setup">
            Reconnect Garmin
          </a>
        </div>
      ) : null}

      {saveError ? (
        <div className={cn(panelClass, "mx-4 sm:mx-6 mt-4 p-3 text-sm border-[var(--color-danger)] text-[var(--color-danger)]")}>
          {saveError}
        </div>
      ) : null}

      <main className="space-y-4 p-4 sm:p-6">
        {tileCards.length > 0 && (
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            {tileCards.map((card, i) => {
              const globalIndex = activeCards.indexOf(card)
              return renderBuiltin(card.id, globalIndex !== -1 ? globalIndex : i)
            })}
          </div>
        )}

        {chartAndCustomCards.length > 0 && (
          <div className="grid gap-3 lg:grid-cols-2">
            {chartAndCustomCards.map((card, i) => {
              if (card.kind === "builtin") {
                const globalIndex = activeCards.indexOf(card)
                return renderBuiltin(card.id, globalIndex !== -1 ? globalIndex : i)
              }
              // Custom card
              const customIndex = customCardCounter++
              const globalIndex = activeCards.indexOf(card)
              const name = card.title
              const removeBtn = editMode ? (
                <button
                  type="button"
                  className="absolute right-1 top-1 z-10 flex h-7 w-7 items-center justify-center rounded-full bg-[var(--color-surface)] text-xs leading-none shadow hover:opacity-80"
                  aria-label={`Remove ${name}`}
                  onClick={() => removeCard(globalIndex !== -1 ? globalIndex : i)}
                >
                  ✕
                </button>
              ) : null
              return (
                <div key={`custom-${customIndex}`} className="relative">
                  {removeBtn}
                  <ChartCard
                    title={card.title}
                    spec={card.spec}
                    onOpen={() => openCustomDetail(customIndex)}
                  />
                </div>
              )
            })}
          </div>
        )}

        {sectionCards.length > 0 && (
          <div className="grid gap-3 lg:grid-cols-2">
            {sectionCards.map((card, i) => {
              const globalIndex = activeCards.indexOf(card)
              return renderBuiltin(card.id, globalIndex !== -1 ? globalIndex : i)
            })}
          </div>
        )}
      </main>

      {addPanelOpen && (
        <AddCardPanel
          hidden={hiddenBuiltins}
          onAddBuiltin={addBuiltin}
          onAddCustom={addCustomCard}
          onClose={() => setAddPanelOpen(false)}
        />
      )}

      {detailBuiltinEntry ? (
        <DetailDialog
          open
          title={detailBuiltinEntry.title}
          spec={{ ...detailBuiltinEntry.spec, ...readRange(searchParams, detailBuiltinEntry.spec) }}
          onRangeChange={setDetailRange}
          onClose={closeDetail}
        />
      ) : null}

      {detailCustomCard ? (
        <DetailDialog
          open
          title={detailCustomCard.title}
          spec={{ ...detailCustomCard.spec, ...readRange(searchParams, detailCustomCard.spec) }}
          onRangeChange={setDetailRange}
          onClose={closeDetail}
        />
      ) : null}
    </div>
  )
}
