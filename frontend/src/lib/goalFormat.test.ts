import { describe, expect, it } from "vitest"
import { describeGoal, formatTarget, formatValue } from "@/lib/goalFormat"

describe("goalFormat", () => {
  it("formats integers with grouping and fractions to one place", () => {
    expect(formatValue(70000, "steps")).toBe("70,000 steps")
    expect(formatValue(7.25, "")).toBe("7.3")
    expect(formatValue(5, null)).toBe("5")
  })

  it("prefixes the comparison glyph", () => {
    expect(formatTarget({ comparison: "at_least", target: 8, unit: "h" })).toBe("≥ 8 h")
    expect(formatTarget({ comparison: "at_most", target: 55, unit: "bpm" })).toBe("≤ 55 bpm")
  })

  it("describes a goal with its period", () => {
    expect(
      describeGoal({ label: "Steps", comparison: "at_least", target: 70000, unit: "steps", period: "week" }),
    ).toBe("Steps ≥ 70,000 steps per week")
  })
})
