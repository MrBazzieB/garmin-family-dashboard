import { useMutation, useQueryClient } from "@tanstack/react-query"
import { useState } from "react"
import { Choice } from "@/components/Choice"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { saveJournalEntry, type Journal, type JournalChanges, type JournalEntry } from "@/lib/api"

const MOODS = ["Awful", "Low", "Okay", "Good", "Great"]
const TAGS_SHOWN = 14

const newestFirst = (a: JournalEntry, b: JournalEntry) => b.date.localeCompare(a.date)
const normalise = (tag: string) => tag.trim().replace(/\s+/g, " ").toLowerCase()

// One day's entry. Mount with key={day}, so an unsaved edit can't follow the
// user to another day. `compact` leaves out the note, for the dashboard card.
//
// What has been touched here is kept apart from what is saved: untouched fields
// always show the newest entry, which may have been written on another device,
// and only touched ones are sent.
export function JournalEditor({
  day,
  entry,
  tagChoices,
  compact = false,
}: {
  day: string
  entry: JournalEntry | undefined
  tagChoices: string[]
  compact?: boolean
}) {
  const queryClient = useQueryClient()
  const [edits, setEdits] = useState<{ mood?: number | null; note?: string }>({})
  const [toggled, setToggled] = useState<ReadonlySet<string>>(new Set())
  const [newTag, setNewTag] = useState("")

  const mood = edits.mood === undefined ? (entry?.mood ?? null) : edits.mood
  const note = edits.note ?? entry?.note ?? ""
  const saved = entry?.tags ?? []
  const tags = [...saved.filter((t) => !toggled.has(t)), ...[...toggled].filter((t) => !saved.includes(t))]

  const save = useMutation({
    mutationFn: () => {
      const changes: JournalChanges = {}
      if (edits.mood !== undefined) changes.mood = edits.mood
      if (edits.note !== undefined) changes.note = edits.note.trim() || null
      if (toggled.size > 0) changes.tags = tags
      return saveJournalEntry(day, changes)
    },
    onSuccess: (stored) => {
      queryClient.setQueriesData<Journal>({ queryKey: ["journal"] }, (journal) =>
        journal
          ? { ...journal, entries: [stored, ...journal.entries.filter((e) => e.date !== day)].sort(newestFirst) }
          : journal,
      )
      setEdits({})
      setToggled(new Set())
      void queryClient.invalidateQueries({ queryKey: ["journal"] })
      void queryClient.invalidateQueries({ queryKey: ["journal-impact"] })
    },
  })

  // Any edit makes the last "Saved" untrue.
  function edit(change: () => void) {
    save.reset()
    change()
  }

  function toggle(tag: string) {
    edit(() =>
      setToggled((now) => {
        const next = new Set(now)
        if (!next.delete(tag)) next.add(tag)
        return next
      }),
    )
  }

  function addTag(event: React.FormEvent) {
    event.preventDefault()
    const tag = normalise(newTag)
    if (!tag) return
    if (!tags.includes(tag)) toggle(tag)
    setNewTag("")
  }

  const choices = [...new Set([...tagChoices.slice(0, TAGS_SHOWN), ...tags])]
  return (
    // Locked while saving: an edit made then would be thrown away with the
    // ones being saved.
    <fieldset className="space-y-4" disabled={save.isPending}>
      <div className="flex flex-wrap gap-2" role="group" aria-label="How did you feel?">
        {MOODS.map((label, i) => (
          <Choice key={label} on={mood === i + 1} onToggle={() => edit(() => setEdits({ ...edits, mood: mood === i + 1 ? null : i + 1 }))}>
            {label}
          </Choice>
        ))}
      </div>
      <div className="flex flex-wrap gap-2" role="group" aria-label="Tags">
        {choices.map((tag) => (
          <Choice key={tag} on={tags.includes(tag)} onToggle={() => toggle(tag)}>
            {tag}
          </Choice>
        ))}
        {compact ? null : (
          <form onSubmit={addTag} className="flex gap-1.5">
            <Input
              aria-label="Your own tag"
              placeholder="Your own tag"
              maxLength={30}
              className="w-36"
              value={newTag}
              onChange={(e) => setNewTag(e.target.value)}
            />
            <Button type="submit" variant="outline" disabled={!normalise(newTag)}>
              Add
            </Button>
          </form>
        )}
      </div>
      {compact ? null : (
        <div className="space-y-1">
          <Label htmlFor="journal-note">Note</Label>
          <textarea
            id="journal-note"
            rows={3}
            maxLength={2000}
            className="w-full rounded-lg border border-input bg-transparent px-2.5 py-1.5 text-sm outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50"
            value={note}
            onChange={(e) => edit(() => setEdits({ ...edits, note: e.target.value }))}
          />
        </div>
      )}
      <div className="flex items-center gap-3">
        <Button onClick={() => save.mutate()} disabled={save.isPending}>
          {save.isPending ? "Saving…" : "Save"}
        </Button>
        {save.isSuccess ? <span className="text-sm text-[var(--color-good)]">Saved</span> : null}
        {save.isError ? (
          <span role="alert" className="text-sm text-[var(--color-danger)]">
            {save.error.message}
          </span>
        ) : null}
      </div>
    </fieldset>
  )
}
