import type { LayoutCard } from "@/lib/api"

export const BUILTIN_CARDS: { id: string; name: string }[] = [
  { id: "body_battery_hero", name: "Body Battery" },
  { id: "steps_tile", name: "Steps today" },
  { id: "sleep_tile", name: "Sleep last night" },
  { id: "resting_hr_tile", name: "Resting heart rate" },
  { id: "vo2max_tile", name: "VO2 max" },
  { id: "chart_steps", name: "Steps chart" },
  { id: "chart_sleep", name: "Sleep chart" },
  { id: "chart_resting_hr", name: "Resting HR chart" },
  { id: "chart_training_load", name: "Training load chart" },
  { id: "chart_readiness", name: "Training readiness chart" },
  { id: "chart_vo2max", name: "VO2 max chart" },
  { id: "chart_hrv", name: "HRV chart" },
  { id: "chart_endurance", name: "Endurance score chart" },
  { id: "goals", name: "Goals" },
  { id: "race_predictions", name: "Race predictions" },
  { id: "gear", name: "Gear" },
  { id: "upcoming_races", name: "Upcoming races" },
  { id: "recent_activities", name: "Recent activities" },
]

export const DEFAULT_LAYOUT: LayoutCard[] = BUILTIN_CARDS.map((c) => ({ kind: "builtin", id: c.id }))
