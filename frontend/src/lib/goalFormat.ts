import type { GoalComparison } from "@/lib/api"

type Target = { comparison: GoalComparison; target: number; unit: string | null }

export function formatValue(value: number, unit: string | null): string {
  const rounded = Number.isInteger(value)
    ? value.toLocaleString()
    : value.toLocaleString(undefined, { maximumFractionDigits: 1 })
  return unit ? `${rounded} ${unit}` : rounded
}

// "≥ 70,000 steps"
export function formatTarget({ comparison, target, unit }: Target): string {
  return `${comparison === "at_least" ? "≥" : "≤"} ${formatValue(target, unit)}`
}

// "Steps ≥ 70,000 steps per week"
export function describeGoal(goal: Target & { label: string; period: string }): string {
  return `${goal.label} ${formatTarget(goal)} per ${goal.period}`
}
