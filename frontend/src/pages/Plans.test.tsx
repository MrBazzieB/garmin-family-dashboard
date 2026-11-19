import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { render, screen } from "@testing-library/react"
import { MemoryRouter, Route, Routes } from "react-router"
import { afterEach, describe, expect, it, vi } from "vitest"
import { apiGet, fetchPlans, type PlanListItem } from "@/lib/api"
import { ThemeProvider } from "@/lib/theme"
import { RedirectOnUnauthorized } from "@/lib/queryState"
import Plans from "@/pages/Plans"

vi.mock("@/lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api")>()
  return {
    ...actual,
    fetchPlans: vi.fn(),
    fetchCoachSettings: vi.fn(async () => ({
      provider: null,
      api_url: null,
      model: null,
      configured: false,
    })),
    runSync: vi.fn(async () => ({ days: 0, activities: 0, error: null })),
    logout: vi.fn(async () => ({ ok: true })),
  }
})

function planItem(over: Partial<PlanListItem>): PlanListItem {
  return {
    id: 5,
    goal_id: 9,
    name: "5k build-up",
    state: "active",
    start_date: "2026-08-03",
    end_date: "2026-08-16",
    weeks: 4,
    current_week: 1,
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
    ...over,
  }
}

function renderPage() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={qc}>
      <ThemeProvider>
        <MemoryRouter initialEntries={["/plans"]}>
          <RedirectOnUnauthorized />
          <Routes>
            <Route path="/plans" element={<Plans />} />
            <Route path="/login" element={<p>login page</p>} />
          </Routes>
        </MemoryRouter>
      </ThemeProvider>
    </QueryClientProvider>,
  )
}

afterEach(() => {
  vi.clearAllMocks()
  vi.unstubAllGlobals()
})

describe("Plans", () => {
  it("explains the chat flow when there are no plans", async () => {
    vi.mocked(fetchPlans).mockResolvedValueOnce({ plans: [] })
    renderPage()
    expect(
      await screen.findByText(/ask the coach for a training plan/i),
    ).toBeInTheDocument()
  })

  it("lists plans with state, horizon, goal, and week snippet", async () => {
    vi.mocked(fetchPlans).mockResolvedValueOnce({
      plans: [planItem({ state: "active", current_week: 2 })],
    })
    renderPage()
    expect(await screen.findByText("5k build-up")).toBeInTheDocument()
    expect(screen.getByText(/week 2 of 4/i)).toBeInTheDocument()
    expect(screen.getByText(/active/i)).toBeInTheDocument()
    expect(screen.getByRole("link", { name: /5k build-up/i })).toHaveAttribute(
      "href",
      "/plans/5",
    )
    // Goal target must be rendered with locale-formatted thousands separator (70,000 not 70000).
    expect(screen.getByText(/70,000/i)).toBeInTheDocument()
  })

  it("redirects to /login on 401", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => ({ ok: false, status: 401, json: async () => ({}) })))
    vi.mocked(fetchPlans).mockImplementationOnce(() => apiGet("/api/plans"))
    renderPage()
    expect(await screen.findByText("login page")).toBeInTheDocument()
  })
})
