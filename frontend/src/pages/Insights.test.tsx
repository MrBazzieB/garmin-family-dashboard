import { screen } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { afterEach, describe, expect, it, vi } from "vitest"
import { fetchFitness, fetchRecords, fetchRelation, fetchToday, fetchYear, type Today, type Year } from "@/lib/api"
import { renderPage } from "@/test-render"
import { Route, Routes } from "react-router"
import Insights from "./Insights"
import YearReview from "./YearReview"

vi.mock("@/lib/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api")>()),
  fetchToday: vi.fn(),
  fetchFitness: vi.fn(),
  fetchRecords: vi.fn(),
  fetchRelation: vi.fn(),
  fetchYear: vi.fn(),
  fetchCatalog: vi.fn(async () => ({
    metrics: [
      { name: "sleep_hours", label: "Sleep", unit: "h" },
      { name: "training_readiness", label: "Training readiness", unit: "score" },
      { name: "hrv_last_night", label: "HRV overnight", unit: "ms" },
    ],
  })),
  fetchCoachSettings: vi.fn(async () => ({ configured: false })),
  syncIfStale: vi.fn(async () => ({ running: false })),
}))

const today: Today = {
  date: "2026-12-23",
  headline: "Your body is under strain",
  summary: "HRV overnight and resting heart rate are both well outside your usual range.",
  tone: "watch",
  signals: [
    {
      metric: "hrv_last_night",
      label: "HRV overnight",
      unit: "ms",
      date: "2026-12-23",
      value: 40,
      usual_low: 48,
      usual_high: 52,
      status: "worse",
      strain: 5,
    },
  ],
  sleep: null,
  insights: [{ key: "a", tone: "good", title: "New personal best this week", detail: "5 km.", link: "/insights" }],
}

function serve() {
  vi.mocked(fetchToday).mockResolvedValue(today)
  vi.mocked(fetchFitness).mockResolvedValue({
    days: [{ date: "2026-12-23", load: 0, fitness: 40, fatigue: 60, form: -20 }],
    settled_from: "2027-01-10",
    zone: null,
    form_pct: null,
    change_28d: null,
  })
  vi.mocked(fetchRecords).mockResolvedValue({
    records: [
      {
        key: "run_5000",
        group: "Fastest runs",
        label: "5 km",
        value: 1347.8,
        previous: 1360.6,
        format: "duration",
        unit: "s",
        date: "2026-11-28",
        activity_id: "9",
        activity_name: "Parkrun",
      },
    ],
    step_goal_streak: { current: 1, best: 10, best_ended: null },
    active_weeks_streak: { current: 0, best: 0, best_ended: null },
  })
  vi.mocked(fetchRelation).mockResolvedValue({
    pairs: [{ date: "2026-12-01", x: 7, y: 60 }],
    correlation: 0.4,
    strength: "moderate",
  })
}

afterEach(() => vi.clearAllMocks())

describe("Insights", () => {
  it("leads with today and spells out each reading's status for screen readers", async () => {
    serve()
    renderPage(<Insights />, "/insights")
    expect(await screen.findByRole("heading", { name: "Your body is under strain" })).toBeInTheDocument()
    expect(screen.getByText(/outside your usual range,/)).toBeInTheDocument()
  })

  it("doesn't judge form before the averages have settled", async () => {
    serve()
    renderPage(<Insights />, "/insights")
    expect(await screen.findByText(/need six weeks of activities/)).toBeInTheDocument()
    expect(screen.queryByText("Right now")).toBeNull()
  })

  it("links a personal best to the activity that set it", async () => {
    serve()
    renderPage(<Insights />, "/insights")
    expect(await screen.findByText("22:28")).toBeInTheDocument()
    expect(screen.getByText(/was 22:41/)).toBeInTheDocument()
    expect(screen.getByRole("link", { name: "28 Nov" })).toHaveAttribute("href", "/activity/9")
    expect(screen.getByText("1 day")).toBeInTheDocument()
  })

  it("says what goes with what in words, without claiming a cause", async () => {
    serve()
    renderPage(<Insights />, "/insights")
    expect(
      await screen.findByText(/when sleep is higher, training readiness tends to be higher\. That doesn't prove/),
    ).toBeInTheDocument()
    await userEvent.selectOptions(screen.getByLabelText("What happens to this"), "hrv_last_night")
    await userEvent.selectOptions(screen.getByLabelText("Compared on"), "1")
    expect(await screen.findByText(/HRV overnight the next day tends/)).toBeInTheDocument()
    expect(fetchRelation).toHaveBeenLastCalledWith({ x: "sleep_hours", y: "hrv_last_night", lag_days: 1 })
  })
})

const totals = { count: 2, distance_m: 21000, duration_seconds: 7200, elevation_gain_m: 100 }
const review: Year = {
  year: 2024,
  years: [2025, 2024],
  totals,
  previous: { ...totals, distance_m: 14000 },
  active_days: 2,
  steps: 3_400_000,
  sports: [{ sport: "run", totals }],
  months: Array.from({ length: 12 }, (_, i) => ({ month: i + 1, hours: 0, distance_km: 0, count: 0 })),
  days: [
    { date: "2024-02-29", minutes: 30 },
    { date: "2024-12-31", minutes: 90 },
  ],
  averages: [],
  highlights: [],
  records: [],
}

const yearPage = (
  <Routes>
    <Route path="/year/:year" element={<YearReview />} />
  </Routes>
)

describe("YearReview", () => {
  it("draws every day of a leap year and compares with the year before", async () => {
    vi.mocked(fetchYear).mockResolvedValue(review)
    const { container } = renderPage(yearPage, "/year/2024")
    expect(await screen.findByText("50% more than the year before")).toBeInTheDocument()
    expect(container.querySelectorAll("svg[aria-label='2 active days in 2024'] rect")).toHaveLength(366)
    expect(screen.getByText("29 Feb 2024: 30m")).toBeInTheDocument()
  })

  it("moves between years", async () => {
    vi.mocked(fetchYear).mockResolvedValue(review)
    renderPage(yearPage, "/year/2024")
    await userEvent.selectOptions(await screen.findByLabelText("Year"), "2025")
    expect(screen.getByTestId("location")).toHaveTextContent("/year/2025")
  })

  it("doesn't ask the server about a year that isn't one", async () => {
    renderPage(yearPage, "/year/soon")
    expect(await screen.findByText(/There is no such year/)).toBeInTheDocument()
    expect(fetchYear).not.toHaveBeenCalled()
  })
})
