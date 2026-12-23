import { describe, expect, it } from "vitest"
import { formatAgo, formatClock, formatDay, formatDuration, formatSpeed } from "./format"

describe("formatDuration", () => {
  it("carries minutes that round up to an hour", () => {
    expect(formatDuration(7180)).toBe("2h 0m")
    expect(formatDuration(3590)).toBe("1h 0m")
    expect(formatDuration(2700)).toBe("45m")
    expect(formatDuration(null)).toBe("—")
  })
})

describe("formatClock", () => {
  it("carries seconds that round up to a minute", () => {
    expect(formatClock(419.7)).toBe("7:00")
    expect(formatClock(3599.6)).toBe("1:00:00")
  })
})

describe("formatSpeed", () => {
  it("speaks each sport's language", () => {
    expect(formatSpeed("run", 2.5)).toBe("6:40 /km")
    expect(formatSpeed("ride", 7.5)).toBe("27.0 km/h")
    expect(formatSpeed("swim", 0.8)).toBe("2:05 /100 m")
  })

  it("has nothing to say about standing still", () => {
    expect(formatSpeed("run", 0)).toBeNull()
    expect(formatSpeed("ride", null)).toBeNull()
  })
})

describe("formatDay", () => {
  it("names the year only when it isn't this one", () => {
    const today = new Date(2026, 11, 23)
    expect(formatDay("2026-01-05", today)).toBe("5 Jan")
    expect(formatDay("2025-12-31", today)).toBe("31 Dec 2025")
  })
})

describe("formatAgo", () => {
  it("reads the server's UTC timestamps as UTC", () => {
    const now = new Date("2026-12-23T10:00:00Z")
    expect(formatAgo("2026-12-23 09:59:40", now)).toBe("just now")
    expect(formatAgo("2026-12-23 09:15:00", now)).toBe("45 min ago")
    expect(formatAgo("2026-12-23 07:00:00", now)).toBe("3 h ago")
    expect(formatAgo("2026-12-20 07:00:00", now)).toBe("3 days ago")
  })
})
