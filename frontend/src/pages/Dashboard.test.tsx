import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { render, screen, waitFor } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { MemoryRouter, useLocation } from "react-router"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { fetchGear, fetchLayout, fetchRaces, fetchSummary, saveLayout, type User } from "@/lib/api"
import { ThemeProvider } from "@/lib/theme"
import Dashboard from "./Dashboard"

const fetchSeries = vi.fn(async () => ({
  series: [{ metric: "steps", label: "Steps", unit: "steps", points: [] }],
}))

vi.mock("@/lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api")>()
  return {
    ...actual,
    fetchSeries: (...args: unknown[]) => fetchSeries(...(args as [])),
    fetchSummary: vi.fn(async () => ({ date: "2026-07-25", steps: 1000 })),
    fetchActivities: vi.fn(async () => ({ activities: [] })),
    fetchGear: vi.fn(async () => ({ gear: [] })),
    fetchRaces: vi.fn(async () => ({ races: [] })),
    fetchGoals: vi.fn(async () => ({ goals: [] })),
    fetchCatalog: vi.fn(async () => ({ metrics: [] })),
    fetchCoachSettings: vi.fn(async () => ({
      provider: null,
      api_url: null,
      model: null,
      configured: false,
    })),
    runSync: vi.fn(async () => ({ days: 0, activities: 0, error: null })),
    logout: vi.fn(async () => ({ ok: true })),
    fetchLayout: vi.fn(async () => ({ cards: null })),
    saveLayout: vi.fn(async () => ({ cards: null })),
  }
})

const USER = { id: 1, username: "alice", garmin_linked: true } as User

// Renders the current URL search string into a data-testid so tests can assert
// the URL state directly, not just the query cache.
function LocationDisplay() {
  const { search } = useLocation()
  return <div data-testid="search">{search}</div>
}

function renderDashboard(url: string = "/") {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <ThemeProvider>
        <MemoryRouter initialEntries={[url]}>
          <Dashboard user={USER} />
          <LocationDisplay />
        </MemoryRouter>
      </ThemeProvider>
    </QueryClientProvider>,
  )
}

function allSpecsForMetric(metric: string): Record<string, unknown>[] {
  // mock.calls is typed as [][] (no params inferred), cast before indexing
  const calls = fetchSeries.mock.calls as unknown[][]
  return calls
    .map((c) => c[0] as Record<string, unknown>)
    .filter((s) => s?.metric === metric)
}

afterEach(() => vi.clearAllMocks())

describe("Dashboard drill-down URL state", () => {
  it("executes a custom range taken from the URL", async () => {
    // Shareable and reload-safe is the whole point of putting it in the URL.
    renderDashboard("/?detail=steps&range=custom&start=2026-07-01&end=2026-07-09")
    await waitFor(() => {
      const specs = allSpecsForMetric("steps")
      expect(
        specs.some((s) => s.range === "custom" && s.start === "2026-07-01" && s.end === "2026-07-09"),
      ).toBe(true)
    })
  })

  it("drops custom bounds when the user picks a preset", async () => {
    // The URL is the contract: start/end must not survive next to range=7d.
    // Observing the query cache is insufficient here — readRange's preset branch
    // also omits them, so only URL inspection proves setDetailRange deleted them.
    renderDashboard("/?detail=steps&range=custom&start=2026-07-01&end=2026-07-09")
    await userEvent.click(await screen.findByRole("button", { name: "7d" }))
    await waitFor(() => {
      const search = screen.getByTestId("search").textContent ?? ""
      expect(search).toContain("range=7d")
      expect(search).not.toContain("start")
      expect(search).not.toContain("end")
    })
  })

  it("falls back to the card default when custom bounds are missing or malformed", async () => {
    // Use resting_hr (default 90d) so the dialog's fallback spec is
    // distinguishable from every other card. When the code is correct the dialog
    // spec dedupes with the resting_hr ChartCard (both 90d) → one call. With a
    // broken fallback the dialog issues a separate call with a different range,
    // making every(range === "90d") false.
    renderDashboard("/?detail=resting_hr&range=custom&start=banana")
    await waitFor(() => {
      const specs = allSpecsForMetric("resting_hr")
      expect(specs.length).toBeGreaterThan(0)
      expect(specs.every((s) => s.range === "90d")).toBe(true)
    })
  })

  it("ignores an unknown range value", async () => {
    // Use resting_hr (default 90d) for the same mutation-resistance reason as
    // the malformed-bounds test above.
    renderDashboard("/?detail=resting_hr&range=banana")
    await waitFor(() => {
      const specs = allSpecsForMetric("resting_hr")
      expect(specs.length).toBeGreaterThan(0)
      expect(specs.every((s) => s.range === "90d")).toBe(true)
    })
  })

  it("refetches when a preset is chosen inside the dialog", async () => {
    // STATUS.md documents the URL as the source of truth; before this change
    // the dialog held range locally and the URL never moved.
    renderDashboard("/?detail=steps&range=30d")
    await waitFor(() => expect(fetchSeries).toHaveBeenCalled())
    await userEvent.click(await screen.findByRole("button", { name: "90d" }))
    await waitFor(() => {
      const specs = allSpecsForMetric("steps")
      expect(specs.some((s) => s.range === "90d")).toBe(true)
    })
  })

  it("falls back when start is after end (inverted range)", async () => {
    // The backend's custom_range_needs_bounds only checks both bounds are
    // present; an inverted range passes validation and returns a silently empty
    // chart. The start <= end guard must reject it. Use resting_hr (default 90d)
    // so a broken guard (passing range:custom through) produces a distinct call.
    renderDashboard("/?detail=resting_hr&range=custom&start=2026-07-09&end=2026-07-01")
    await waitFor(() => {
      const specs = allSpecsForMetric("resting_hr")
      expect(specs.length).toBeGreaterThan(0)
      expect(specs.every((s) => s.range === "90d")).toBe(true)
    })
  })

  it("openDetail strips stale start/end from the URL", async () => {
    // URL contract: start/end appear only alongside range=custom. A hand-edited
    // or truncated shared link may carry orphan bounds with no detail param.
    // When the user then clicks a card, openDetail must clean them out so the
    // URL never reads ?detail=steps&range=30d&start=…&end=….
    renderDashboard("/?start=2026-07-01&end=2026-07-09")
    await userEvent.click(await screen.findByRole("button", { name: /Steps — last 30 days/ }))
    await waitFor(() => {
      const search = screen.getByTestId("search").textContent ?? ""
      expect(search).toContain("detail=")
      expect(search).toContain("range=")
      expect(search).not.toContain("start")
      expect(search).not.toContain("end")
    })
  })
})

describe("Dashboard wiring — performance tiles", () => {
  it("renders gear name, race prediction time and VO2 max from live query data", async () => {
    // Covers: the gear/predictions grid row exists; gear.data?.gear is passed
    // (not gear=[]); summary.data?.race_predictions is passed (not null);
    // Vo2MaxTile receives summary.data (not undefined).
    vi.mocked(fetchSummary).mockResolvedValueOnce({
      date: "2026-07-25",
      steps: 1000,
      step_goal: null,
      sleep_hours: null,
      resting_hr: null,
      body_battery: null,
      body_battery_sparkline: [],
      steps_delta_pct: null,
      readiness_score: null,
      readiness_level: null,
      readiness_feedback: null,
      vo2_max: 48.5,
      vo2_max_measured_on: null,
      hrv_status: null,
      race_predictions: { timeHalfMarathon: 7252 },
    })
    vi.mocked(fetchGear).mockResolvedValueOnce({
      gear: [
        {
          gear_uuid: "g1",
          display_name: "OnCloud Flow",
          gear_type: "Shoes",
          status: "active",
          date_begin: "2025-01-01",
          date_end: null,
          total_distance: 494579,
          total_activities: 52,
          maximum_meters: 800000,
          needs_replacement: false,
        },
      ],
    })
    renderDashboard("/")
    await waitFor(() => {
      expect(screen.getByText("OnCloud Flow")).toBeInTheDocument()
      expect(screen.getByText("2:00:52")).toBeInTheDocument()
      expect(screen.getByText("48.5")).toBeInTheDocument()
    })
  })

  it("renders the upcoming races card when the API returns races", async () => {
    vi.mocked(fetchRaces).mockResolvedValueOnce({
      races: [
        {
          event_id: 1,
          name: "HYROX",
          date: "2099-08-15",
          location: "Cape Town",
          event_type: "other",
          target_value: 8,
          target_unit: "kilometer",
        },
      ],
    })
    renderDashboard()
    expect(await screen.findByText("HYROX")).toBeInTheDocument()
    expect(screen.getByText("Upcoming races")).toBeInTheDocument()
  })
})

// Coach gating and nav-menu entries are tested in AppHeader.test.tsx,
// which is now the authoritative test for those behaviors.

describe("Dashboard layout customization", () => {
  beforeEach(() => {
    vi.mocked(fetchLayout).mockResolvedValue({ cards: null })
    vi.mocked(saveLayout).mockResolvedValue({ cards: null })
  })

  it("renders the default cards when no layout is stored", async () => {
    renderDashboard()
    expect(await screen.findByText(/steps — last 30 days/i)).toBeInTheDocument()
    // In normal mode, empty gear → GearCard returns null; no "Gear" label visible.
    expect(screen.queryByText(/^gear$/i)).toBeNull()
  })

  it("shows gear placeholder in edit mode when gear is empty", async () => {
    renderDashboard()
    await screen.findByText(/steps — last 30 days/i)
    await userEvent.click(screen.getByRole("button", { name: /edit dashboard/i }))
    expect(screen.getByText(/^gear$/i)).toBeInTheDocument()
  })

  it("shows upcoming races placeholder in edit mode when races list is empty", async () => {
    vi.mocked(fetchRaces).mockResolvedValue({ races: [] })
    renderDashboard()
    await screen.findByText(/steps — last 30 days/i)
    await userEvent.click(screen.getByRole("button", { name: /edit dashboard/i }))
    expect(screen.getByText(/^upcoming races$/i)).toBeInTheDocument()
  })

  it("renders only the stored layout's cards", async () => {
    vi.mocked(fetchLayout).mockResolvedValue({
      cards: [
        { kind: "builtin", id: "steps_tile" },
        { kind: "custom", title: "My weight", spec: { metric: "weight_kg", range: "90d", chart: "line" } },
      ],
    })
    renderDashboard()
    expect(await screen.findByText("My weight")).toBeInTheDocument()
    expect(screen.queryByText(/gear/i)).toBeNull()
  })

  it("skips unknown builtin ids instead of crashing", async () => {
    vi.mocked(fetchLayout).mockResolvedValue({
      cards: [
        { kind: "builtin", id: "from_the_future" },
        { kind: "builtin", id: "steps_tile" },
      ],
    })
    renderDashboard()
    expect(await screen.findByText(/steps today/i)).toBeInTheDocument()
  })

  it("edit mode removes a card and saves the layout without it", async () => {
    renderDashboard()
    await screen.findByText(/steps — last 30 days/i)
    await userEvent.click(screen.getByRole("button", { name: /edit dashboard/i }))
    await userEvent.click(screen.getByRole("button", { name: /remove gear/i }))
    await userEvent.click(screen.getByRole("button", { name: /^done$/i }))
    await waitFor(() => expect(saveLayout).toHaveBeenCalled())
    const cards = vi.mocked(saveLayout).mock.calls[0][0]
    expect(cards.some((c) => c.kind === "builtin" && c.id === "gear")).toBe(false)
    expect(cards.some((c) => c.kind === "builtin" && c.id === "steps_tile")).toBe(true)
  })

  it("edit mode adds a hidden builtin card back", async () => {
    vi.mocked(fetchLayout).mockResolvedValue({
      cards: [{ kind: "builtin", id: "steps_tile" }],
    })
    renderDashboard()
    await screen.findByText(/steps today/i)
    await userEvent.click(screen.getByRole("button", { name: /edit dashboard/i }))
    await userEvent.click(screen.getByRole("button", { name: /add card/i }))
    await userEvent.click(await screen.findByRole("button", { name: /^gear$/i }))
    await userEvent.click(screen.getByRole("button", { name: /^done$/i }))
    await waitFor(() => expect(saveLayout).toHaveBeenCalled())
    const cards = vi.mocked(saveLayout).mock.calls[0][0]
    expect(cards.some((c) => c.kind === "builtin" && c.id === "gear")).toBe(true)
  })
})
