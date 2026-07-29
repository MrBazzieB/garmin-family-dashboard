import { render, screen } from "@testing-library/react"
import { describe, expect, it } from "vitest"
import { SplitsTable } from "./SplitsTable"
import type { SplitRow } from "@/lib/api"

const split = (over: Partial<SplitRow>): SplitRow => ({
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
  ...over,
})

describe("SplitsTable", () => {
  it("derives pace (min/km) from speed instead of showing raw m/s", () => {
    render(<SplitsTable splits={[split({})]} />)
    // 1000m / 2.468 mps = 405.2s → 6:45 min/km
    expect(screen.getByText("6:45")).toBeInTheDocument()
  })

  it("shows a dash for pace on a zero-distance split within a multi-split run rather than Infinity", () => {
    // Real runs can have a paused/odd lap with distance_m:0 alongside normal laps.
    // The table must render (because distance-bearing splits exist), and the
    // zero-distance row must show "—" for pace — never Infinity or NaN.
    render(
      <SplitsTable
        splits={[
          split({}),
          split({ split_index: 2, distance_m: 0, avg_speed_mps: 0 }),
        ]}
      />,
    )
    expect(screen.getByText("Splits")).toBeInTheDocument()
    expect(screen.getAllByText("—").length).toBeGreaterThan(0)
    expect(screen.queryByText(/Infinity|NaN/)).not.toBeInTheDocument()
  })

  it("rounds pace to 7:00 instead of 6:60 when fractional seconds round up to 60", () => {
    // 1000 / 2.3826 ≈ 419.73s → rounds to 420s → 7:00, not 6:60
    render(<SplitsTable splits={[split({ avg_speed_mps: 2.3826 })]} />)
    expect(screen.getByText("7:00")).toBeInTheDocument()
    expect(screen.queryByText("6:60")).not.toBeInTheDocument()
  })

  it("renders nothing when no split covers any distance", () => {
    // Real strength laps carry a recorded 0.0 speed (not null). A single split
    // with distance_m:0 and avg_speed_mps:0 is exactly the strength-activity
    // shape and must produce an empty DOM, not a one-row all-dash table.
    const { container: strengthContainer } = render(
      <SplitsTable splits={[split({ distance_m: 0, avg_speed_mps: 0 })]} />,
    )
    expect(strengthContainer).toBeEmptyDOMElement()

    // A distance-bearing split must still render the table.
    render(<SplitsTable splits={[split({})]} />)
    expect(screen.getByText("Splits")).toBeInTheDocument()
  })
})
