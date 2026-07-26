import { render, screen } from "@testing-library/react"
import { describe, expect, it } from "vitest"
import { GearCard } from "./GearCard"
import type { GearItem } from "@/lib/api"

const shoe = (over: Partial<GearItem>): GearItem => ({
  gear_uuid: "u1",
  display_name: "OnCloud Flow",
  gear_type: "Shoes",
  status: "active",
  date_begin: "2025-01-01",
  date_end: null,
  total_distance: 494579,
  total_activities: 52,
  maximum_meters: 800000,
  needs_replacement: false,
  ...over,
})

describe("GearCard", () => {
  it("shows accumulated distance in kilometres, not metres", () => {
    render(<GearCard gear={[shoe({})]} />)
    expect(screen.getByText(/495 km/)).toBeInTheDocument()
    expect(screen.getByText(/52 activities/)).toBeInTheDocument()
  })

  it("flags gear the API marked as past its replacement threshold", () => {
    render(<GearCard gear={[shoe({ needs_replacement: true })]} />)
    expect(screen.getByText(/replace/i)).toBeInTheDocument()
  })

  it("does not flag gear with no threshold set", () => {
    // Garmin leaves maximumMeters at 0 when unset; the API already resolves
    // this to needs_replacement=false, and the card must trust that.
    render(<GearCard gear={[shoe({ maximum_meters: 0, needs_replacement: false })]} />)
    expect(screen.queryByText(/replace/i)).not.toBeInTheDocument()
  })

  it("suppresses stats when the API returned null distance rather than showing 0 km", () => {
    // sync/snapshot.py omits both stat columns when get_gear_stats fails, so a
    // first-seen item can have NULL total_distance. The un-fixed code renders
    // "0 km · 0 activities", which the user reads as a fact.
    render(<GearCard gear={[shoe({ total_distance: null, total_activities: null })]} />)
    expect(screen.getByText("OnCloud Flow")).toBeInTheDocument()
    expect(screen.queryByText(/0 km/)).not.toBeInTheDocument()
  })

  it("omits only the missing half when one stat column synced and the other did not", () => {
    // sync writes total_distance and total_activities independently, so a
    // partial stats payload leaves one NULL. "495 km · 0 activities" reads as
    // fact for a shoe with 52 runs on it.
    render(<GearCard gear={[shoe({ total_activities: null })]} />)
    expect(screen.getByText(/495 km/)).toBeInTheDocument()
    expect(screen.queryByText(/activities/)).not.toBeInTheDocument()
  })

  it("renders nothing when the user has no gear registered", () => {
    const { container } = render(<GearCard gear={[]} />)
    expect(container).toBeEmptyDOMElement()
  })
})
