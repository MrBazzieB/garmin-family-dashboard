import { ThumbsUp } from "lucide-react"
import type { ReactNode } from "react"
import { Link } from "react-router"
import { Panel } from "@/components/Panel"
import { Button } from "@/components/ui/button"
import type { FamilyChallenge, FamilyFeedItem, FamilyMember } from "@/lib/api"
import { fromISODate, toISODate } from "@/lib/dates"
import { formatDay, formatDuration, formatKm } from "@/lib/format"
import { SPORTS } from "@/lib/sports"
import { cn } from "@/lib/utils"

const COLORS = ["var(--color-series-1)", "var(--color-series-2)", "var(--color-series-3)", "var(--color-series-4)"]

// Stable per person: members are listed in the order they joined.
export function memberColors(members: FamilyMember[]): Map<number, string> {
  return new Map(members.map((m, i) => [m.user_id, COLORS[i % COLORS.length]]))
}

export function Avatar({ name, color }: { name: string; color: string }) {
  return (
    <span
      className="flex size-9 shrink-0 items-center justify-center rounded-full text-sm font-semibold"
      style={{ background: `color-mix(in srgb, ${color} 20%, transparent)`, color }}
      aria-hidden="true"
    >
      {name.trim().slice(0, 1).toUpperCase()}
    </span>
  )
}

function StepsRing({ steps, goal, color }: { steps: number; goal: number | null; color: string }) {
  const share = goal ? Math.min(steps / goal, 1) : 0
  const length = 2 * Math.PI * 34
  return (
    <svg viewBox="0 0 80 80" className="size-24 shrink-0" role="img" aria-label={goal ? `${Math.round(share * 100)}% of the step goal` : "No step goal"}>
      <circle cx={40} cy={40} r={34} fill="none" stroke="var(--color-hairline)" strokeWidth={7} />
      <circle
        cx={40}
        cy={40}
        r={34}
        fill="none"
        stroke={color}
        strokeWidth={7}
        strokeLinecap="round"
        strokeDasharray={`${share * length} ${length}`}
        transform="rotate(-90 40 40)"
        opacity={share > 0 ? 1 : 0}
      />
      <text x={40} y={39} textAnchor="middle" fontSize={14} fontWeight={600} fill="var(--color-ink)">
        {steps.toLocaleString()}
      </text>
      <text x={40} y={51} textAnchor="middle" fontSize={8} fill="var(--color-ink-muted)">
        steps
      </text>
    </svg>
  )
}

function WeekBars({ days, color }: { days: NonNullable<FamilyMember["movement"]>["days"]; color: string }) {
  const most = Math.max(...days.map((d) => d.steps ?? 0), 1)
  const today = toISODate(new Date())
  return (
    <div className="flex items-end gap-1.5" aria-hidden="true">
      {days.map((d) => (
        <div key={d.date} className="flex-1 text-center">
          <div className="flex h-10 items-end">
            <div
              className="w-full rounded-sm"
              style={{
                height: `${Math.max(((d.steps ?? 0) / most) * 100, 4)}%`,
                background: d.steps ? color : "var(--color-hairline)",
                opacity: d.date === today ? 1 : 0.6,
              }}
            />
          </div>
          <p className="mt-1 text-[10px] text-[var(--color-ink-muted)]">
            {fromISODate(d.date).toLocaleString("en", { weekday: "narrow" })}
          </p>
        </div>
      ))}
    </div>
  )
}

function Fact({ label, value }: { label: string; value: ReactNode }) {
  return (
    <div>
      <p className="text-xs text-[var(--color-ink-muted)]">{label}</p>
      <p className="text-sm font-semibold tabular-nums">{value ?? "—"}</p>
    </div>
  )
}

export function MemberCard({ member, color }: { member: FamilyMember; color: string }) {
  const { movement, workouts, sleep, recovery } = member
  const nothing = !movement && !workouts && !sleep && !recovery
  return (
    <Panel className="space-y-4">
      <div className="flex items-center gap-3">
        <Avatar name={member.name} color={color} />
        <div className="min-w-0">
          <p className="truncate font-semibold">
            {member.name}
            {member.is_me ? <span className="ml-1.5 text-xs font-normal text-[var(--color-ink-muted)]">you</span> : null}
          </p>
          {movement && movement.streak > 1 ? (
            <p className="text-xs text-[var(--color-ink-secondary)]">{movement.streak} days in a row at the step goal</p>
          ) : null}
        </div>
      </div>
      {nothing ? (
        <p className="text-sm text-[var(--color-ink-secondary)]">
          {member.is_me ? "You're not sharing anything yet. Choose what to share below." : "Not sharing anything yet."}
        </p>
      ) : null}
      {movement ? (
        <div className="flex items-center gap-4">
          <StepsRing steps={movement.steps_today ?? 0} goal={movement.step_goal} color={color} />
          <div className="min-w-0 flex-1">
            <WeekBars days={movement.days} color={color} />
            <p className="mt-1 text-xs text-[var(--color-ink-secondary)] tabular-nums">
              {movement.steps_this_week.toLocaleString()} this week
            </p>
          </div>
        </div>
      ) : null}
      {workouts || sleep || recovery ? (
        <div className="grid grid-cols-3 gap-x-4 gap-y-3 border-t border-[var(--color-hairline)] pt-3">
          {workouts ? (
            <>
              <Fact label="Workouts" value={workouts.count_this_week} />
              <Fact label="Time" value={formatDuration(workouts.minutes_this_week * 60)} />
              <Fact label="Distance" value={workouts.km_this_week ? `${workouts.km_this_week} km` : null} />
            </>
          ) : null}
          {sleep ? (
            <>
              <Fact label="Last night" value={sleep.last_night_hours != null ? `${sleep.last_night_hours} h` : null} />
              <Fact label="Sleep score" value={sleep.last_night_score} />
              <Fact label="7-night average" value={sleep.week_average_hours != null ? `${sleep.week_average_hours} h` : null} />
            </>
          ) : null}
          {recovery ? (
            <>
              <Fact label="Readiness" value={recovery.readiness} />
              <Fact label="Body Battery" value={recovery.body_battery} />
              <Fact label="Resting HR" value={recovery.resting_hr} />
            </>
          ) : null}
        </div>
      ) : null}
    </Panel>
  )
}

const amount = (value: number, unit: string) => `${value.toLocaleString(undefined, { maximumFractionDigits: 1 })} ${unit}`

function timing(challenge: FamilyChallenge): string {
  if (challenge.status === "upcoming") return `Starts ${formatDay(challenge.start_date)}`
  if (challenge.status === "finished") return `Finished ${formatDay(challenge.end_date)}`
  return challenge.days_left === 1 ? "Last day" : `${challenge.days_left} days left`
}

// How a finished race ended; null while it runs or when nobody scored.
function result({ status, entrants }: FamilyChallenge): string | null {
  const best = entrants[0]?.total ?? 0
  if (status !== "finished" || best === 0) return null
  const winners = entrants.filter((e) => e.total === best).map((e) => (e.is_me ? "You" : e.name))
  if (winners.length === 1) return `${winners[0]} won`
  return `A tie: ${winners.join(" and ")}`
}

export function ChallengeCard({
  challenge,
  colors,
  onEnter,
  onDelete,
}: {
  challenge: FamilyChallenge
  colors: Map<number, string>
  onEnter?: (on: boolean) => void
  onDelete?: () => void
}) {
  const { entrants, target, unit } = challenge
  const together = challenge.mode === "together"
  const scale = together ? Math.max(target ?? 0, challenge.total, 1) : Math.max(...entrants.map((e) => e.total), 1)
  return (
    <Panel>
      <div className="flex items-baseline justify-between gap-3">
        <p className="font-semibold">{challenge.name}</p>
        <p className="shrink-0 text-xs text-[var(--color-ink-muted)]">{timing(challenge)}</p>
      </div>
      <p className="mb-3 text-xs text-[var(--color-ink-secondary)]">
        {together
          ? `${amount(challenge.total, unit)} of ${amount(target ?? 0, unit)} together`
          : (result(challenge) ?? `${challenge.label}, highest total wins`)}
      </p>
      {together ? (
        <div className="mb-3 flex h-3 overflow-hidden rounded-full bg-[var(--color-hairline)]">
          {entrants.map((e) => (
            <div key={e.user_id} style={{ width: `${(e.total / scale) * 100}%`, background: colors.get(e.user_id) }} />
          ))}
        </div>
      ) : null}
      <ul className="space-y-2">
        {entrants.map((e) => (
          <li key={e.user_id} className="text-sm">
            <div className="flex items-baseline justify-between">
              <span className="inline-flex items-center gap-2">
                <span className="size-2 rounded-full" style={{ background: colors.get(e.user_id) }} aria-hidden="true" />
                {e.name}
              </span>
              <span className="tabular-nums text-[var(--color-ink-secondary)]">{amount(e.total, unit)}</span>
            </div>
            {together ? null : (
              <div className="mt-1 h-1.5 rounded-full bg-[var(--color-hairline)]/60">
                <div className="h-full rounded-full" style={{ width: `${(e.total / scale) * 100}%`, background: colors.get(e.user_id) }} />
              </div>
            )}
          </li>
        ))}
        {entrants.length === 0 ? <li className="text-sm text-[var(--color-ink-secondary)]">Nobody has joined yet.</li> : null}
      </ul>
      {onEnter && challenge.status !== "finished" ? (
        <div className="mt-3 flex items-center gap-2">
          <Button size="sm" variant={challenge.joined ? "ghost" : "default"} onClick={() => onEnter(!challenge.joined)}>
            {challenge.joined ? "Leave" : "Join"}
          </Button>
          {challenge.mine && onDelete ? (
            <Button size="sm" variant="ghost" onClick={onDelete}>
              Delete
            </Button>
          ) : null}
          {challenge.joined ? null : (
            <span className="text-xs text-[var(--color-ink-secondary)]">
              Joining shares your total for these dates.
            </span>
          )}
        </div>
      ) : null}
    </Panel>
  )
}

function cheerText(item: FamilyFeedItem): string | null {
  if (item.cheers.length === 0) return null
  return `Cheered by ${item.cheers.join(", ")}`
}

export function FeedRow({
  item,
  color,
  onCheer,
}: {
  item: FamilyFeedItem
  color: string
  onCheer?: (on: boolean) => void
}) {
  const { label } = SPORTS[item.sport as keyof typeof SPORTS]
  const facts = [formatKm(item.distance_m), formatDuration(item.duration_seconds), formatDay(item.date)].filter(Boolean)
  const title = item.name ?? label
  return (
    <li className="flex items-center gap-3 px-4 py-3">
      <Avatar name={item.owner_name} color={color} />
      <div className="min-w-0 flex-1 text-sm">
        <p className="truncate">
          <span className="font-semibold">{item.owner_name}</span>{" "}
          {item.is_mine ? (
            <Link className="hover:underline" to={`/activity/${item.activity_id}`}>
              {title}
            </Link>
          ) : (
            title
          )}
        </p>
        <p className="text-xs text-[var(--color-ink-secondary)] tabular-nums">{facts.join(" · ")}</p>
        {cheerText(item) ? <p className="text-xs text-[var(--color-ink-muted)]">{cheerText(item)}</p> : null}
      </div>
      {item.is_mine || !onCheer ? null : (
        <Button
          size="sm"
          variant="ghost"
          aria-pressed={item.cheered_by_me}
          className={cn(item.cheered_by_me && "text-[var(--color-accent-brand)]")}
          onClick={() => onCheer(!item.cheered_by_me)}
        >
          <ThumbsUp aria-hidden="true" />
          {item.cheered_by_me ? "Cheered" : "Cheer"}
        </Button>
      )}
    </li>
  )
}

