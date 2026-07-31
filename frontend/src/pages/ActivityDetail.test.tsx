import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { render, screen } from "@testing-library/react"
import { MemoryRouter, Route, Routes } from "react-router"
import { beforeEach, describe, expect, it, vi } from "vitest"
import ActivityDetail from "./ActivityDetail"
import { ApiError, fetchActivityDetail, type ActivityDetail as Detail } from "@/lib/api"
import { ThemeProvider } from "@/lib/theme"

vi.mock("@/lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api")>()
  return {
    ...actual,
    fetchActivityDetail: vi.fn(),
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

const run: Detail = {
  activity: {
    activity_id: "23741103846",
    date: "2026-07-26",
    start_time_local: "2026-07-26 16:47:58",
    activity_type: "running",
    name: "Cape Town Running",
    duration_seconds: 4338,
    distance_m: 10777,
    calories: 783,
    avg_hr: 153,
    max_hr: 175,
    avg_speed_mps: 2.552,
    elevation_gain_m: 52,
    training_load: 180,
  },
  splits: [
    {
      split_index: 1,
      distance_m: 1000,
      duration_seconds: 405.1,
      moving_duration_seconds: 395,
      elevation_gain_m: 12,
      elevation_loss_m: 4,
      avg_speed_mps: 2.468,
      max_speed_mps: 3.023,
      avg_hr: 133,
      max_hr: 155,
      avg_power: 276,
      calories: 68,
    },
  ],
  hr_zones: [
    { zone_number: 1, secs_in_zone: 48, zone_low_boundary: 97 },
    { zone_number: 2, secs_in_zone: 134, zone_low_boundary: 116 },
  ],
  power_zones: [],
  weather: {
    temp_f: 79,
    apparent_temp_f: 79,
    humidity_pct: 28,
    wind_mph: 4,
    description: "Clear",
  },
  exercise_sets: null,
  gear: [{ uuid: "u-1", name: "Foxy" }],
}

function renderPage(id = "23741103846") {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <ThemeProvider>
        <MemoryRouter initialEntries={[`/activity/${id}`]}>
          <Routes>
            <Route path="/activity/:id" element={<ActivityDetail />} />
            <Route path="/login" element={<p>login page</p>} />
          </Routes>
        </MemoryRouter>
      </ThemeProvider>
    </QueryClientProvider>,
  )
}

beforeEach(() => {
  vi.mocked(fetchActivityDetail).mockReset()
})

describe("ActivityDetail", () => {
  it("renders the summary header, splits, zones, weather and gear", async () => {
    vi.mocked(fetchActivityDetail).mockResolvedValueOnce(run)
    renderPage()
    expect(await screen.findByText("Cape Town Running")).toBeInTheDocument()
    expect(screen.getByText(/10\.78 km/)).toBeInTheDocument()
    expect(screen.getByText("Heart rate zones")).toBeInTheDocument()
    expect(screen.getByText("Splits")).toBeInTheDocument()
    // 79°F converts to 26°C — the household reads metric.
    expect(screen.getByText(/26°C/)).toBeInTheDocument()
    expect(screen.getByText(/Foxy/)).toBeInTheDocument()
  })

  it("omits power zones, weather and gear sections when absent", async () => {
    vi.mocked(fetchActivityDetail).mockResolvedValueOnce({
      ...run,
      power_zones: [],
      weather: null,
      gear: [],
      splits: [],
      activity: { ...run.activity, name: "Cardio", activity_type: "indoor_cardio" },
    })
    renderPage()
    expect(await screen.findByText("Cardio")).toBeInTheDocument()
    expect(screen.queryByText("Power zones")).not.toBeInTheDocument()
    expect(screen.queryByText(/°C/)).not.toBeInTheDocument()
    expect(screen.queryByText("Splits")).not.toBeInTheDocument()
  })

  it("renders strength exercise sets when present", async () => {
    vi.mocked(fetchActivityDetail).mockResolvedValueOnce({
      ...run,
      exercise_sets: [
        {
          exercises: [{ category: "LATERAL_RAISE", name: null, probability: 51.6 }],
          duration: 3968,
          repetitionCount: 5,
          weight: null,
          setType: "ACTIVE",
        },
        {
          exercises: [],
          duration: 60,
          repetitionCount: null,
          weight: null,
          setType: "REST",
        },
      ],
    })
    renderPage()
    // Categories render human-readable, ACTIVE sets only.
    expect(await screen.findByText(/Lateral raise/)).toBeInTheDocument()
    expect(screen.getByText(/5 reps/)).toBeInTheDocument()
    expect(screen.queryByText(/REST/)).not.toBeInTheDocument()
  })

  it("shows not-found for a 404 rather than a broken page", async () => {
    vi.mocked(fetchActivityDetail).mockRejectedValueOnce(new ApiError(404, "Activity not found"))
    renderPage("999")
    expect(await screen.findByText(/not found/i)).toBeInTheDocument()
  })

  it("redirects to login on a 401 like the dashboard does", async () => {
    vi.mocked(fetchActivityDetail).mockRejectedValueOnce(new ApiError(401, "Not authenticated"))
    renderPage()
    expect(await screen.findByText("login page")).toBeInTheDocument()
  })

  it("shows a generic error message for non-401/404 errors instead of infinite skeleton", async () => {
    vi.mocked(fetchActivityDetail).mockRejectedValueOnce(new ApiError(500, "boom"))
    renderPage()
    expect(await screen.findByText(/something went wrong/i)).toBeInTheDocument()
    expect(screen.queryByRole("status")).not.toBeInTheDocument()
  })
})
