import { useQuery } from "@tanstack/react-query"
import { CircleAlert, CircleCheck, Info } from "lucide-react"
import { Link } from "react-router"
import { Panel } from "@/components/Panel"
import { Skeleton } from "@/components/ui/skeleton"
import { fetchToday, type Signal, type Today } from "@/lib/api"
import { cn } from "@/lib/utils"

const TONES: Record<Today["tone"], { icon: typeof Info; color: string }> = {
  good: { icon: CircleCheck, color: "var(--color-good)" },
  watch: { icon: CircleAlert, color: "var(--color-series-3)" },
  info: { icon: Info, color: "var(--color-accent-brand)" },
}

const STATUS_COLOR: Record<Signal["status"], string> = {
  better: "var(--color-good)",
  usual: "var(--color-series-1)",
  worse: "var(--color-series-3)",
}

const STATUS_TEXT: Record<Signal["status"], string> = {
  better: "better than usual",
  usual: "in your usual range",
  worse: "outside your usual range",
}

// The band is the user's usual range; the dot is last night.
function RangeBar({ signal }: { signal: Signal }) {
  const width = signal.usual_high - signal.usual_low
  const from = signal.usual_low - width
  const at = Math.min(1, Math.max(0, (signal.value - from) / (width * 3)))
  return (
    <div className="relative mt-2 h-1.5 rounded-full bg-[var(--color-hairline)]" aria-hidden="true">
      <div className="absolute inset-y-0 left-1/3 w-1/3 rounded-full bg-[var(--color-ink-muted)]/50" />
      <div
        className="absolute top-1/2 size-3 -translate-x-1/2 -translate-y-1/2 rounded-full border-2 border-[var(--color-surface)]"
        style={{ left: `${at * 100}%`, background: STATUS_COLOR[signal.status] }}
      />
    </div>
  )
}

function SignalTile({ signal }: { signal: Signal }) {
  return (
    <div>
      <p className="text-xs text-[var(--color-ink-muted)]">{signal.label}</p>
      <p className="text-lg font-semibold tabular-nums">
        {signal.value}
        <span className="ml-1 text-xs font-normal text-[var(--color-ink-secondary)]">{signal.unit}</span>
      </p>
      <RangeBar signal={signal} />
      <p className="mt-1.5 text-xs text-[var(--color-ink-secondary)]">
        <span className="sr-only">{STATUS_TEXT[signal.status]}, </span>
        usually {signal.usual_low}–{signal.usual_high}
      </p>
    </div>
  )
}

function InsightRow({ insight }: { insight: Today["insights"][number] }) {
  const { icon: Icon, color } = TONES[insight.tone]
  const body = (
    <>
      <Icon className="mt-0.5 size-4 shrink-0" style={{ color }} aria-hidden="true" />
      <span>
        <span className="font-medium">{insight.title}</span>
        <span className="block text-xs text-[var(--color-ink-secondary)]">{insight.detail}</span>
      </span>
    </>
  )
  const className = "flex gap-2.5 py-2 text-sm"
  return insight.link ? (
    <Link to={insight.link} className={cn(className, "transition-colors hover:text-[var(--color-accent-brand)]")}>
      {body}
    </Link>
  ) : (
    <div className={className}>{body}</div>
  )
}

export function TodayCard() {
  const today = useQuery({ queryKey: ["today"], queryFn: fetchToday })
  if (today.isError) return null
  if (!today.data) return <Skeleton className="h-44 w-full rounded-xl" />
  const { headline, summary, tone, signals, insights } = today.data
  const { icon: Icon, color } = TONES[tone]
  return (
    <Panel className="p-5">
      <div className="flex gap-3">
        <Icon className="mt-1 size-5 shrink-0" style={{ color }} aria-hidden="true" />
        <div>
          <h2 className="text-xl font-semibold tracking-tight">{headline}</h2>
          <p className="mt-0.5 max-w-prose text-sm text-[var(--color-ink-secondary)]">{summary}</p>
        </div>
      </div>
      {signals.length > 0 ? (
        <div className="mt-5 grid grid-cols-2 gap-x-6 gap-y-5 sm:grid-cols-4">
          {signals.map((signal) => (
            <SignalTile key={signal.metric} signal={signal} />
          ))}
        </div>
      ) : null}
      {insights.length > 0 ? (
        <div className="mt-4 grid gap-x-6 border-t border-[var(--color-hairline)] pt-2 md:grid-cols-2">
          {insights.map((insight) => (
            <InsightRow key={insight.key} insight={insight} />
          ))}
        </div>
      ) : null}
    </Panel>
  )
}
