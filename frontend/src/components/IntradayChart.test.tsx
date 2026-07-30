import { render, screen } from "@testing-library/react"
import { describe, expect, it } from "vitest"
import { IntradayChart, fmtClock } from "@/components/IntradayChart"
import type { IntradaySeries } from "@/lib/api"

const series: IntradaySeries = {
  series: "heart_rate",
  label: "Heart rate",
  unit: "bpm",
  points: [
    { offset_seconds: 900, value: 62 },
    { offset_seconds: 21600, value: 55 },
  ],
}

describe("IntradayChart", () => {
  it("renders the series label and unit", () => {
    render(<IntradayChart series={series} activities={[]} />)
    expect(screen.getByText("Heart rate")).toBeInTheDocument()
    expect(screen.getByText("bpm")).toBeInTheDocument()
  })

  it("formats clock ticks from offsets, not UTC timestamps", () => {
    // fmtClock is pure offset math: 21600 s is 06:00 in every timezone.
    // (TZ is pinned to America/New_York; if the implementation routed
    // through Date/toISOString this would render 01:00 or 02:00.)
    expect(fmtClock(21600)).toBe("06:00")
  })

  it("renders nothing for an empty series", () => {
    const { container } = render(
      <IntradayChart
        series={{ ...series, points: [] }}
        activities={[]}
      />,
    )
    expect(container).toBeEmptyDOMElement()
  })
})
