import { useQuery } from "@tanstack/react-query"
import { ChevronLeft, ChevronRight } from "lucide-react"
import { useState } from "react"
import { JournalEditor } from "@/components/JournalEditor"
import { LoadError, LoadingBlocks, Page, SectionTitle } from "@/components/PageState"
import { Panel } from "@/components/Panel"
import { Button } from "@/components/ui/button"
import { fetchJournal, fetchJournalImpact, type JournalEntry, type TagImpact } from "@/lib/api"
import { fromISODate, toISODate } from "@/lib/dates"
import { formatDay } from "@/lib/format"
import { QueryState } from "@/lib/queryState"

const DAYS = 90
const PAST_SHOWN = 10
const MOODS = ["Awful", "Low", "Okay", "Good", "Great"]

function shift(day: string, days: number): string {
  const date = fromISODate(day)
  date.setDate(date.getDate() + days)
  return toISODate(date)
}

function dayTitle(day: string, today: string): string {
  if (day === today) return "Today"
  if (day === shift(today, -1)) return "Yesterday"
  return `${fromISODate(day).toLocaleString("en", { weekday: "long" })}, ${formatDay(day)}`
}

const VERDICT_COLOR = {
  better: "text-[var(--color-good)]",
  worse: "text-[var(--color-danger)]",
  unclear: "text-[var(--color-ink-secondary)]",
} as const

function ImpactRow({ impact }: { impact: TagImpact }) {
  const clear = impact.effects.filter((e) => e.verdict !== "unclear")
  return (
    <li className="py-3">
      <p className="text-sm">
        <span className="font-semibold">{impact.tag}</span>
        <span className="ml-2 text-xs text-[var(--color-ink-muted)]">
          {impact.days} {impact.days === 1 ? "day" : "days"}
        </span>
      </p>
      {clear.length === 0 ? (
        <p className="text-xs text-[var(--color-ink-secondary)]">
          {impact.effects.length === 0
            ? "Not enough tagged days with a reading the next morning yet."
            : "No clear difference the next morning."}
        </p>
      ) : (
        <ul className="mt-1.5 grid gap-x-8 gap-y-1 sm:grid-cols-2">
          {clear.map((e) => {
            const difference = Number((e.with_tag - e.without_tag).toFixed(1))
            return (
              <li key={e.metric} className="flex items-baseline justify-between text-sm">
                <span>{e.label}</span>
                <span className="tabular-nums">
                  <span className={VERDICT_COLOR[e.verdict]}>
                    {difference > 0 ? "+" : ""}
                    {difference} {e.unit === "score" ? "" : e.unit}
                  </span>
                  <span className="ml-2 text-xs text-[var(--color-ink-muted)]">
                    {e.with_tag} vs {e.without_tag}
                  </span>
                </span>
              </li>
            )
          })}
        </ul>
      )}
    </li>
  )
}

function Impact() {
  const query = useQuery({ queryKey: ["journal-impact"], queryFn: fetchJournalImpact })
  return (
    <Panel>
      <SectionTitle hint="The morning after a tag, against mornings after journaled days without it. Only differences unlikely to be chance are shown. Tags that go together, like alcohol and late nights, can't be told apart.">
        What your tags do
      </SectionTitle>
      <QueryState query={query} error={<LoadError what="the comparison" />}>
        {({ tags, min_days }) =>
          tags.length === 0 ? (
            <p className="text-sm text-[var(--color-ink-secondary)]">
              Tag a few days first. A tag needs at least {min_days} days with it, and {min_days} journaled days without.
            </p>
          ) : (
            <ul className="divide-y divide-[var(--color-hairline)]">
              {tags.map((impact) => (
                <ImpactRow key={impact.tag} impact={impact} />
              ))}
            </ul>
          )
        }
      </QueryState>
    </Panel>
  )
}

function Past({ entries, onOpen }: { entries: JournalEntry[]; onOpen: (day: string) => void }) {
  const [all, setAll] = useState(false)
  if (entries.length === 0) return null
  return (
    <Panel>
      <SectionTitle>Earlier entries</SectionTitle>
      <ul className="divide-y divide-[var(--color-hairline)]">
        {(all ? entries : entries.slice(0, PAST_SHOWN)).map((e) => (
          <li key={e.date}>
            <button
              type="button"
              className="w-full py-2.5 text-left text-sm transition-colors hover:bg-[var(--color-plane)]"
              onClick={() => onOpen(e.date)}
            >
              <span className="flex items-baseline justify-between gap-3">
                <span className="font-medium">{formatDay(e.date)}</span>
                <span className="text-xs text-[var(--color-ink-secondary)]">
                  {[e.mood ? MOODS[e.mood - 1] : null, ...e.tags].filter(Boolean).join(" · ")}
                </span>
              </span>
              {e.note ? <span className="mt-0.5 line-clamp-2 block text-[var(--color-ink-secondary)]">{e.note}</span> : null}
            </button>
          </li>
        ))}
      </ul>
      {!all && entries.length > PAST_SHOWN ? (
        <Button className="mt-3" variant="outline" onClick={() => setAll(true)}>
          Show all {entries.length}
        </Button>
      ) : null}
    </Panel>
  )
}

export default function Journal() {
  const today = toISODate(new Date())
  const [day, setDay] = useState(today)
  const query = useQuery({
    queryKey: ["journal", DAYS],
    queryFn: () => fetchJournal(DAYS),
    refetchOnMount: "always",
  })
  const oldest = shift(today, 1 - DAYS)

  function open(next: string) {
    setDay(next)
    window.scrollTo({ top: 0, behavior: "smooth" })
  }

  return (
    <Page title="Journal" className="max-w-3xl">
      {/* A failed refresh of a journal already on screen is not worth an error
          page: it would throw away the note being written. */}
      <QueryState
        query={{ data: query.data, error: query.data ? null : query.error }}
        loading={<LoadingBlocks />}
        error={<LoadError what="your journal" />}
      >
        {({ entries, tag_choices }) => (
          <>
            <Panel>
              <div className="mb-4 flex items-center justify-between">
                <Button variant="ghost" size="icon" aria-label="Day before" disabled={day <= oldest} onClick={() => setDay(shift(day, -1))}>
                  <ChevronLeft />
                </Button>
                <h2 className="text-base font-semibold">{dayTitle(day, today)}</h2>
                <Button variant="ghost" size="icon" aria-label="Day after" disabled={day >= today} onClick={() => setDay(shift(day, 1))}>
                  <ChevronRight />
                </Button>
              </div>
              <JournalEditor key={day} day={day} entry={entries.find((e) => e.date === day)} tagChoices={tag_choices} />
              <p className="mt-4 text-xs text-[var(--color-ink-muted)]">
                Your journal can't be shared with your family. If you use the AI coach, it sees your tags but never
                your notes.
              </p>
            </Panel>
            <Impact />
            <Past entries={entries.filter((e) => e.date !== day)} onOpen={open} />
          </>
        )}
      </QueryState>
    </Page>
  )
}
