import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { render, screen, waitFor } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { MemoryRouter, Route, Routes } from "react-router"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { ApiError, createDashboard, deleteDashboard, fetchDashboards } from "@/lib/api"
import { ThemeProvider } from "@/lib/theme"
import Dashboards from "@/pages/Dashboards"

vi.mock("@/lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api")>()
  return {
    ...actual,
    fetchDashboards: vi.fn(),
    createDashboard: vi.fn(),
    deleteDashboard: vi.fn(async () => ({ ok: true })),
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

const ITEM = {
  id: 7,
  name: "Training",
  chart_count: 3,
  created_at: "2026-07-31 10:00:00",
  updated_at: "2026-07-31 10:00:00",
}

function renderPage() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={qc}>
      <ThemeProvider>
        <MemoryRouter initialEntries={["/dashboards"]}>
          <Routes>
            <Route path="/dashboards" element={<Dashboards />} />
            <Route path="/dashboards/:id" element={<p>dash page {}</p>} />
          </Routes>
        </MemoryRouter>
      </ThemeProvider>
    </QueryClientProvider>,
  )
}

beforeEach(() => {
  vi.mocked(fetchDashboards).mockResolvedValue({ dashboards: [ITEM] })
  vi.mocked(createDashboard).mockResolvedValue({
    id: 8,
    name: "New one",
    charts: [],
    created_at: "2026-07-31 11:00:00",
    updated_at: "2026-07-31 11:00:00",
  })
})

afterEach(() => vi.clearAllMocks())

describe("Dashboards list", () => {
  it("lists dashboards with chart counts", async () => {
    renderPage()
    expect(await screen.findByText("Training")).toBeInTheDocument()
    expect(screen.getByText(/3 charts/)).toBeInTheDocument()
  })

  it("empty state invites creating one", async () => {
    vi.mocked(fetchDashboards).mockResolvedValue({ dashboards: [] })
    renderPage()
    expect(await screen.findByText(/no saved dashboards/i)).toBeInTheDocument()
  })

  it("creates a dashboard and navigates to it", async () => {
    renderPage()
    await screen.findByText("Training")
    await userEvent.type(screen.getByPlaceholderText(/dashboard name/i), "New one")
    await userEvent.click(screen.getByRole("button", { name: /create/i }))
    await waitFor(() => expect(createDashboard).toHaveBeenCalledWith("New one"))
    expect(await screen.findByText(/dash page/)).toBeInTheDocument()
  })

  it("deletes after confirm", async () => {
    vi.spyOn(window, "confirm").mockReturnValue(true)
    renderPage()
    await screen.findByText("Training")
    await userEvent.click(screen.getByRole("button", { name: /delete/i }))
    await waitFor(() => expect(deleteDashboard).toHaveBeenCalledWith(7))
  })

  it("shows generic error on non-401 fetch failure", async () => {
    vi.mocked(fetchDashboards).mockRejectedValue(new ApiError(500, "Internal Server Error"))
    renderPage()
    expect(await screen.findByText(/something went wrong/i)).toBeInTheDocument()
  })
})
