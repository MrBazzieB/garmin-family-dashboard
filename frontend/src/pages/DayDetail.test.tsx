import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { render, screen } from "@testing-library/react"
import { MemoryRouter, Route, Routes } from "react-router"
import { beforeEach, describe, expect, it, vi } from "vitest"
import DayDetail from "@/pages/DayDetail"
import { ApiError, fetchDay, type DayResponse } from "@/lib/api"
import { ThemeProvider } from "@/lib/theme"

vi.mock("@/lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api")>()
  return {
    ...actual,
    fetchDay: vi.fn(),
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

const fullDay: DayResponse = {
  date: "2026-07-29",
  retention_days: 7,
  aged_out: false,
  has_intraday: true,
  series: [
    {
      series: "heart_rate",
      label: "Heart rate",
      unit: "bpm",
      points: [
        { offset_seconds: 900, value: 62 },
        { offset_seconds: 21600, value: 55 },
      ],
    },
    { series: "stress", label: "Stress", unit: "score", points: [] },
    { series: "body_battery", label: "Body Battery", unit: "%", points: [] },
    { series: "spo2", label: "SpO2", unit: "%", points: [] },
    { series: "respiration", label: "Respiration", unit: "brpm", points: [] },
  ],
  aggregates: {
    steps: 12384,
    resting_hr: 52,
    avg_stress: 27,
    body_battery_high: 90,
    body_battery_low: 21,
    sleep_hours: 7.7,
    sleep_score: 84,
    readiness_score: 75,
  },
  activities: [
    {
      activity_id: "111",
      name: "Morning run",
      activity_type: "running",
      start_time_local: "2026-07-29 08:01:33",
      duration_seconds: 1800,
    },
  ],
}

function renderPage(date = "2026-07-29") {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <ThemeProvider>
        <MemoryRouter initialEntries={[`/day/${date}`]}>
          <Routes>
            <Route path="/day/:date" element={<DayDetail />} />
            <Route path="/login" element={<p>login page</p>} />
            <Route path="/" element={<p>dashboard page</p>} />
          </Routes>
        </MemoryRouter>
      </ThemeProvider>
    </QueryClientProvider>,
  )
}

beforeEach(() => {
  vi.mocked(fetchDay).mockReset()
})

describe("DayDetail", () => {
  it("renders aggregates, charts with data, and the day's activities", async () => {
    vi.mocked(fetchDay).mockResolvedValueOnce(fullDay)
    renderPage()
    expect(await screen.findByText("12,384")).toBeInTheDocument()
    expect(screen.getByText("Heart rate")).toBeInTheDocument()
    // Empty series render no chart at all rather than an empty axis box.
    expect(screen.queryByText("Respiration")).not.toBeInTheDocument()
    const link = screen.getByRole("link", { name: /morning run/i })
    expect(link).toHaveAttribute("href", "/activity/111")
  })

  it("shows the aged-out notice with the configured retention window", async () => {
    vi.mocked(fetchDay).mockResolvedValueOnce({
      ...fullDay,
      aged_out: true,
      has_intraday: false,
      series: fullDay.series.map((s) => ({ ...s, points: [] })),
    })
    renderPage("2026-06-01")
    expect(
      await screen.findByText(/minute-level detail is kept for 7 days/i),
    ).toBeInTheDocument()
  })

  it("shows a no-data note for an in-window day without intraday", async () => {
    vi.mocked(fetchDay).mockResolvedValueOnce({
      ...fullDay,
      aged_out: false,
      has_intraday: false,
      series: fullDay.series.map((s) => ({ ...s, points: [] })),
      activities: [],
    })
    renderPage()
    expect(await screen.findByText(/no intraday data/i)).toBeInTheDocument()
    expect(screen.queryByText(/minute-level detail is kept/i)).not.toBeInTheDocument()
  })

  it("redirects to login on a 401", async () => {
    vi.mocked(fetchDay).mockRejectedValueOnce(new ApiError(401, "Not authenticated"))
    renderPage()
    expect(await screen.findByText("login page")).toBeInTheDocument()
  })

  it("rejects a malformed date without calling the API", async () => {
    renderPage("2026-02-31")
    expect(await screen.findByText(/not a valid date/i)).toBeInTheDocument()
    expect(fetchDay).not.toHaveBeenCalled()
  })

  it("has prev/next day navigation links", async () => {
    vi.mocked(fetchDay).mockResolvedValueOnce(fullDay)
    renderPage()
    expect(await screen.findByRole("link", { name: /previous day/i })).toHaveAttribute(
      "href",
      "/day/2026-07-28",
    )
    expect(screen.getByRole("link", { name: /next day/i })).toHaveAttribute(
      "href",
      "/day/2026-07-30",
    )
  })
})
