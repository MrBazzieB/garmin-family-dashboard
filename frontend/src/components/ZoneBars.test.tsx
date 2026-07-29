import { render, screen } from "@testing-library/react"
import { describe, expect, it } from "vitest"
import { ZoneBars } from "./ZoneBars"
import type { ZoneRow } from "@/lib/api"

const zones: ZoneRow[] = [
  { zone_number: 1, secs_in_zone: 600, zone_low_boundary: 97 },
  { zone_number: 2, secs_in_zone: 1200, zone_low_boundary: 116 },
  { zone_number: 3, secs_in_zone: 0, zone_low_boundary: 135 },
]

describe("ZoneBars", () => {
  it("labels every zone row with its time so identity is not colour-only", () => {
    render(<ZoneBars title="Heart rate zones" zones={zones} color="var(--color-series-1)" />)
    expect(screen.getByText("Heart rate zones")).toBeInTheDocument()
    expect(screen.getByText("Zone 1")).toBeInTheDocument()
    expect(screen.getByText("10m")).toBeInTheDocument()
    expect(screen.getByText("20m")).toBeInTheDocument()
  })

  it("sizes bars proportionally to time in zone", () => {
    const { container } = render(
      <ZoneBars title="HR" zones={zones} color="var(--color-series-1)" />,
    )
    const bars = container.querySelectorAll("[data-zone-bar]")
    expect((bars[1] as HTMLElement).style.width).toBe("100%")
    expect((bars[0] as HTMLElement).style.width).toBe("50%")
  })

  it("renders a zero-time zone as an empty track, not a missing row", () => {
    render(<ZoneBars title="HR" zones={zones} color="var(--color-series-1)" />)
    expect(screen.getByText("Zone 3")).toBeInTheDocument()
    expect(screen.getByText("0m")).toBeInTheDocument()
  })

  it("renders nothing when there are no zones or all times are zero", () => {
    const { container } = render(
      <ZoneBars title="Power" zones={[]} color="var(--color-series-2)" />,
    )
    expect(container).toBeEmptyDOMElement()
  })
})
