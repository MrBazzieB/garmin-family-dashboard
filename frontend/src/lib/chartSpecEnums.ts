import type { components } from "@/lib/api.gen"

type Spec = components["schemas"]["ChartSpec"]

// The Literal fields of chart_spec.ChartSpec, in display order. `satisfies`
// rejects a value the schema lacks; Covers rejects a schema value the array
// lacks, so a backend change fails the type-check until the array follows.
export const CHART_RANGES = ["7d", "30d", "90d", "1y", "custom"] as const satisfies readonly NonNullable<Spec["range"]>[]
export const CHART_KINDS = ["line", "bar", "area", "stacked_bar"] as const satisfies readonly NonNullable<Spec["chart"]>[]
export const GRANULARITIES = ["day", "week"] as const satisfies readonly NonNullable<Spec["granularity"]>[]

type Covers<Values extends readonly string[], Field extends Values[number]> = Field

export type ChartRange = Covers<typeof CHART_RANGES, NonNullable<Spec["range"]>>
export type ChartKind = Covers<typeof CHART_KINDS, NonNullable<Spec["chart"]>>
export type Granularity = Covers<typeof GRANULARITIES, NonNullable<Spec["granularity"]>>
export type RangePreset = Exclude<ChartRange, "custom">

// Ranges that need no dates: everything but "custom".
export const RANGE_PRESETS: readonly RangePreset[] = CHART_RANGES.filter(
  (r): r is RangePreset => r !== "custom",
)

export function isRangePreset(value: string | null): value is RangePreset {
  return (RANGE_PRESETS as readonly string[]).includes(value ?? "")
}
