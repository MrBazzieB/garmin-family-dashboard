import { describe, expect, it } from "vitest"
import type { Track } from "@/lib/api"
import { routePoints, trackRows } from "./track"

const track = (over: Partial<Track>): Track =>
  ({
    seconds: [0, 1, 2, 3],
    distance_m: null,
    heart_rate: null,
    speed_mps: null,
    elevation_m: null,
    cadence: null,
    power: null,
    lat: null,
    lon: null,
    ...over,
  }) as Track

describe("trackRows", () => {
  it("leaves a gap where the runner stood still instead of an endless pace", () => {
    const speeds = [...Array(10).fill(3), ...Array(10).fill(0), ...Array(10).fill(3)]
    const rows = trackRows(track({ seconds: speeds.map((_, i) => i), speed_mps: speeds }), "run")
    expect(rows[2].speed).toBeCloseTo(333.3, 0)
    expect(rows[15].speed).toBeNull()
    expect(Math.max(...rows.map((r) => r.speed ?? 0))).toBeLessThan(1000)
  })
})

describe("routePoints", () => {
  it("keeps north up and doesn't stretch longitude away from the equator", () => {
    // A square on the ground at 60°N: a degree of longitude is half as wide.
    const points = routePoints(track({ lat: [60, 60.01, 60.01, 60], lon: [10, 10, 10.02, 10.02] }), 200, 200, 0)
    const [southWest, northWest, northEast] = points
    expect(northWest.y).toBeLessThan(southWest.y)
    const tall = southWest.y - northWest.y
    const wide = northEast.x - northWest.x
    expect(wide / tall).toBeCloseTo(1, 1)
  })

  it("draws nothing for a treadmill or a track without positions", () => {
    expect(routePoints(track({ lat: [60, 60, 60, 60], lon: [10, 10, 10, 10] }), 200, 200)).toEqual([])
    expect(routePoints(track({}), 200, 200)).toEqual([])
  })

  it("remembers which sample a point came from when some have no position", () => {
    const points = routePoints(track({ lat: [null, 1, null, 2], lon: [null, 1, null, 2] }), 100, 100)
    expect(points.map((p) => p.index)).toEqual([1, 3])
  })
})
