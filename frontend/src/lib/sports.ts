import { Bike, Dumbbell, Footprints, Mountain, Timer, Waves, type LucideIcon } from "lucide-react"
import type { Sport } from "@/lib/api"

export const SPORTS: Record<Sport, { label: string; icon: LucideIcon }> = {
  run: { label: "Running", icon: Timer },
  ride: { label: "Cycling", icon: Bike },
  swim: { label: "Swimming", icon: Waves },
  walk: { label: "Walking", icon: Footprints },
  hike: { label: "Hiking", icon: Mountain },
  strength: { label: "Strength", icon: Dumbbell },
  other: { label: "Other", icon: Timer },
}
