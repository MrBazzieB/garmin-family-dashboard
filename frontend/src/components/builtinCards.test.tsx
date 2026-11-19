import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { render } from "@testing-library/react"
import { MemoryRouter } from "react-router"
import { describe, expect, it, vi } from "vitest"
import type { Summary } from "@/lib/api"
import {
  BUILTIN_CARD_IDS,
  BUILTIN_CARDS,
  BUILTIN_CHARTS,
  DEFAULT_LAYOUT,
  builtinCard,
  groupLayout,
  hiddenBuiltins,
  type CardContext,
} from "./builtinCards"

vi.mock("@/lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api")>()
  return {
    ...actual,
    fetchSeries: vi.fn(async () => ({ series: [] })),
    fetchGoals: vi.fn(async () => ({ goals: [] })),
    fetchPlans: vi.fn(async () => ({ plans: [] })),
    fetchCatalog: vi.fn(async () => ({ metrics: [] })),
  }
})

const SUMMARY = {
  date: "2026-07-25",
  steps: 1000,
  body_battery_sparkline: [],
  race_predictions: { time5K: 1500 },
} as unknown as Summary

const ctx = (over: Partial<CardContext> = {}): CardContext => ({
  summary: SUMMARY,
  activities: [],
  gear: [],
  races: [],
  editMode: true,
  openDetail: () => {},
  ...over,
})

describe("builtin card registry", () => {
  it("renders something for every card", () => {
    for (const id of BUILTIN_CARD_IDS) {
      const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
      const { container, unmount } = render(
        <QueryClientProvider client={client}>
          <MemoryRouter>{builtinCard(id)!.render(ctx())}</MemoryRouter>
        </QueryClientProvider>,
      )
      expect(container.textContent, id).not.toBe("")
      unmount()
    }
  })

  it("places every card of the default layout in a group", () => {
    const groups = groupLayout(DEFAULT_LAYOUT)
    const placed = [...groups.tile, ...groups.chart, ...groups.section]
    expect(placed).toHaveLength(BUILTIN_CARD_IDS.length)
  })

  it("derives the default layout from the registry in registry order", () => {
    expect(DEFAULT_LAYOUT).toEqual(BUILTIN_CARD_IDS.map((id) => ({ kind: "builtin", id })))
    expect(BUILTIN_CARDS.map((c) => c.id)).toEqual(BUILTIN_CARD_IDS)
    // Pinned so a reorder of the registry is a deliberate change.
    expect(BUILTIN_CARD_IDS).toEqual([
      "body_battery_hero",
      "steps_tile",
      "sleep_tile",
      "resting_hr_tile",
      "vo2max_tile",
      "chart_steps",
      "chart_sleep",
      "chart_resting_hr",
      "chart_training_load",
      "chart_readiness",
      "chart_vo2max",
      "chart_hrv",
      "chart_endurance",
      "goals",
      "race_predictions",
      "gear",
      "upcoming_races",
      "recent_activities",
    ])
  })

  it("gives builtin charts distinct metrics, since drill-down is keyed by metric", () => {
    const metrics = BUILTIN_CHARTS.map((c) => c.spec.metric)
    expect(new Set(metrics).size).toBe(metrics.length)
  })

  it("chart cards open the drill-down by metric", () => {
    const openDetail = vi.fn()
    const client = new QueryClient()
    const { getByRole } = render(
      <QueryClientProvider client={client}>
        {builtinCard("chart_resting_hr")!.render(ctx({ openDetail }))}
      </QueryClientProvider>,
    )
    getByRole("button").click()
    expect(openDetail).toHaveBeenCalledWith("resting_hr")
  })

  it("skips unknown ids and keeps layout positions", () => {
    expect(builtinCard("from_the_future")).toBeNull()
    expect(builtinCard("toString")).toBeNull()
    const groups = groupLayout([
      { kind: "builtin", id: "from_the_future" },
      { kind: "builtin", id: "goals" },
      { kind: "custom", title: "Weight", spec: { metric: "weight_kg" } },
      { kind: "builtin", id: "steps_tile" },
    ])
    expect(groups.tile.map((p) => p.index)).toEqual([3])
    expect(groups.chart.map((p) => p.index)).toEqual([2])
    expect(groups.section.map((p) => p.index)).toEqual([1])
  })

  it("lists builtin cards missing from the layout as hidden", () => {
    const hidden = hiddenBuiltins(DEFAULT_LAYOUT.filter((c) => c.kind === "builtin" && c.id !== "gear"))
    expect(hidden).toEqual([{ id: "gear", name: "Gear" }])
  })
})
