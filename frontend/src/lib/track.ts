import type { Sport, Track } from "@/lib/api"
import { speedValue } from "@/lib/format"

export type TrackRow = {
  index: number
  seconds: number
  km: number | null
  heartRate: number | null
  // In the sport's own unit; see speedStyle().
  speed: number | null
  elevation: number | null
}

const SMOOTH = 2

function average(column: (number | null)[], at: number): number | null {
  const near = column.slice(Math.max(0, at - SMOOTH), at + SMOOTH + 1).filter((v) => v !== null)
  return near.length ? near.reduce((a, b) => a + b, 0) / near.length : null
}

// Chart rows. Speed is averaged over its neighbours, and moments much slower
// than typical (a traffic light) are gaps: as a pace they tend to infinity and
// would flatten the rest of the line.
export function trackRows(track: Track, sport: Sport): TrackRow[] {
  const speeds = track.speed_mps ?? null
  const moving = (speeds ?? []).filter((v): v is number => v !== null && v > 0).sort((a, b) => a - b)
  const floor = (moving[Math.floor(moving.length / 2)] ?? 0) * 0.4
  return track.seconds.map((seconds, index) => {
    const mps = speeds ? average(speeds, index) : null
    const metres = track.distance_m?.[index] ?? null
    return {
      index,
      seconds,
      km: metres === null ? null : metres / 1000,
      heartRate: track.heart_rate?.[index] ?? null,
      speed: mps !== null && mps > floor ? speedValue(sport, mps) : null,
      elevation: track.elevation_m?.[index] ?? null,
    }
  })
}

export type RoutePoint = { index: number; x: number; y: number }

// The route scaled to fit a width x height box, north up. Longitude degrees
// shrink towards the poles, so they are scaled by the latitude's cosine.
export function routePoints(track: Track, width: number, height: number, padding = 12): RoutePoint[] {
  const raw = track.seconds.flatMap((_, index) => {
    const lat = track.lat?.[index]
    const lon = track.lon?.[index]
    return lat == null || lon == null ? [] : [{ index, lat, lon }]
  })
  if (raw.length < 2) return []
  const lats = raw.map((p) => p.lat)
  const lons = raw.map((p) => p.lon)
  const [south, north] = [Math.min(...lats), Math.max(...lats)]
  const [west, east] = [Math.min(...lons), Math.max(...lons)]
  const squeeze = Math.cos((((north + south) / 2) * Math.PI) / 180)
  const wide = (east - west) * squeeze
  const tall = north - south
  // A treadmill with GPS on records one spot: that is no route.
  if (Math.max(wide, tall) < 1e-4) return []
  const scale = Math.min((width - padding * 2) / (wide || 1e-9), (height - padding * 2) / (tall || 1e-9))
  const left = (width - wide * scale) / 2
  const top = (height - tall * scale) / 2
  return raw.map((p) => ({
    index: p.index,
    x: left + (p.lon - west) * squeeze * scale,
    y: top + (north - p.lat) * scale,
  }))
}
