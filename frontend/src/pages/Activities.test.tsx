import { screen, waitFor } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { afterEach, describe, expect, it, vi } from "vitest"
import { fetchActivityLog, type LoggedActivity } from "@/lib/api"
import { renderPage } from "@/test-render"
import Activities from "./Activities"

vi.mock("@/lib/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api")>()),
  fetchActivityLog: vi.fn(),
  fetchCoachSettings: vi.fn(async () => ({ configured: false })),
  syncIfStale: vi.fn(async () => ({ running: false })),
}))

const activity = (id: string, over: Partial<LoggedActivity> = {}): LoggedActivity => ({
  activity_id: id,
  date: "2026-12-20",
  start_time_local: "2026-12-20 07:00:00",
  activity_type: "running",
  sport: "run",
  name: `Run ${id}`,
  duration_seconds: 1800,
  distance_m: 5000,
  calories: 300,
  avg_hr: 140,
  avg_speed_mps: 2.78,
  elevation_gain_m: 20,
  training_load: 60,
  ...over,
})

function serve(activities: LoggedActivity[], count = activities.length) {
  vi.mocked(fetchActivityLog).mockResolvedValue({
    activities,
    totals: { count, distance_m: 12000, duration_seconds: 5400, elevation_gain_m: 0 },
    sports: ["run", "ride"],
  })
}

afterEach(() => vi.clearAllMocks())

describe("Activities", () => {
  it("groups by month and links to each activity", async () => {
    serve([activity("1"), activity("2", { date: "2026-11-02", sport: "ride", avg_speed_mps: 7.5 })])
    renderPage(<Activities />, "/activities")
    expect(await screen.findByText("December 2026")).toBeInTheDocument()
    expect(screen.getByText("November 2026")).toBeInTheDocument()
    expect(screen.getByRole("link", { name: /Run 1/ })).toHaveAttribute("href", "/activity/1")
    expect(screen.getByText(/27\.0 km\/h/)).toBeInTheDocument()
  })

  it("keeps the filters in the URL", async () => {
    serve([activity("1")])
    renderPage(<Activities />, "/activities")
    await userEvent.click(await screen.findByRole("button", { name: "Cycling" }))
    await userEvent.type(screen.getByRole("searchbox"), "beach")
    await waitFor(() =>
      expect(screen.getByTestId("location")).toHaveTextContent("/activities?sport=ride&q=beach"),
    )
    await waitFor(() =>
      expect(fetchActivityLog).toHaveBeenLastCalledWith(
        expect.objectContaining({ sport: "ride", q: "beach" }),
        0,
        50,
      ),
    )
  })

  it("settles when the search ends in a space", async () => {
    serve([activity("1")])
    renderPage(<Activities />, "/activities")
    await userEvent.type(await screen.findByRole("searchbox"), "run ")
    await waitFor(() => expect(screen.getByTestId("location")).toHaveTextContent("?q=run"))
    const replaced = vi.spyOn(globalThis, "setTimeout")
    await new Promise((resolve) => setTimeout(resolve, 700))
    // Only this test's own wait: no search is being scheduled again and again.
    expect(replaced.mock.calls.filter(([, delay]) => delay === 250)).toHaveLength(0)
    replaced.mockRestore()
    expect(screen.getByRole("searchbox")).toHaveValue("run ")
  })

  it("ignores values in the URL the server would reject", async () => {
    serve([activity("1")])
    renderPage(<Activities />, "/activities?sport=chess&sort=random")
    await screen.findByText("Run 1")
    expect(fetchActivityLog).toHaveBeenCalledWith({ sport: undefined, q: undefined, sort: undefined }, 0, 50)
  })

  it("loads the next page from where the last one ended", async () => {
    serve([activity("1"), activity("2")], 3)
    renderPage(<Activities />, "/activities")
    await screen.findByText("Run 1")
    serve([activity("3")], 3)
    await userEvent.click(screen.getByRole("button", { name: "Show more" }))
    expect(await screen.findByText("Run 3")).toBeInTheDocument()
    expect(fetchActivityLog).toHaveBeenLastCalledWith(expect.anything(), 2, 50)
    expect(screen.queryByRole("button", { name: "Show more" })).toBeNull()
  })

  it("tells an empty search apart from an empty history", async () => {
    serve([])
    const view = renderPage(<Activities />, "/activities?q=zzz")
    expect(await screen.findByText(/No activities match/)).toBeInTheDocument()
    view.unmount()
    renderPage(<Activities />, "/activities")
    expect(await screen.findByText(/No activities yet/)).toBeInTheDocument()
  })
})
