import { describe, expect, it } from "vitest"
import { RANGE_PRESETS, isRangePreset } from "@/lib/chartSpecEnums"

describe("chartSpecEnums", () => {
  it("derives the presets as every range but custom, in order", () => {
    expect(RANGE_PRESETS).toEqual(["7d", "30d", "90d", "1y"])
    expect(isRangePreset("90d")).toBe(true)
    expect(isRangePreset("custom")).toBe(false)
    expect(isRangePreset(null)).toBe(false)
  })
})
