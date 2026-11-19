// Mirrors the Literal fields of chart_spec.ChartSpec. A backend contract test
// parses the three arrays below, so keep each a single-line literal.
export const CHART_RANGES = ["7d", "30d", "90d", "1y", "custom"] as const
export const CHART_KINDS = ["line", "bar", "area", "stacked_bar"] as const
export const GRANULARITIES = ["day", "week"] as const

export type ChartRange = (typeof CHART_RANGES)[number]
export type ChartKind = (typeof CHART_KINDS)[number]
export type Granularity = (typeof GRANULARITIES)[number]
export type RangePreset = Exclude<ChartRange, "custom">

// Ranges that need no dates: everything but "custom".
export const RANGE_PRESETS: readonly RangePreset[] = CHART_RANGES.filter(
  (r): r is RangePreset => r !== "custom",
)

export function isRangePreset(value: string | null): value is RangePreset {
  return (RANGE_PRESETS as readonly string[]).includes(value ?? "")
}
