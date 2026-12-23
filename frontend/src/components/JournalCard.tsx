import { useQuery } from "@tanstack/react-query"
import { Link } from "react-router"
import { JournalEditor } from "@/components/JournalEditor"
import { SectionTitle } from "@/components/PageState"
import { Panel } from "@/components/Panel"
import { Skeleton } from "@/components/ui/skeleton"
import { fetchJournal } from "@/lib/api"
import { toISODate } from "@/lib/dates"

export function JournalCard() {
  const journal = useQuery({
    queryKey: ["journal", 30],
    queryFn: () => fetchJournal(30),
    refetchOnMount: "always",
  })
  const today = toISODate(new Date())
  return (
    <Panel>
      <div className="flex items-start justify-between">
        <SectionTitle hint="Tag your day to learn what affects your sleep and recovery.">How was today?</SectionTitle>
        <Link to="/journal" className="text-xs underline underline-offset-4">
          Open journal
        </Link>
      </div>
      {journal.isError && !journal.data ? <p className="text-sm text-[var(--color-danger)]">Couldn't load your journal.</p> : null}
      {journal.isPending ? <Skeleton className="h-32 w-full" /> : null}
      {journal.data ? (
        <JournalEditor
          key={today}
          compact
          day={today}
          entry={journal.data.entries.find((e) => e.date === today)}
          tagChoices={journal.data.tag_choices.slice(0, 8)}
        />
      ) : null}
    </Panel>
  )
}
