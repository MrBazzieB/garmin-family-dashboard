import { useEffect, useSyncExternalStore, type ReactNode } from "react"
import { useSearchParams } from "react-router"
import { DetailDialog, PRESETS, type RangePatch } from "@/components/DetailDialog"
import type { ChartSpec, DashboardChart } from "@/lib/api"
import { isISODate } from "@/lib/dates"

// A chart that can be opened in the drill-down dialog. `key` is what goes in
// `?detail=`; each page picks keys that stay stable across reloads.
export type DrillDownCard = { key: string; title: string; spec: ChartSpec }

const DRILL_DOWN_PARAMS = ["detail", "range", "start", "end"]

// The URL is user-editable and shareable, so nothing here is trusted. An
// invalid value degrades to the card's own default rather than reaching the
// API, which would answer 422. chart_spec.py validates again server-side.
export function readRange(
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

// The open chart, published for surfaces outside the page (the coach popup's
// page context). Only one page is mounted at a time, so one slot suffices.
let openChart: DashboardChart | null = null
const listeners = new Set<() => void>()

function publish(next: DashboardChart | null) {
  openChart = next
  for (const listener of listeners) listener()
}

function subscribe(listener: () => void) {
  listeners.add(listener)
  return () => listeners.delete(listener)
}

export function useOpenDrillDown(): DashboardChart | null {
  return useSyncExternalStore(subscribe, () => openChart)
}

// Owns drill-down state in the URL: which card is open, its validated range,
// and the open / close / change-range transitions.
export function useDrillDown(cards: DrillDownCard[]): {
  open: (key: string) => void
  dialog: ReactNode
} {
  const [searchParams, setSearchParams] = useSearchParams()
  const detail = searchParams.get("detail")
  const card = detail === null ? null : (cards.find((c) => c.key === detail) ?? null)
  const spec = card ? { ...card.spec, ...readRange(searchParams, card.spec) } : null

  const published = card && spec ? JSON.stringify({ title: card.title, spec }) : null
  useEffect(() => {
    if (published === null) return
    publish(JSON.parse(published) as DashboardChart)
    return () => publish(null)
  }, [published])

  function update(edit: (next: URLSearchParams) => void) {
    const next = new URLSearchParams(searchParams)
    edit(next)
    setSearchParams(next)
  }

  function open(key: string) {
    const target = cards.find((c) => c.key === key)
    update((next) => {
      next.set("detail", key)
      next.set("range", target?.spec.range ?? "30d")
      next.delete("start")
      next.delete("end")
    })
  }

  function close() {
    update((next) => {
      for (const param of DRILL_DOWN_PARAMS) next.delete(param)
    })
  }

  function setRange(patch: RangePatch) {
    update((next) => {
      next.set("range", patch.range ?? "30d")
      if (patch.range === "custom" && patch.start && patch.end) {
        next.set("start", patch.start)
        next.set("end", patch.end)
      } else {
        next.delete("start")
        next.delete("end")
      }
    })
  }

  const dialog =
    card && spec ? (
      <DetailDialog key={card.key} open title={card.title} spec={spec} onRangeChange={setRange} onClose={close} />
    ) : null

  return { open, dialog }
}
