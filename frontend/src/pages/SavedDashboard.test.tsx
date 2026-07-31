import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { render, screen, waitFor, within } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { MemoryRouter, Route, Routes } from "react-router"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import {
  ApiError,
  fetchDashboard,
  updateDashboard,
  type Dashboard,
} from "@/lib/api"
import { ThemeProvider } from "@/lib/theme"
import SavedDashboard from "@/pages/SavedDashboard"

vi.mock("@/lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api")>()
  return {
    ...actual,
    fetchDashboard: vi.fn(),
    updateDashboard: vi.fn(),
    fetchSeries: vi.fn(async () => ({ series: [] })),
    fetchCatalog: vi.fn(async () => ({
      metrics: [
        { name: "steps", label: "Steps", unit: "steps", table: "daily_summary" },
        { name: "sleep_hours", label: "Sleep", unit: "h", table: "sleep" },
      ],
    })),
    fetchCoachSettings: vi.fn(async () => ({
      provider: null,
      api_url: null,
      model: null,
      configured: false,
    })),
    buildChart: vi.fn(),
    runSync: vi.fn(async () => ({ days: 0, activities: 0, error: null })),
    logout: vi.fn(async () => ({ ok: true })),
  }
})

const DASH: Dashboard = {
  id: 7,
  name: "Training",
  charts: [
    { title: "Steps", spec: { metric: "steps", range: "30d", chart: "bar" } },
    { title: "Sleep", spec: { metric: "sleep_hours", range: "90d", chart: "line" } },
  ],
  created_at: "2026-07-31 10:00:00",
  updated_at: "2026-07-31 10:00:00",
}

function renderPage() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={qc}>
      <ThemeProvider>
        <MemoryRouter initialEntries={["/dashboards/7"]}>
          <Routes>
            <Route path="/dashboards/:id" element={<SavedDashboard />} />
          </Routes>
        </MemoryRouter>
      </ThemeProvider>
    </QueryClientProvider>,
  )
}

beforeEach(() => {
  vi.mocked(fetchDashboard).mockResolvedValue(DASH)
  vi.mocked(updateDashboard).mockImplementation(async (_id, body) => ({
    ...DASH,
    ...body,
  }))
})

afterEach(() => vi.clearAllMocks())

describe("SavedDashboard", () => {
  it("renders the saved charts", async () => {
    renderPage()
    expect(await screen.findByText("Training")).toBeInTheDocument()
    expect(screen.getByText("Steps")).toBeInTheDocument()
    expect(screen.getByText("Sleep")).toBeInTheDocument()
  })

  it("adds a chart through the manual form", async () => {
    renderPage()
    await screen.findByText("Training")
    await userEvent.click(screen.getByRole("button", { name: /add chart/i }))
    const dialog = await screen.findByRole("dialog")
    await userEvent.selectOptions(within(dialog).getByLabelText(/metric/i), "sleep_hours")
    await userEvent.clear(within(dialog).getByLabelText(/title/i))
    await userEvent.type(within(dialog).getByLabelText(/title/i), "My sleep")
    await userEvent.click(within(dialog).getByRole("button", { name: /save/i }))
    await waitFor(() => expect(updateDashboard).toHaveBeenCalled())
    const [, body] = vi.mocked(updateDashboard).mock.calls[0]
    expect(body.charts).toHaveLength(3)
    expect(body.charts[2]).toEqual({
      title: "My sleep",
      spec: { metric: "sleep_hours", range: "30d", granularity: "day", chart: "line" },
    })
  })

  it("removes a chart", async () => {
    vi.spyOn(window, "confirm").mockReturnValue(true)
    renderPage()
    await screen.findByText("Training")
    await userEvent.click(screen.getAllByRole("button", { name: /remove/i })[0])
    await waitFor(() => expect(updateDashboard).toHaveBeenCalled())
    const [, body] = vi.mocked(updateDashboard).mock.calls[0]
    expect(body.charts.map((c) => c.title)).toEqual(["Sleep"])
  })

  it("moves a chart down", async () => {
    renderPage()
    await screen.findByText("Training")
    await userEvent.click(screen.getAllByRole("button", { name: /move down/i })[0])
    await waitFor(() => expect(updateDashboard).toHaveBeenCalled())
    const [, body] = vi.mocked(updateDashboard).mock.calls[0]
    expect(body.charts.map((c) => c.title)).toEqual(["Sleep", "Steps"])
  })

  it("hides the AI builder when the coach is unconfigured", async () => {
    renderPage()
    await screen.findByText("Training")
    expect(screen.queryByRole("button", { name: /build with ai/i })).toBeNull()
  })

  it("opens drill-down keyed by chart index in the URL", async () => {
    renderPage()
    await screen.findByText("Training")
    await userEvent.click(screen.getByText("Steps"))
    expect(await screen.findByRole("dialog")).toBeInTheDocument()
  })

  it("shows not-found for a 404", async () => {
    vi.mocked(fetchDashboard).mockRejectedValue(new ApiError(404, "Dashboard not found"))
    renderPage()
    expect(await screen.findByText(/not found/i)).toBeInTheDocument()
  })

  it("shows generic error message for non-401/404 errors", async () => {
    vi.mocked(fetchDashboard).mockRejectedValue(new ApiError(500, "Internal Server Error"))
    renderPage()
    expect(await screen.findByText(/something went wrong/i)).toBeInTheDocument()
  })

  it("renders save error when updateDashboard rejects", async () => {
    vi.mocked(updateDashboard).mockRejectedValue(new ApiError(422, "Max 24 charts allowed"))
    renderPage()
    await screen.findByText("Training")
    await userEvent.click(screen.getByRole("button", { name: /add chart/i }))
    const dialog = await screen.findByRole("dialog")
    await userEvent.click(within(dialog).getByRole("button", { name: /save/i }))
    expect(await screen.findByText("Max 24 charts allowed")).toBeInTheDocument()
    // Dialog stays open on failure
    expect(screen.getByRole("dialog")).toBeInTheDocument()
  })

  it("action buttons are disabled while save is pending", async () => {
    let resolve: (v: Dashboard) => void
    vi.mocked(updateDashboard).mockImplementation(
      () => new Promise((res) => { resolve = res }),
    )
    renderPage()
    await screen.findByText("Training")
    const moveDownButtons = screen.getAllByRole("button", { name: /move down/i })
    await userEvent.click(moveDownButtons[0])
    // While the mutation is still pending, the move-up button for the second
    // chart (index 1) should be disabled
    const moveUpButtons = screen.getAllByRole("button", { name: /move up/i })
    expect(moveUpButtons[1]).toBeDisabled()
    // settle the mutation to avoid act() warnings
    resolve!(DASH)
  })

  it("closes the add-chart dialog only after a successful save", async () => {
    renderPage()
    await screen.findByText("Training")
    await userEvent.click(screen.getByRole("button", { name: /add chart/i }))
    const dialog = await screen.findByRole("dialog")
    await userEvent.click(within(dialog).getByRole("button", { name: /save/i }))
    // After successful save the dialog should close
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull())
  })
})
