import { render, screen } from "@testing-library/react"
import { describe, expect, it } from "vitest"
import { MetricChart } from "./MetricChart"
import type { Series } from "@/lib/api"

const steps: Series = {
  metric: "steps",
  label: "Steps",
  unit: "steps",
  points: [
    { date: "2026-07-20", value: 10000 },
    { date: "2026-07-21", value: 11000 },
  ],
}

const rhr: Series = { ...steps, metric: "resting_hr", label: "Resting heart rate", unit: "bpm" }

describe("MetricChart", () => {
  it("shows an empty state instead of an axis-only chart when there is no data", () => {
    render(<MetricChart series={[{ ...steps, points: [] }]} chart="line" />)
    expect(screen.getByText(/no data/i)).toBeInTheDocument()
  })

  it("renders a legend when two series are plotted so identity is not colour-only", () => {
    render(<MetricChart series={[steps, rhr]} chart="line" />)
    expect(screen.getByText("Steps")).toBeInTheDocument()
    expect(screen.getByText("Resting heart rate")).toBeInTheDocument()
  })

  it("omits the legend for a single series because the title already names it", () => {
    const { container } = render(<MetricChart series={[steps]} chart="line" />)
    expect(container.querySelector(".recharts-legend-wrapper")).toBeNull()
  })
})
