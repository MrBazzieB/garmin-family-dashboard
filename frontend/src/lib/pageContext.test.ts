import { describe, expect, it } from "vitest"
import { pageContext } from "@/lib/pageContext"

describe("pageContext", () => {
  it("describes an activity page", () => {
    expect(pageContext("/activity/123", "")).toBe("Viewing activity 123")
  })
  it("describes a day page", () => {
    expect(pageContext("/day/2026-07-29", "")).toBe(
      "Viewing the day view for 2026-07-29",
    )
  })
  it("describes an open drill-down on the dashboard", () => {
    expect(pageContext("/", "?detail=resting_hr&range=90d")).toBe(
      "Viewing a resting_hr chart, range 90d",
    )
  })
  it("describes a saved dashboard", () => {
    expect(pageContext("/dashboards/7", "")).toBe("Viewing saved dashboard 7")
  })
  it("returns null on plain pages", () => {
    expect(pageContext("/", "")).toBeNull()
    expect(pageContext("/settings", "")).toBeNull()
  })
  it("caps length at 500", () => {
    const ctx = pageContext("/day/2026-07-29", "?x=" + "y".repeat(600))
    expect((ctx ?? "").length).toBeLessThanOrEqual(500)
  })
})
