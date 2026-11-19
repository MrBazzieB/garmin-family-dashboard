import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { render, screen, waitFor } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { MemoryRouter } from "react-router"
import { afterEach, describe, expect, it, vi } from "vitest"
import {
  acceptPlan,
  archiveGoal,
  createGoal,
  deletePlan,
  fetchGoals,
  fetchPlans,
  updateGoal,
  type Goal,
  type Plan,
  type PlanListItem,
} from "@/lib/api"
import { GoalsCard } from "./GoalsCard"

vi.mock("@/lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api")>()
  return {
    ...actual,
    fetchGoals: vi.fn(async () => ({ goals: [] })),
    fetchPlans: vi.fn(async () => ({ plans: [] })),
    fetchCatalog: vi.fn(async () => ({
      metrics: [
        { name: "steps", label: "Steps", unit: "steps", table: "daily_summary" },
        { name: "resting_hr", label: "Resting heart rate", unit: "bpm", table: "daily_summary" },
      ],
    })),
    createGoal: vi.fn(async () => ({}) as Goal),
    updateGoal: vi.fn(async () => ({}) as Goal),
    archiveGoal: vi.fn(async () => ({ ok: true })),
    acceptPlan: vi.fn(async () => ({}) as Plan),
    deletePlan: vi.fn(async () => ({ ok: true })),
  }
})

const goal = (over: Partial<Goal>): Goal => ({
  id: 1,
  metric: "steps",
  label: "Steps",
  unit: "steps",
  target: 10000,
  comparison: "at_least",
  period: "week",
  start_date: null,
  end_date: null,
  source: "user",
  state: "active",
  created_at: "2026-07-30 12:00:00",
  window_start: "2026-07-27",
  window_end: "2026-08-02",
  current_value: 4000,
  progress_pct: 40,
  achieved: false,
  plan_id: null,
  plan_state: null,
  ...over,
})

function renderCard() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <MemoryRouter>
      <QueryClientProvider client={client}>
        <GoalsCard />
      </QueryClientProvider>
    </MemoryRouter>,
  )
}

afterEach(() => vi.clearAllMocks())

describe("GoalsCard", () => {
  it("renders a goal at 0% sanely", async () => {
    vi.mocked(fetchGoals).mockResolvedValueOnce({
      goals: [goal({ current_value: 0, progress_pct: 0 })],
    })
    renderCard()
    const bar = await screen.findByRole("progressbar")
    expect(bar).toHaveAttribute("aria-valuenow", "0")
    expect(screen.getByText(/0%/)).toBeInTheDocument()
    expect(screen.queryByText(/NaN/)).not.toBeInTheDocument()
  })

  it("renders an over-100% goal with the true percentage and a capped bar", async () => {
    vi.mocked(fetchGoals).mockResolvedValueOnce({
      goals: [goal({ current_value: 15000, progress_pct: 150, achieved: true })],
    })
    renderCard()
    const bar = await screen.findByRole("progressbar")
    // aria carries the truth; the visual fill is clamped to the track.
    expect(bar).toHaveAttribute("aria-valuenow", "150")
    const fill = bar.querySelector("div")
    expect(fill).not.toBeNull()
    expect(fill!.style.width).toBe("100%")
    expect(screen.getByText(/150%/)).toBeInTheDocument()
  })

  it("shows no-data goals as awaiting data, not 0%", async () => {
    vi.mocked(fetchGoals).mockResolvedValueOnce({
      goals: [goal({ current_value: null, progress_pct: null })],
    })
    renderCard()
    expect(await screen.findByText(/no data yet/i)).toBeInTheDocument()
    expect(screen.queryByText(/0%/)).not.toBeInTheDocument()
  })

  it("renders an at_most goal that is under target as on track", async () => {
    vi.mocked(fetchGoals).mockResolvedValueOnce({
      goals: [
        goal({
          metric: "resting_hr",
          label: "Resting heart rate",
          unit: "bpm",
          target: 52,
          comparison: "at_most",
          current_value: 50,
          progress_pct: 96.2,
          achieved: true,
        }),
      ],
    })
    renderCard()
    expect(await screen.findByText(/on track/i)).toBeInTheDocument()
    expect(screen.getByText(/≤/)).toBeInTheDocument()
  })

  it("renders an at_most goal over target as over, never as success", async () => {
    // Direction matters: 105% on an at_most goal is a miss, not an achievement.
    vi.mocked(fetchGoals).mockResolvedValueOnce({
      goals: [
        goal({
          metric: "resting_hr",
          label: "Resting heart rate",
          unit: "bpm",
          target: 52,
          comparison: "at_most",
          current_value: 55,
          progress_pct: 105.8,
          achieved: false,
        }),
      ],
    })
    renderCard()
    expect(await screen.findByText(/over/i)).toBeInTheDocument()
    expect(screen.queryByText(/on track/i)).not.toBeInTheDocument()
  })

  it("renders a proposed goal with Accept and Discard and no progress bar", async () => {
    vi.mocked(fetchGoals).mockResolvedValueOnce({
      goals: [
        goal({ source: "coach", state: "proposed", current_value: null, progress_pct: null }),
      ],
    })
    renderCard()
    expect(await screen.findByRole("button", { name: /accept/i })).toBeInTheDocument()
    expect(screen.getByRole("button", { name: /discard/i })).toBeInTheDocument()
    expect(screen.queryByRole("progressbar")).not.toBeInTheDocument()
  })

  it("accepting a proposed goal PATCHes state to active", async () => {
    vi.mocked(fetchGoals).mockResolvedValueOnce({
      goals: [goal({ id: 7, source: "coach", state: "proposed", progress_pct: null })],
    })
    renderCard()
    await userEvent.click(await screen.findByRole("button", { name: /accept/i }))
    await waitFor(() => expect(updateGoal).toHaveBeenCalledWith(7, { state: "active" }))
  })

  it("discarding a proposed goal archives it", async () => {
    vi.mocked(fetchGoals).mockResolvedValueOnce({
      goals: [goal({ id: 7, source: "coach", state: "proposed", progress_pct: null })],
    })
    renderCard()
    await userEvent.click(await screen.findByRole("button", { name: /discard/i }))
    await waitFor(() => expect(archiveGoal).toHaveBeenCalledWith(7))
  })

  it("creates a goal from the form", async () => {
    renderCard()
    await userEvent.click(await screen.findByRole("button", { name: /new goal/i }))
    await userEvent.selectOptions(await screen.findByLabelText(/metric/i), "resting_hr")
    await userEvent.selectOptions(screen.getByLabelText(/direction/i), "at_most")
    await userEvent.selectOptions(screen.getByLabelText(/period/i), "month")
    const target = screen.getByLabelText(/target/i)
    await userEvent.clear(target)
    await userEvent.type(target, "52")
    await userEvent.click(screen.getByRole("button", { name: /save/i }))
    await waitFor(() =>
      expect(createGoal).toHaveBeenCalledWith({
        metric: "resting_hr",
        target: 52,
        comparison: "at_most",
        period: "month",
      }),
    )
  })

  it("shows the empty state with a create button when there are no goals", async () => {
    renderCard()
    expect(await screen.findByText(/no goals yet/i)).toBeInTheDocument()
    expect(screen.getByRole("button", { name: /new goal/i })).toBeInTheDocument()
  })

  it("archives an active goal", async () => {
    vi.mocked(fetchGoals).mockResolvedValueOnce({ goals: [goal({ id: 3 })] })
    renderCard()
    await userEvent.click(await screen.findByRole("button", { name: /archive/i }))
    await waitFor(() => expect(archiveGoal).toHaveBeenCalledWith(3))
  })
})

const planItem = (over: Partial<PlanListItem>): PlanListItem => ({
  id: 5,
  goal_id: 9,
  name: "5k build-up",
  state: "proposed",
  start_date: "2026-08-03",
  end_date: "2026-08-30",
  weeks: 4,
  current_week: null,
  goal: {
    id: 9, metric: "steps", label: "Steps", unit: "steps",
    target: 70000, comparison: "at_least", period: "week", state: "proposed",
  },
  ...over,
})

describe("GoalsCard plans", () => {
  it("renders a pending plan proposal with Accept/Discard and a refine hint", async () => {
    vi.mocked(fetchPlans).mockResolvedValueOnce({ plans: [planItem({})] })
    renderCard()
    expect(await screen.findByText("5k build-up")).toBeInTheDocument()
    expect(screen.getByText(/proposed plan/i)).toBeInTheDocument()
    expect(screen.getByText(/2026-08-03/)).toBeInTheDocument()
    expect(screen.getByText(/refine it in the coach chat/i)).toBeInTheDocument()
    await userEvent.click(screen.getByRole("button", { name: "Accept" }))
    await waitFor(() => expect(acceptPlan).toHaveBeenCalledWith(5))
  })

  it("discards a proposal via deletePlan", async () => {
    vi.mocked(fetchPlans).mockResolvedValueOnce({ plans: [planItem({})] })
    renderCard()
    await screen.findByText("5k build-up")
    await userEvent.click(screen.getByRole("button", { name: "Discard" }))
    await waitFor(() => expect(deletePlan).toHaveBeenCalledWith(5))
  })

  it("hides a proposed goal that belongs to a pending plan", async () => {
    vi.mocked(fetchGoals).mockResolvedValueOnce({
      goals: [goal({ id: 9, state: "proposed", source: "coach", plan_id: 5, plan_state: "proposed" })],
    })
    vi.mocked(fetchPlans).mockResolvedValueOnce({ plans: [planItem({ goal_id: 9 })] })
    renderCard()
    await screen.findByText("5k build-up")
    // The plan card owns Accept/Discard — exactly one Accept on screen.
    expect(screen.getAllByRole("button", { name: "Accept" })).toHaveLength(1)
    expect(screen.queryByText(/proposed by coach/)).not.toBeInTheDocument()
  })

  it("links an active goal to its plan", async () => {
    vi.mocked(fetchGoals).mockResolvedValueOnce({
      goals: [goal({ id: 9, plan_id: 5, plan_state: "active" })],
    })
    vi.mocked(fetchPlans).mockResolvedValueOnce({
      plans: [planItem({ state: "active" })],
    })
    renderCard()
    const link = await screen.findByRole("link", { name: /view plan/i })
    expect(link).toHaveAttribute("href", "/plans/5")
  })
})
