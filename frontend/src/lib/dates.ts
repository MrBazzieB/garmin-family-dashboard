import type { Granularity } from "@/lib/chartSpecEnums"

// Calendar dates only. Never toISOString() and never new Date("YYYY-MM-DD"):
// both route through UTC and shift the day west of UTC.

const ISO_DATE = /^\d{4}-\d{2}-\d{2}$/

export function toISODate(d: Date): string {
  const month = String(d.getMonth() + 1).padStart(2, "0")
  const day = String(d.getDate()).padStart(2, "0")
  return `${d.getFullYear()}-${month}-${day}`
}

export function fromISODate(s: string): Date {
  const [year, month, day] = s.split("-").map(Number)
  return new Date(year, month - 1, day)
}

export function isISODate(s: string | null | undefined): s is string {
  if (!s || !ISO_DATE.test(s)) return false
  // Round-tripping rejects overflow like 2026-02-31, which Date silently
  // rolls forward to 2026-03-03.
  return toISODate(fromISODate(s)) === s
}

// A chart point's label. Weekly points are keyed by their week's Monday,
// which as a bare date would read like a single day.
export function bucketLabel(date: string, granularity?: Granularity): string {
  if (granularity !== "week" || !isISODate(date)) return date
  const monday = fromISODate(date)
  return `Week of ${monday.getDate()} ${monday.toLocaleString("en", { month: "short" })}`
}
