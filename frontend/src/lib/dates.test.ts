import { describe, expect, it } from "vitest"
import { bucketLabel, fromISODate, isISODate, toISODate } from "./dates"

describe("toISODate", () => {
  it("reads local calendar fields so a date never slips a day", () => {
    // 21:30 local on 1 Jul. In America/New_York (UTC-4, pinned in vite.config.ts)
    // that is 01:30 UTC on 2 Jul, so toISOString().slice(0,10) would yield
    // "2026-07-02". Dailies are keyed by local calendar date (e271366), so a
    // shift here would silently query the wrong day. The evening hour matters:
    // a 00:30 fixture shifts the opposite way and passes even when broken.
    expect(toISODate(new Date(2026, 6, 1, 21, 30))).toBe("2026-07-01")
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

describe("bucketLabel", () => {
  it("names a weekly point by the Monday that starts it, across New Year", () => {
    expect(bucketLabel("2020-12-28", "week")).toBe("Week of 28 Dec")
  })

  it("leaves day points and unparseable dates as they are", () => {
    expect(bucketLabel("2020-12-28", "day")).toBe("2020-12-28")
    expect(bucketLabel("2020-12-28")).toBe("2020-12-28")
    expect(bucketLabel("2020-W52", "week")).toBe("2020-W52")
  })
})
