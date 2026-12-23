import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { render, screen, waitFor } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { MemoryRouter, Route, Routes } from "react-router"
import { afterEach, describe, expect, it, vi } from "vitest"
import { DEFAULT_LAYOUT } from "@/components/builtinCards"
import { apiPut, fetchSeries, saveLayout } from "@/lib/api"
import { RedirectOnUnauthorized } from "@/lib/queryState"
import DataExplorer from "@/pages/DataExplorer"

vi.mock("@/lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api")>()
  return {
    ...actual,
    fetchCatalog: vi.fn(async () => ({
      metrics: [
        {
          name: "steps",
          label: "Steps",
          unit: "steps",
          table: "daily_summary",
          description: "Total steps recorded by the watch for the day.",
          category: "Daily activity",
        },
        {
          name: "sleep_hours",
          label: "Sleep hours",
          unit: "h",
          table: "sleep",
          description: "Total time asleep.",
          category: "Sleep",
        },
      ],
    })),
    fetchSeries: vi.fn(async () => ({
      series: [{ metric: "steps", label: "Steps", unit: "steps", points: [] }],
    })),
    fetchLayout: vi.fn(async () => ({ cards: null })),
    saveLayout: vi.fn(async (cards) => ({ cards })),
    fetchDashboards: vi.fn(async () => ({ dashboards: [] })),
    fetchCoachSettings: vi.fn(async () => ({
      provider: null, api_url: null, model: null, configured: false,
    })),
    syncIfStale: vi.fn(async () => ({ running: false })),
    logout: vi.fn(),
  }
})

function renderPage() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={["/data"]}>
        <RedirectOnUnauthorized />
        <Routes>
          <Route path="/data" element={<DataExplorer />} />
          <Route path="/login" element={<p>login page</p>} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

afterEach(() => {
  vi.clearAllMocks()
  vi.unstubAllGlobals()
})

describe("DataExplorer", () => {
  it("groups metrics by category with descriptions", async () => {
    renderPage()
    expect(await screen.findByText("Daily activity")).toBeInTheDocument()
    expect(screen.getByText("Sleep")).toBeInTheDocument()
    expect(
      screen.getByText("Total steps recorded by the watch for the day."),
    ).toBeInTheDocument()
  })

  it("expands a metric into a preview chart", async () => {
    renderPage()
    await userEvent.click(await screen.findByText("Steps"))
    await waitFor(() =>
      expect(fetchSeries).toHaveBeenCalledWith({ metric: "steps", range: "30d", chart: "line" }),
    )
  })

  it("adds a metric to my dashboard as a custom card", async () => {
    renderPage()
    await userEvent.click(await screen.findByText("Steps"))
    await userEvent.click(
      await screen.findByRole("button", { name: /add to my dashboard/i }),
    )
    await waitFor(() => expect(saveLayout).toHaveBeenCalled())
    const cards = vi.mocked(saveLayout).mock.calls[0][0]
    // No stored layout yet, so the card follows the default cards.
    expect(cards.slice(0, -1)).toEqual(DEFAULT_LAYOUT)
    expect(cards.at(-1)).toMatchObject({ kind: "custom", title: "Steps", spec: { metric: "steps" } })
  })

  it("lists the beyond-metrics data map", async () => {
    renderPage()
    expect(await screen.findByText(/splits, heart-rate zones/i)).toBeInTheDocument()
    expect(screen.getByText(/minute-level/i)).toBeInTheDocument()
  })

  it("redirects to /login when adding to the dashboard hits an expired session", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => ({ ok: false, status: 401, json: async () => ({}) })))
    vi.mocked(saveLayout).mockImplementationOnce((cards) => apiPut("/api/dashboard-layout", { cards }))
    renderPage()
    await userEvent.click(await screen.findByText("Steps"))
    await userEvent.click(await screen.findByRole("button", { name: /add to my dashboard/i }))
    expect(await screen.findByText("login page")).toBeInTheDocument()
  })
})
