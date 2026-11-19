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
  it("describes an open custom chart by its title and effective range", () => {
    const chart = { title: "My weight", spec: { metric: "weight_kg", range: "7d" as const } }
    expect(pageContext("/", "?detail=custom-0&range=banana", chart)).toBe(
      'Viewing the "My weight" chart (weight_kg, range 7d)',
    )
  })
  it("describes an open chart on a saved dashboard", () => {
    const chart = {
      title: "Sleep vs HR",
      spec: {
        metric: "sleep_hours",
        compare_to: "resting_hr",
        range: "custom" as const,
        start: "2026-07-01",
        end: "2026-07-09",
      },
    }
    expect(pageContext("/dashboards/7", "?detail=0", chart)).toBe(
      'Viewing saved dashboard 7, the "Sleep vs HR" chart (sleep_hours vs resting_hr, range 2026-07-01 to 2026-07-09)',
    )
  })
  it("says nothing about an unresolved custom key", () => {
    expect(pageContext("/", "?detail=custom-0&range=30d")).toBeNull()
  })
  it("ignores a stale open chart when no drill-down is in the URL", () => {
    const chart = { title: "Steps", spec: { metric: "steps" } }
    expect(pageContext("/", "", chart)).toBeNull()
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
