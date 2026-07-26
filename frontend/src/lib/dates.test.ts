// The UTC-shift bug this module exists to prevent is invisible at UTC+0, so
// these tests would be vacuous on a UTC CI runner. Pin a negative-offset zone.
process.env.TZ = "America/New_York"

import { describe, expect, it } from "vitest"
import { fromISODate, isISODate, toISODate } from "./dates"

describe("toISODate", () => {
  it("reads local calendar fields so a date never slips a day", () => {
    // 00:30 local on 1 Jul. toISOString() would yield "2026-06-30" anywhere
    // west of UTC. Dailies are keyed by local calendar date (e271366), so a
    // shift here would silently query the wrong day.
    expect(toISODate(new Date(2026, 6, 1, 0, 30))).toBe("2026-07-01")
  })

  it("zero-pads month and day so the API always gets YYYY-MM-DD", () => {
    expect(toISODate(new Date(2026, 0, 5))).toBe("2026-01-05")
  })
})

describe("fromISODate", () => {
  it("builds local midnight, not UTC midnight", () => {
    // new Date("2026-07-09") is UTC midnight and renders as the 8th in
    // negative-offset zones, which would mis-highlight the calendar.
    expect(fromISODate("2026-07-09").getDate()).toBe(9)
  })

  it("returns local midnight so the calendar highlights the right cell", () => {
    // new Date("2026-07-09") is UTC midnight, which is some other hour
    // locally. The local constructor is always 00:00.
    const d = fromISODate("2026-07-09")
    expect(d.getHours()).toBe(0)
    expect(d.getMinutes()).toBe(0)
  })

  it("round-trips through toISODate", () => {
    expect(toISODate(fromISODate("2026-07-09"))).toBe("2026-07-09")
  })
})

describe("isISODate", () => {
  it("accepts a real calendar date", () => {
    expect(isISODate("2026-07-09")).toBe(true)
  })

  it("rejects absent, malformed, and overflowed values", () => {
    // These arrive from hand-edited or truncated shared URLs. Letting one
    // through means a 422 from the API instead of a usable dashboard.
    for (const bad of [null, undefined, "", "banana", "2026-7-9", "2026-02-31"]) {
      expect(isISODate(bad)).toBe(false)
    }
  })
})
