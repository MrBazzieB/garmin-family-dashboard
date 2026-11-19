import { describe, expect, it } from "vitest"
import { CHART_KINDS, CHART_RANGES, GRANULARITIES, RANGE_PRESETS, isRangePreset } from "@/lib/chartSpecEnums"
import source from "@/lib/chartSpecEnums.ts?raw"

describe("chartSpecEnums", () => {
  it("derives the presets as every range but custom, in order", () => {
    expect(RANGE_PRESETS).toEqual(["7d", "30d", "90d", "1y"])
    expect(isRangePreset("90d")).toBe(true)
    expect(isRangePreset("custom")).toBe(false)
    expect(isRangePreset(null)).toBe(false)
  })

  it("keeps each mirrored enum a single-line literal for the backend contract test", () => {
    const lines = Object.fromEntries(
      [...source.matchAll(/^export const (\w+) = (\[.*\]) as const$/gm)].map((m) => [m[1], JSON.parse(m[2])]),
    )
    expect(lines).toEqual({
      CHART_RANGES: [...CHART_RANGES],
      CHART_KINDS: [...CHART_KINDS],
      GRANULARITIES: [...GRANULARITIES],
    })
  })
})
