import type { ReactNode } from "react"
import { ActivityList } from "@/components/ActivityList"
import { BodyBatteryHero } from "@/components/BodyBatteryHero"
import { ChartCard } from "@/components/ChartCard"
import { GearCard } from "@/components/GearCard"
import { GoalsCard } from "@/components/GoalsCard"
import { panelClass } from "@/components/Panel"
import { RacePredictions } from "@/components/RacePredictions"
import { StatTile } from "@/components/StatTile"
import { UpcomingRacesCard } from "@/components/UpcomingRacesCard"
import { Vo2MaxTile } from "@/components/Vo2MaxTile"
import type { Activity, ChartSpec, GearItem, LayoutCard, RaceEvent, Summary } from "@/lib/api"

// Everything a builtin card may read when rendering on the main dashboard.
export type CardContext = {
  summary: Summary | undefined
  activities: Activity[]
  gear: GearItem[]
  races: RaceEvent[]
  editMode: boolean
  openDetail: (key: string) => void
}

export type CardGroup = "tile" | "chart" | "section"

type TileOrSection = {
  name: string
  group: "tile" | "section"
  render: (ctx: CardContext) => ReactNode
}

type Chart = {
  name: string
  group: "chart"
  title: string
  spec: ChartSpec
  render: (ctx: CardContext) => ReactNode
}

export type BuiltinCard = TileOrSection | Chart

// Builtin chart cards drill down keyed by metric (`?detail=steps`), so links
// shared before the registry existed still open the same chart.
function chart(name: string, title: string, spec: ChartSpec): Chart {
  return {
    name,
    group: "chart",
    title,
    spec,
    render: (ctx) => <ChartCard title={title} spec={spec} onOpen={() => ctx.openDetail(spec.metric)} />,
  }
}

// Cards that render nothing without data still need a visible, removable
// body in edit mode.
function EditPlaceholder({ label }: { label: string }) {
  return (
    <div className={panelClass}>
      <p className="text-[11px] font-medium tracking-wider uppercase text-[var(--color-ink-muted)]">
        {label}
      </p>
    </div>
  )
}

// The single definition of every builtin card. Key order is the default
// layout order.
const REGISTRY = {
  body_battery_hero: {
    name: "Body Battery",
    group: "tile",
    render: ({ summary }) => (
      <BodyBatteryHero
        value={summary?.body_battery ?? null}
        sparkline={summary?.body_battery_sparkline ?? []}
      />
    ),
  },
  steps_tile: {
    name: "Steps today",
    group: "tile",
    render: ({ summary }) => (
      <StatTile
        label="Steps today"
        value={summary?.steps ?? null}
        deltaPct={summary?.steps_delta_pct ?? null}
      />
    ),
  },
  sleep_tile: {
    name: "Sleep last night",
    group: "tile",
    render: ({ summary }) => (
      <StatTile
        label="Sleep last night"
        value={summary?.sleep_hours ? Number(summary.sleep_hours.toFixed(1)) : null}
        unit="h"
      />
    ),
  },
  resting_hr_tile: {
    name: "Resting heart rate",
    group: "tile",
    render: ({ summary }) => (
      <StatTile label="Resting heart rate" value={summary?.resting_hr ?? null} unit="bpm" />
    ),
  },
  vo2max_tile: {
    name: "VO2 max",
    group: "tile",
    render: ({ summary }) => (summary ? <Vo2MaxTile summary={summary} /> : null),
  },
  chart_steps: chart("Steps chart", "Steps — last 30 days", { metric: "steps", range: "30d", chart: "bar" }),
  chart_sleep: chart("Sleep chart", "Sleep — last 30 days", { metric: "sleep_hours", range: "30d", chart: "line" }),
  chart_resting_hr: chart("Resting HR chart", "Resting heart rate — 90 days", { metric: "resting_hr", range: "90d", chart: "line" }),
  chart_training_load: chart("Training load chart", "Training load — 30 days", { metric: "training_load", range: "30d", chart: "bar" }),
  chart_readiness: chart("Training readiness chart", "Training readiness — 30 days", { metric: "training_readiness", range: "30d", chart: "line" }),
  chart_vo2max: chart("VO2 max chart", "VO2 max — 1 year", { metric: "vo2_max", range: "1y", chart: "line" }),
  chart_hrv: chart("HRV chart", "HRV overnight — 30 days", { metric: "hrv_last_night", range: "30d", chart: "line" }),
  chart_endurance: chart("Endurance score chart", "Endurance score — 90 days", { metric: "endurance_score", range: "90d", chart: "line" }),
  goals: {
    name: "Goals",
    group: "section",
    render: () => <GoalsCard />,
  },
  race_predictions: {
    name: "Race predictions",
    group: "section",
    render: ({ summary }) => <RacePredictions predictions={summary?.race_predictions ?? null} />,
  },
  gear: {
    name: "Gear",
    group: "section",
    render: ({ gear, editMode }) =>
      editMode && gear.length === 0 ? <EditPlaceholder label="Gear" /> : <GearCard gear={gear} />,
  },
  upcoming_races: {
    name: "Upcoming races",
    group: "section",
    render: ({ races, editMode }) =>
      editMode && races.length === 0 ? (
        <EditPlaceholder label="Upcoming races" />
      ) : (
        <UpcomingRacesCard races={races} />
      ),
  },
  recent_activities: {
    name: "Recent activities",
    group: "section",
    render: ({ activities }) => (
      <section className={panelClass}>
        <h2 className="mb-2 text-sm font-semibold">Recent activities</h2>
        <ActivityList activities={activities} />
      </section>
    ),
  },
} satisfies Record<string, BuiltinCard>

export type BuiltinCardId = keyof typeof REGISTRY

const CARDS: Record<BuiltinCardId, BuiltinCard> = REGISTRY

export const BUILTIN_CARD_IDS = Object.keys(CARDS) as BuiltinCardId[]

// Stored layouts may carry ids from another version of the app; those are
// skipped rather than crashing.
export function builtinCard(id: string): BuiltinCard | null {
  return Object.hasOwn(CARDS, id) ? CARDS[id as BuiltinCardId] : null
}

export const BUILTIN_CARDS: { id: BuiltinCardId; name: string }[] = BUILTIN_CARD_IDS.map((id) => ({
  id,
  name: CARDS[id].name,
}))

export const DEFAULT_LAYOUT: LayoutCard[] = BUILTIN_CARD_IDS.map((id) => ({ kind: "builtin", id }))

export const BUILTIN_CHARTS: { title: string; spec: ChartSpec }[] = BUILTIN_CARD_IDS.flatMap((id) => {
  const card = CARDS[id]
  return card.group === "chart" ? [{ title: card.title, spec: card.spec }] : []
})

export type PlacedCard = { card: LayoutCard; index: number }

// Tiles first, then builtin charts mixed with custom cards, then sections.
// `index` is the card's position in the layout, so edits address the right
// entry even when a card appears twice.
export function groupLayout(cards: LayoutCard[]): Record<CardGroup, PlacedCard[]> {
  const groups: Record<CardGroup, PlacedCard[]> = { tile: [], chart: [], section: [] }
  cards.forEach((card, index) => {
    if (card.kind === "custom") {
      groups.chart.push({ card, index })
      return
    }
    const def = builtinCard(card.id)
    if (def) groups[def.group].push({ card, index })
  })
  return groups
}

// Builtin cards not in the layout, offered by the Add card panel.
export function hiddenBuiltins(cards: LayoutCard[]): { id: BuiltinCardId; name: string }[] {
  const present = new Set(cards.filter((c) => c.kind === "builtin").map((c) => c.id))
  return BUILTIN_CARDS.filter((c) => !present.has(c.id))
}
