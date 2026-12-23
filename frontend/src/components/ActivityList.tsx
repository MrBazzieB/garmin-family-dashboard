import { Link } from "react-router"
import type { Activity } from "@/lib/api"
import { formatDuration } from "@/lib/format"

export function ActivityList({ activities }: { activities: Activity[] }) {
  if (activities.length === 0) {
    return <p className="text-sm text-[var(--color-ink-muted)]">No activities yet.</p>
  }
  return (
    <ul className="divide-y divide-[var(--color-hairline)]">
      {activities.map((a) => (
        <li key={a.activity_id} className="text-sm">
          <Link
            to={`/activity/${a.activity_id}`}
            className="flex items-baseline justify-between py-2.5 transition-colors hover:bg-[var(--color-plane)]"
          >
            <span>
              <span className="font-medium">{a.name ?? a.activity_type}</span>
              <span className="ml-2 text-xs text-[var(--color-ink-muted)]">{a.date}</span>
            </span>
            <span className="text-xs text-[var(--color-ink-secondary)]">
              {a.distance_m ? `${(a.distance_m / 1000).toFixed(2)} km · ` : ""}
              {formatDuration(a.duration_seconds)}
            </span>
          </Link>
        </li>
      ))}
    </ul>
  )
}
