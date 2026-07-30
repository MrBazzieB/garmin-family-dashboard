import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { render, screen, waitFor } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { MemoryRouter, useLocation } from "react-router"
import { afterEach, describe, expect, it, vi } from "vitest"
import { fetchCoachSettings, fetchGear, fetchSummary, type User } from "@/lib/api"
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
    fetchGoals: vi.fn(async () => ({ goals: [] })),
    fetchCatalog: vi.fn(async () => ({ metrics: [] })),
    fetchCoachSettings: vi.fn(async () => ({
      provider: null,
      api_url: null,
      model: null,
      configured: false,
    })),
  }
})

const USER = { id: 1, username: "alice", garmin_linked: true } as User

// Renders the current URL search string into a data-testid so tests can assert
// the URL state directly, not just the query cache.
function LocationDisplay() {
  const { search } = useLocation()
  return <div data-testid="search">{search}</div>
}

function renderDashboard(url: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[url]}>
        <Dashboard user={USER} />
        <LocationDisplay />
      </MemoryRouter>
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
})

describe("Dashboard nav links", () => {
  it("Settings link is always present", async () => {
    renderDashboard("/")
    expect(await screen.findByRole("link", { name: /settings/i })).toBeInTheDocument()
  })

  it("Coach link is present when coach is configured", async () => {
    vi.mocked(fetchCoachSettings).mockResolvedValue({
      provider: "anthropic",
      api_url: "https://api.anthropic.com",
      model: "claude-opus-5",
      configured: true,
    })
    renderDashboard("/")
    expect(await screen.findByRole("link", { name: /coach/i })).toBeInTheDocument()
  })

  it("Coach link is absent when coach is unconfigured", async () => {
    vi.mocked(fetchCoachSettings).mockResolvedValue({
      provider: null,
      api_url: null,
      model: null,
      configured: false,
    })
    renderDashboard("/")
    // Wait for the Settings link to appear (coach query settled), then verify no Coach link.
    await screen.findByRole("link", { name: /settings/i })
    expect(screen.queryByRole("link", { name: /coach/i })).not.toBeInTheDocument()
  })

  it("Coach link is absent and Settings link is present when fetchCoachSettings rejects", async () => {
    vi.mocked(fetchCoachSettings).mockRejectedValue(new Error("network error"))
    renderDashboard("/")
    // Settings link must always appear even when the coach query errors.
    await screen.findByRole("link", { name: /settings/i })
    expect(screen.queryByRole("link", { name: /coach/i })).not.toBeInTheDocument()
  })
})
