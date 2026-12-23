import { useQuery, useQueryClient } from "@tanstack/react-query"
import { useState, type ReactNode } from "react"
import { AddCardPanel } from "@/components/AddCardPanel"
import { AppHeader } from "@/components/AppHeader"
import {
  BUILTIN_CHARTS,
  CARD_GROUPS,
  DEFAULT_LAYOUT,
  builtinCard,
  groupLayout,
  hiddenBuiltins,
  type CardContext,
  type CardGroup,
  type PlacedCard,
} from "@/components/builtinCards"
import { ChartCard } from "@/components/ChartCard"
import { FirstSyncNotice, SyncControl } from "@/components/SyncControl"
import { Button } from "@/components/ui/button"
import {
  fetchActivities,
  fetchGear,
  fetchLayout,
  fetchRaces,
  fetchSummary,
  saveLayout,
  type ChartSpec,
  type LayoutCard,
  type User,
} from "@/lib/api"
import { useDrillDown, type DrillDownCard } from "@/lib/drillDown"
import { cn } from "@/lib/utils"
import { panelClass } from "@/components/Panel"

// Cards of very different heights flow down two columns, so a short one never
// leaves a hole beside a tall one.
const FLOWING = "gap-3 lg:columns-2 *:break-inside-avoid *:not-last:mb-3"

const GROUP_CLASS: Record<CardGroup, string> = {
  banner: "space-y-3",
  tile: "grid grid-cols-2 gap-3 lg:grid-cols-[repeat(auto-fit,minmax(190px,1fr))] *:*:last:h-full",
  highlight: FLOWING,
  chart: "grid gap-3 lg:grid-cols-2",
  section: FLOWING,
}

export default function Dashboard({ user }: { user: User }) {
  const queryClient = useQueryClient()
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

  // Builtin charts drill down keyed by metric; custom cards by their position
  // among custom cards (`custom-<n>`), since titles and metrics can repeat.
  const customKeys = new Map<number, string>()
  const drillDownCards: DrillDownCard[] = BUILTIN_CHARTS.map((c) => ({ key: c.spec.metric, ...c }))
  activeCards.forEach((card, index) => {
    if (card.kind !== "custom") return
    const key = `custom-${customKeys.size}`
    customKeys.set(index, key)
    drillDownCards.push({ key, title: card.title, spec: card.spec })
  })
  const drillDown = useDrillDown(drillDownCards)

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

  const ctx: CardContext = {
    summary: summary.data,
    activities: activities.data?.activities ?? [],
    gear: gear.data?.gear ?? [],
    races: races.data?.races ?? [],
    editMode,
    openDetail: drillDown.open,
  }

  const groups = groupLayout(activeCards)

  function renderCard({ card, index }: PlacedCard): ReactNode {
    let name: string
    let content: ReactNode
    if (card.kind === "custom") {
      name = card.title
      content = (
        <ChartCard
          title={card.title}
          spec={card.spec}
          onOpen={() => drillDown.open(customKeys.get(index)!)}
        />
      )
    } else {
      const def = builtinCard(card.id)
      if (!def) return null
      name = def.name
      content = def.render(ctx)
    }
    if (content === null) return null
    return (
      <div key={`${card.kind === "custom" ? "custom" : card.id}-${index}`} className="relative">
        {editMode ? (
          <button
            type="button"
            className="absolute right-1 top-1 z-10 flex h-7 w-7 items-center justify-center rounded-full bg-[var(--color-surface)] text-xs leading-none shadow hover:opacity-80"
            aria-label={`Remove ${name}`}
            onClick={() => removeCard(index)}
          >
            ✕
          </button>
        ) : null}
        {content}
      </div>
    )
  }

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
      <SyncControl />
      {editActions}
    </>
  )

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

      <FirstSyncNotice />

      {saveError ? (
        <div className={cn(panelClass, "mx-4 sm:mx-6 mt-4 p-3 text-sm border-[var(--color-danger)] text-[var(--color-danger)]")}>
          {saveError}
        </div>
      ) : null}

      <main className="space-y-4 p-4 sm:p-6">
        {CARD_GROUPS.map((group) =>
          groups[group].length > 0 ? (
            <div key={group} className={GROUP_CLASS[group]}>
              {groups[group].map(renderCard)}
            </div>
          ) : null,
        )}
      </main>

      {addPanelOpen && (
        <AddCardPanel
          hidden={hiddenBuiltins(draft ?? effectiveCards)}
          onAddBuiltin={addBuiltin}
          onAddCustom={addCustomCard}
          onClose={() => setAddPanelOpen(false)}
        />
      )}

      {drillDown.dialog}
    </div>
  )
}
