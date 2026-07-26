import { render, screen } from "@testing-library/react"
import { describe, expect, it } from "vitest"
import { Vo2MaxTile } from "./Vo2MaxTile"
import type { Summary } from "@/lib/api"

const base: Summary = {
  date: "2026-07-26",
  steps: 12000,
  step_goal: 10000,
  sleep_hours: 7.7,
  resting_hr: 52,
  body_battery: 68,
  body_battery_sparkline: [],
  steps_delta_pct: null,
  readiness_score: null,
  readiness_level: null,
  readiness_feedback: null,
  vo2_max: null,
  vo2_max_measured_on: null,
  hrv_status: null,
  race_predictions: null,
}

describe("Vo2MaxTile", () => {
  it("shows the value with the date it was measured, not today's date", () => {
    // Garmin recomputes VO2 max only after a qualifying outdoor activity, so
    // presenting it as today's number would be a lie.
    render(<Vo2MaxTile summary={{ ...base, vo2_max: 44.4, vo2_max_measured_on: "2026-07-19" }} />)
    expect(screen.getByText("44.4")).toBeInTheDocument()
    expect(screen.getByText(/measured 19 Jul/i)).toBeInTheDocument()
  })

  it("renders an honest empty state when the user has no reading at all", () => {
    // One of the two live accounts is in exactly this state — indoor training
    // only. A blank tile or a zero would both be wrong.
    render(<Vo2MaxTile summary={base} />)
    expect(screen.getByText(/no vo2 max yet/i)).toBeInTheDocument()
    expect(screen.getByText(/outdoor run or ride with heart rate/i)).toBeInTheDocument()
  })

  it("treats a zero reading as a value, not as missing data", () => {
    // The guard must test the type, not the truthiness: a falsy check would
    // send a real 0 down the "no reading yet" path and hide it.
    render(<Vo2MaxTile summary={{ ...base, vo2_max: 0 }} />)
    expect(screen.getByText("0.0")).toBeInTheDocument()
    expect(screen.queryByText(/no vo2 max yet/i)).not.toBeInTheDocument()
  })

  it("keeps the tenths that the rounded Garmin value would hide", () => {
    render(<Vo2MaxTile summary={{ ...base, vo2_max: 44.5, vo2_max_measured_on: "2026-07-25" }} />)
    expect(screen.getByText("44.5")).toBeInTheDocument()
    expect(screen.queryByText("45")).not.toBeInTheDocument()
  })

  it("omits the measurement date when the API did not supply one", () => {
    render(<Vo2MaxTile summary={{ ...base, vo2_max: 44.5, vo2_max_measured_on: null }} />)
    expect(screen.getByText("44.5")).toBeInTheDocument()
    expect(screen.queryByText(/measured/i)).not.toBeInTheDocument()
  })
})
