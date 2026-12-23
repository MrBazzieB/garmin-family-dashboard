import { useQuery } from "@tanstack/react-query"
import { Link, useParams } from "react-router"
import { ActivityTrack } from "@/components/ActivityTrack"
import { AppHeader } from "@/components/AppHeader"
import { SimilarEfforts } from "@/components/SimilarEfforts"
import { SplitsTable } from "@/components/SplitsTable"
import { ZoneBars } from "@/components/ZoneBars"
import { Skeleton } from "@/components/ui/skeleton"
import {
  fetchActivityDetail,
  type ActivityDetail as ActivityDetailData,
  type ActivityWeather,
  type ExerciseSet,
} from "@/lib/api"
import { formatDuration, formatSpeed, speedStyle } from "@/lib/format"
import { QueryState } from "@/lib/queryState"
import { cn } from "@/lib/utils"
import { panelClass } from "@/components/Panel"

const toCelsius = (f: number) => Math.round(((f - 32) * 5) / 9)

// "LATERAL_RAISE" → "Lateral raise"
function exerciseName(set: ExerciseSet) {
  const best = set.exercises[0]?.name ?? set.exercises[0]?.category
  if (!best) return "Unknown exercise"
  const words = best.toLowerCase().replaceAll("_", " ")
  return words.charAt(0).toUpperCase() + words.slice(1)
}

function WeatherLine({ weather }: { weather: ActivityWeather }) {
  if (weather.temp_f == null) return null
  const parts = [`${toCelsius(weather.temp_f)}°C`]
  if (weather.description) parts.push(weather.description)
  if (weather.humidity_pct != null) parts.push(`${weather.humidity_pct}% humidity`)
  if (weather.wind_mph != null) parts.push(`wind ${Math.round(weather.wind_mph * 1.609)} km/h`)
  return (
    <p className="text-sm text-[var(--color-ink-secondary)]">{parts.join(" · ")}</p>
  )
}

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <p className="text-xs text-[var(--color-ink-muted)]">{label}</p>
      <p className="text-lg font-semibold tabular-nums">{value}</p>
    </div>
  )
}

export default function ActivityDetail() {
  const { id } = useParams<{ id: string }>()
  const query = useQuery({
    queryKey: ["activity", id],
    queryFn: () => fetchActivityDetail(id!),
    enabled: Boolean(id),
  })

  return (
    <QueryState
      query={query}
      loading={
        <main className="mx-auto max-w-3xl space-y-4 p-4 sm:p-6">
          <Skeleton className="h-8 w-64" />
          <Skeleton className="h-[200px] w-full" />
        </main>
      }
      notFound={
        <main className="mx-auto max-w-3xl p-4 sm:p-6">
          <p className="text-sm text-[var(--color-ink-muted)]">Activity not found.</p>
          <Link className="text-sm underline" to="/">
            Back to dashboard
          </Link>
        </main>
      }
      error={
        <main className="mx-auto max-w-3xl p-4 sm:p-6">
          <p className="text-sm text-[var(--color-ink-muted)]">Something went wrong loading this activity.</p>
          <Link className="text-sm underline" to="/">Back to dashboard</Link>
        </main>
      }
    >
      {(data) => <ActivityView data={data} />}
    </QueryState>
  )
}

function ActivityView({ data }: { data: ActivityDetailData }) {
  const { activity, sport, splits, hr_zones, power_zones, weather, exercise_sets, gear } = data
  const speed = formatSpeed(sport, activity.avg_speed_mps)
  const activeSets = (exercise_sets ?? []).filter((s) => s.setType === "ACTIVE")

  return (
    <div className="min-h-screen">
      <AppHeader title={activity.name ?? activity.activity_type ?? "Activity"} />
      <main className="mx-auto max-w-3xl space-y-6 p-4 sm:p-6">
        <header className="space-y-1">
          <p className="text-sm text-[var(--color-ink-muted)]">
            <Link className="underline" to={`/day/${activity.date}`}>
              {activity.date}
            </Link>
            {activity.activity_type ? ` · ${activity.activity_type.replaceAll("_", " ")}` : ""}
          </p>
          {weather && <WeatherLine weather={weather} />}
          {gear.length > 0 && (
            <p className="text-sm text-[var(--color-ink-secondary)]">
              Gear: {gear.map((g) => g.name ?? g.uuid).join(", ")}
            </p>
          )}
        </header>

      <section className={cn(panelClass, "grid grid-cols-3 gap-4 sm:grid-cols-6")}>
        {activity.distance_m != null && activity.distance_m > 0 && (
          <Stat label="Distance" value={`${(activity.distance_m / 1000).toFixed(2)} km`} />
        )}
        <Stat label="Time" value={formatDuration(activity.duration_seconds)} />
        {speed && <Stat label={speedStyle(sport).label} value={speed} />}
        {activity.avg_hr != null && <Stat label="Avg HR" value={String(activity.avg_hr)} />}
        {activity.max_hr != null && <Stat label="Max HR" value={String(activity.max_hr)} />}
        {activity.calories != null && <Stat label="Calories" value={String(activity.calories)} />}
        {activity.elevation_gain_m != null && activity.elevation_gain_m > 0 && (
          <Stat label="Climb" value={`${Math.round(activity.elevation_gain_m)} m`} />
        )}
        {activity.training_load != null && (
          <Stat label="Load" value={String(Math.round(activity.training_load))} />
        )}
      </section>

      {data.track && <ActivityTrack track={data.track} sport={sport} />}
      <SimilarEfforts id={activity.activity_id} sport={sport} efforts={data.similar} />

      <ZoneBars title="Heart rate zones" zones={hr_zones} color="var(--color-series-1)" />
      <ZoneBars title="Power zones" zones={power_zones} color="var(--color-series-2)" />
      <SplitsTable splits={splits} sport={sport} />

      {activeSets.length > 0 && (
        <section>
          <p className="mb-2 text-sm font-semibold">Exercise sets</p>
          <ul className="divide-y divide-[var(--color-hairline)] text-sm">
            {activeSets.map((set, index) => (
              <li key={index} className="flex items-baseline justify-between py-2">
                <span>{exerciseName(set)}</span>
                <span className="text-xs text-[var(--color-ink-secondary)]">
                  {set.repetitionCount != null ? `${set.repetitionCount} reps` : ""}
                  {set.repetitionCount != null && set.duration != null ? " · " : ""}
                  {set.duration != null ? formatDuration(set.duration) : ""}
                </span>
              </li>
            ))}
          </ul>
        </section>
      )}
      </main>
    </div>
  )
}
