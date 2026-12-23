import type { Sport } from "@/lib/api"
import { fromISODate, isISODate } from "@/lib/dates"

const pad = (n: number) => String(n).padStart(2, "0")

// "1h 5m", for how long something took.
export function formatDuration(seconds: number | null | undefined): string {
  if (!seconds) return "—"
  const minutes = Math.round(seconds / 60)
  const h = Math.floor(minutes / 60)
  return h ? `${h}h ${minutes % 60}m` : `${minutes}m`
}

// "1:05:09" or "5:09", for times where the seconds matter.
export function formatClock(seconds: number): string {
  const total = Math.round(seconds)
  const h = Math.floor(total / 3600)
  const m = Math.floor((total % 3600) / 60)
  return h ? `${h}:${pad(m)}:${pad(total % 60)}` : `${m}:${pad(total % 60)}`
}

export function formatKm(metres: number | null | undefined, digits = 1): string | null {
  return metres ? `${(metres / 1000).toFixed(digits)} km` : null
}

// Each sport reads speed its own way: runners in minutes per kilometre,
// swimmers per 100 metres, riders in km/h. Other sports have no useful speed.
type SpeedStyle = { label: string; unit: string; metres: number | null }

const PACE: SpeedStyle = { label: "Pace", unit: "/km", metres: 1000 }
const SPEED_STYLES: Record<Sport, SpeedStyle> = {
  run: PACE,
  walk: PACE,
  hike: PACE,
  swim: { label: "Pace", unit: "/100 m", metres: 100 },
  ride: { label: "Speed", unit: "km/h", metres: null },
  strength: PACE,
  other: PACE,
}

export const speedStyle = (sport: Sport): SpeedStyle => SPEED_STYLES[sport]

// The number a chart plots: seconds per distance for a pace, km/h otherwise.
export function speedValue(sport: Sport, mps: number | null | undefined): number | null {
  if (!mps || mps <= 0) return null
  const { metres } = SPEED_STYLES[sport]
  return metres === null ? mps * 3.6 : metres / mps
}

export function formatSpeedValue(sport: Sport, value: number): string {
  return SPEED_STYLES[sport].metres === null ? value.toFixed(1) : formatClock(value)
}

export function formatSpeed(sport: Sport, mps: number | null | undefined): string | null {
  const value = speedValue(sport, mps)
  if (value === null) return null
  return `${formatSpeedValue(sport, value)} ${SPEED_STYLES[sport].unit}`
}

// "23 Dec", or "23 Dec 2025" outside the current year.
export function formatDay(iso: string, today = new Date()): string {
  if (!isISODate(iso)) return iso
  const day = fromISODate(iso)
  const text = `${day.getDate()} ${day.toLocaleString("en", { month: "short" })}`
  return day.getFullYear() === today.getFullYear() ? text : `${text} ${day.getFullYear()}`
}

// SQLite's "YYYY-MM-DD HH:MM:SS" is UTC.
export function formatAgo(utc: string, now = new Date()): string {
  const minutes = Math.floor((now.getTime() - new Date(`${utc.replace(" ", "T")}Z`).getTime()) / 60_000)
  if (minutes < 1) return "just now"
  if (minutes < 60) return `${minutes} min ago`
  const hours = Math.floor(minutes / 60)
  if (hours < 24) return `${hours} h ago`
  const days = Math.floor(hours / 24)
  return days === 1 ? "yesterday" : `${days} days ago`
}
