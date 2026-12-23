import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { render, waitFor } from "@testing-library/react"
import { MemoryRouter } from "react-router"
import { describe, expect, it, vi } from "vitest"
import type { Summary } from "@/lib/api"
import { toISODate } from "@/lib/dates"
import {
  BUILTIN_CARD_IDS,
  BUILTIN_CARDS,
  BUILTIN_CHARTS,
  CARD_GROUPS,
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
    fetchToday: vi.fn(async () => ({
      date: "2026-07-25",
      headline: "A steady day",
      summary: "",
      tone: "info",
      signals: [],
      sleep: null,
      insights: [],
    })),
    fetchJournal: vi.fn(async () => ({ entries: [], tag_choices: [] })),
    refreshFamily: vi.fn(async () => ({ in_family: false })),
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
  it("renders something for every card", async () => {
    for (const id of BUILTIN_CARD_IDS) {
      const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
      const { container, unmount } = render(
        <QueryClientProvider client={client}>
          <MemoryRouter>{builtinCard(id)!.render(ctx())}</MemoryRouter>
        </QueryClientProvider>,
      )
      await waitFor(() => expect(container.textContent, id).not.toBe(""))
      unmount()
    }
  })

  it("places every card of the default layout in a group", () => {
    const groups = groupLayout(DEFAULT_LAYOUT)
    const placed = CARD_GROUPS.flatMap((group) => groups[group])
    expect(placed).toHaveLength(BUILTIN_CARD_IDS.length)
  })

  it("derives the default layout from the registry in registry order", () => {
    expect(DEFAULT_LAYOUT).toEqual(BUILTIN_CARD_IDS.map((id) => ({ kind: "builtin", id })))
    expect(BUILTIN_CARDS.map((c) => c.id)).toEqual(BUILTIN_CARD_IDS)
    // Pinned so a reorder of the registry is a deliberate change.
    expect(BUILTIN_CARD_IDS).toEqual([
      "today",
      "body_battery_hero",
      "steps_tile",
      "sleep_tile",
      "resting_hr_tile",
      "vo2max_tile",
      "goals",
      "journal",
      "family",
      "chart_steps",
      "chart_sleep",
      "chart_resting_hr",
      "chart_training_load",
      "chart_readiness",
      "chart_vo2max",
      "chart_hrv",
      "chart_endurance",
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

  it("doesn't call an earlier day's numbers today's", () => {
    const tiles = (date: string) =>
      render(
        <>
          {builtinCard("steps_tile")!.render(ctx({ summary: { ...SUMMARY, date } }))}
          {builtinCard("sleep_tile")!.render(ctx({ summary: { ...SUMMARY, sleep_date: date } }))}
        </>,
      )
    const old = tiles("2020-03-04")
    expect(old.getByText("Steps, 4 Mar 2020")).toBeInTheDocument()
    expect(old.getByText("Sleep, 4 Mar 2020")).toBeInTheDocument()
    old.unmount()
    const today = tiles(toISODate(new Date()))
    expect(today.getByText("Steps today")).toBeInTheDocument()
    expect(today.getByText("Sleep last night")).toBeInTheDocument()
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
    expect(groups.highlight.map((p) => p.index)).toEqual([1])
  })

  it("lists builtin cards missing from the layout as hidden", () => {
    const hidden = hiddenBuiltins(DEFAULT_LAYOUT.filter((c) => c.kind === "builtin" && c.id !== "gear"))
    expect(hidden).toEqual([{ id: "gear", name: "Gear" }])
  })
})
