import { render, screen } from "@testing-library/react"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { UpcomingRacesCard } from "./UpcomingRacesCard"
import type { RaceEvent } from "@/lib/api"

const race = (over: Partial<RaceEvent>): RaceEvent => ({
  event_id: 1,
  name: "HYROX",
  date: "2026-08-15",
  location: "Cape Town",
  event_type: "other",
  target_value: 8,
  target_unit: "kilometer",
  ...over,
})

describe("UpcomingRacesCard", () => {
  beforeEach(() => {
    // TZ is pinned to America/New_York; local noon avoids midnight edges.
    vi.useFakeTimers()
    vi.setSystemTime(new Date(2026, 7, 1, 12, 0, 0))
  })
  afterEach(() => {
    vi.useRealTimers()
  })

  it("shows name, date, location, target, and a day countdown", () => {
    render(<UpcomingRacesCard races={[race({})]} />)
    expect(screen.getByText("HYROX")).toBeInTheDocument()
    expect(screen.getByText("in 14 days")).toBeInTheDocument()
    expect(screen.getByText(/2026-08-15/)).toBeInTheDocument()
    expect(screen.getByText(/Cape Town/)).toBeInTheDocument()
    expect(screen.getByText(/8 km/)).toBeInTheDocument()
  })

  it("counts down through the UTC trap", () => {
    // 2026-08-02T00:00 in New York is 2026-08-01 in UTC. Parsing the race
    // date with new Date("YYYY-MM-DD") would land it at UTC midnight and
    // count one day short. fromISODate keeps it local.
    vi.setSystemTime(new Date(2026, 7, 1, 23, 30, 0))
    render(<UpcomingRacesCard races={[race({ date: "2026-08-02" })]} />)
    expect(screen.getByText("tomorrow")).toBeInTheDocument()
  })

  it("says 'today' on race day", () => {
    render(<UpcomingRacesCard races={[race({ date: "2026-08-01" })]} />)
    expect(screen.getByText("today")).toBeInTheDocument()
  })

  it("omits location and target when the sync stored NULLs", () => {
    render(
      <UpcomingRacesCard
        races={[race({ location: null, target_value: null, target_unit: null })]}
      />,
    )
    expect(screen.getByText("HYROX")).toBeInTheDocument()
    expect(screen.queryByText(/km/)).not.toBeInTheDocument()
    expect(screen.getByText("2026-08-15")).toBeInTheDocument()
  })

  it("renders nothing when there are no upcoming races", () => {
    const { container } = render(<UpcomingRacesCard races={[]} />)
    expect(container).toBeEmptyDOMElement()
  })

  it("says 'past' for a race dated yesterday", () => {
    // Clock is pinned to 2026-08-01; yesterday is 2026-07-31.
    render(<UpcomingRacesCard races={[race({ date: "2026-07-31" })]} />)
    expect(screen.getByText("past")).toBeInTheDocument()
  })
})
