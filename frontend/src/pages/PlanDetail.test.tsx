import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { render, screen, waitFor } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { MemoryRouter, Route, Routes } from "react-router"
import { afterEach, describe, expect, it, vi } from "vitest"
import {
  ApiError,
  fetchCoachSettings,
  fetchPlan,
  setPlanState,
  suggestWorkouts,
  type Plan,
  type PlanTarget,
} from "@/lib/api"
import { ThemeProvider } from "@/lib/theme"
import PlanDetail from "@/pages/PlanDetail"

vi.mock("@/lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api")>()
  return {
    ...actual,
    fetchPlan: vi.fn(),
    suggestWorkouts: vi.fn(),
    setPlanState: vi.fn(),
    acceptPlan: vi.fn(),
    deletePlan: vi.fn(),
    fetchCoachSettings: vi.fn(async () => ({
      provider: "local",
      api_url: "http://x/v1",
      model: "m",
      configured: true, locked: false,
    })),
    fetchSeries: vi.fn(async () => ({ series: [] })),
    runSync: vi.fn(async () => ({ days: 0, activities: 0, error: null })),
    logout: vi.fn(async () => ({ ok: true })),
  }
})

const target = (over: Partial<PlanTarget>): PlanTarget => ({
  metric: "steps",
  label: "Steps",
  unit: "steps",
  comparison: "at_least",
  target: 40000,
  actual: 45000,
  progress_pct: 112.5,
  met: true,
  ...over,
})

const plan = (over: Partial<Plan>): Plan => ({
  id: 5,
  goal_id: 9,
  name: "5k build-up",
  rationale: "Base then build.",
  state: "active",
  start_date: "2026-08-03",
  end_date: "2026-08-16",
  created_at: "2026-07-31 12:00:00",
  current_week: 2,
  goal: {
    id: 9,
    metric: "steps",
    label: "Steps",
    unit: "steps",
    target: 70000,
    comparison: "at_least",
    period: "week",
    state: "active",
  },
  weeks: [
    {
      week: 1,
      start: "2026-08-03",
      end: "2026-08-09",
      current: false,
      targets: [target({})],
    },
    {
      week: 2,
      start: "2026-08-10",
      end: "2026-08-16",
      current: true,
      targets: [target({ actual: null, progress_pct: null, met: null })],
    },
  ],
  ...over,
})

function renderPage() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={qc}>
      <ThemeProvider>
        <MemoryRouter initialEntries={["/plans/5"]}>
          <Routes>
            <Route path="/plans/:id" element={<PlanDetail />} />
            <Route path="/login" element={<p>login page</p>} />
          </Routes>
        </MemoryRouter>
      </ThemeProvider>
    </QueryClientProvider>,
  )
}

afterEach(() => vi.clearAllMocks())

describe("PlanDetail", () => {
  it("renders header, rationale, and the week grid with met/no-data states", async () => {
    vi.mocked(fetchPlan).mockResolvedValueOnce(plan({}))
    renderPage()
    expect(await screen.findByText("5k build-up")).toBeInTheDocument()
    expect(screen.getByText("Base then build.")).toBeInTheDocument()
    expect(screen.getByText(/met/i)).toBeInTheDocument()
    expect(screen.getByText(/no data yet/i)).toBeInTheDocument()
    // Current week is visibly marked.
    expect(screen.getByText(/week 2/i).closest("[data-current]")).toBeTruthy()
  })

  it("suggests workouts for the current week when the coach is configured", async () => {
    vi.mocked(fetchPlan).mockResolvedValueOnce(plan({}))
    vi.mocked(suggestWorkouts).mockResolvedValueOnce({ suggestion: "- Tuesday: intervals" })
    renderPage()
    await userEvent.click(
      await screen.findByRole("button", { name: /suggest workouts/i }),
    )
    await waitFor(() => expect(suggestWorkouts).toHaveBeenCalledWith(5, 2))
    expect(await screen.findByText(/tuesday: intervals/i)).toBeInTheDocument()
  })

  it("hides suggest-workouts when the coach is unconfigured", async () => {
    vi.mocked(fetchCoachSettings).mockResolvedValue({
      provider: null,
      api_url: null,
      model: null,
      configured: false, locked: false,
    })
    vi.mocked(fetchPlan).mockResolvedValueOnce(plan({}))
    renderPage()
    await screen.findByText("5k build-up")
    expect(
      screen.queryByRole("button", { name: /suggest workouts/i }),
    ).not.toBeInTheDocument()
  })

  it("renders a proposed plan with Accept and Discard", async () => {
    vi.mocked(fetchPlan).mockResolvedValueOnce(plan({ state: "proposed", current_week: null }))
    renderPage()
    expect(await screen.findByRole("button", { name: "Accept" })).toBeInTheDocument()
    expect(screen.getByRole("button", { name: "Discard" })).toBeInTheDocument()
    expect(screen.getByText(/refine it in the coach chat/i)).toBeInTheDocument()
  })

  it("renders completed plans read-only with their final record", async () => {
    vi.mocked(fetchPlan).mockResolvedValueOnce(plan({ state: "completed", current_week: null }))
    renderPage()
    await screen.findByText("5k build-up")
    expect(screen.getByText(/completed/i)).toBeInTheDocument()
    expect(screen.queryByRole("button", { name: /suggest workouts/i })).not.toBeInTheDocument()
    expect(screen.queryByRole("button", { name: /mark completed|abandon/i })).not.toBeInTheDocument()
  })

  it("offers Mark completed / Abandon on an active plan", async () => {
    vi.mocked(fetchPlan).mockResolvedValueOnce(plan({}))
    vi.mocked(setPlanState).mockResolvedValueOnce(plan({ state: "completed" }))
    renderPage()
    await userEvent.click(await screen.findByRole("button", { name: /mark completed/i }))
    await waitFor(() => expect(setPlanState).toHaveBeenCalledWith(5, "completed"))
  })

  it("shows a not-found state on 404", async () => {
    vi.mocked(fetchPlan).mockRejectedValueOnce(new ApiError(404, "Plan not found"))
    renderPage()
    expect(await screen.findByText(/plan not found/i)).toBeInTheDocument()
    expect(screen.queryByText(/something went wrong/i)).not.toBeInTheDocument()
  })

  it("shows generic error copy on 500, not not-found", async () => {
    vi.mocked(fetchPlan).mockRejectedValueOnce(new ApiError(500, "Internal Server Error"))
    renderPage()
    expect(await screen.findByText(/something went wrong loading this plan/i)).toBeInTheDocument()
    expect(screen.queryByText(/plan not found/i)).not.toBeInTheDocument()
  })
})
