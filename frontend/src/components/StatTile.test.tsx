import { render, screen } from "@testing-library/react"
import { describe, expect, it } from "vitest"
import { StatTile } from "./StatTile"

describe("StatTile", () => {
  it("shows the label and a thousands-separated value", () => {
    render(<StatTile label="Steps today" value={12384} unit="steps" />)
    expect(screen.getByText("Steps today")).toBeInTheDocument()
    expect(screen.getByText("12,384")).toBeInTheDocument()
  })

  it("renders an em dash when the value is missing so the tile never looks broken", () => {
    render(<StatTile label="Steps today" value={null} />)
    expect(screen.getByText("—")).toBeInTheDocument()
  })

  it("labels a positive delta as an increase for screen readers, not colour alone", () => {
    render(<StatTile label="Steps" value={100} deltaPct={8} />)
    expect(screen.getByText(/8%/)).toBeInTheDocument()
    expect(screen.getByLabelText(/increase/i)).toBeInTheDocument()
  })
})
