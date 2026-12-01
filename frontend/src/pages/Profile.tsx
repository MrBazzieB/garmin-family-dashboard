import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { useState } from "react"
import { Link, Navigate } from "react-router"
import { AppHeader } from "@/components/AppHeader"
import { Markdown } from "@/components/Markdown"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Label } from "@/components/ui/label"
import {
  ApiError,
  deleteMemory,
  fetchProfile,
  generateProfile,
  saveProfile,
} from "@/lib/api"

const textareaClass =
  "w-full min-h-40 rounded-md border bg-transparent px-3 py-2 text-sm font-mono"

// A build runs in the background on the server; while it does, the profile
// says generating and the page re-reads it at this interval.
export const PROFILE_POLL_MS = 2000

// The coach's durable "who is this user" layer: an AI-written section the
// user may edit, the user's own notes, and memories the coach saved in chat.
export default function Profile() {
  const queryClient = useQueryClient()
  const profile = useQuery({
    queryKey: ["profile"],
    queryFn: fetchProfile,
    refetchInterval: (query) => (query.state.data?.generating ? PROFILE_POLL_MS : false),
  })
  const [confirming, setConfirming] = useState(false)
  const [generateError, setGenerateError] = useState<{ status: number; message: string } | null>(null)
  const [editing, setEditing] = useState(false)
  const [draft, setDraft] = useState("")
  const [notes, setNotes] = useState("")
  const [notesLoaded, setNotesLoaded] = useState(false)

  if (profile.data && !notesLoaded) {
    setNotesLoaded(true)
    setNotes(profile.data.user_notes ?? "")
  }

  // Starting a build answers with the profile (generating: true); polling
  // takes it from there. 503 and 409 are still answered by the request.
  const generate = useMutation({
    mutationFn: generateProfile,
    onMutate: () => setGenerateError(null),
    onSuccess: (r) => {
      setConfirming(false)
      queryClient.setQueryData(["profile"], r)
    },
    onError: (e) => {
      setConfirming(false)
      setGenerateError({
        status: e instanceof ApiError ? e.status : 0,
        message: e instanceof Error ? e.message : "request failed",
      })
    },
  })

  const saveText = useMutation({
    mutationFn: () => saveProfile({ ai_text: draft }),
    onSuccess: () => {
      setEditing(false)
      queryClient.invalidateQueries({ queryKey: ["profile"] })
    },
  })

  const saveNotes = useMutation({
    mutationFn: () => saveProfile({ user_notes: notes }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["profile"] }),
  })

  const remove = useMutation({
    mutationFn: (id: number) => deleteMemory(id),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["profile"] }),
  })

  if (profile.error instanceof ApiError && profile.error.status === 401) {
    return <Navigate to="/login" replace />
  }
  if (profile.error) {
    return (
      <div className="mx-auto max-w-2xl p-4 sm:p-6">
        <p className="text-sm text-[var(--color-ink-muted)]">Something went wrong loading your profile.</p>
      </div>
    )
  }

  const data = profile.data
  const hasText = Boolean(data?.ai_text)
  const building = generate.isPending || Boolean(data?.generating)
  // The request's own error wins; otherwise why the last background build
  // stored nothing.
  const buildError = generateError ?? (!building && data?.generate_error
    ? { status: 200, message: data.generate_error }
    : null)

  return (
    <div className="min-h-screen">
      <AppHeader title="Athlete profile" />
      <div className="mx-auto max-w-3xl space-y-4 p-4 sm:p-6">
        <Card>
          <CardHeader>
            <CardTitle>AI-written profile</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            {!data ? null : !hasText && !editing ? (
              <>
                <p className="text-sm text-[var(--color-ink-secondary)]">
                  The coach can read your last six months of Garmin data and write a
                  briefing about you: how you train, what's improving, what it should
                  know before advising you. You can edit anything it gets wrong.
                </p>
                {!data.has_data && (
                  <p className="text-sm opacity-70">Sync some Garmin data first.</p>
                )}
                <Button disabled={!data.has_data || building} onClick={() => generate.mutate()}>
                  {building ? "Building your profile…" : "Build my profile"}
                </Button>
              </>
            ) : editing ? (
              <>
                <Label htmlFor="ai-text">AI-written profile</Label>
                <textarea
                  id="ai-text"
                  className={textareaClass}
                  value={draft}
                  onChange={(e) => setDraft(e.target.value)}
                />
                <div className="flex items-center gap-2">
                  <Button disabled={saveText.isPending} onClick={() => saveText.mutate()}>
                    {saveText.isPending ? "Saving…" : "Save profile"}
                  </Button>
                  <Button variant="outline" onClick={() => setEditing(false)}>Cancel</Button>
                  {saveText.error && (
                    <span className="text-sm text-[var(--color-danger)]">
                      {saveText.error instanceof Error ? saveText.error.message : "save failed"}
                    </span>
                  )}
                </div>
              </>
            ) : (
              <>
                <Markdown>{data.ai_text ?? ""}</Markdown>
                <p className="text-xs opacity-70">
                  Generated {data.ai_generated_at?.slice(0, 10)} by {data.ai_model}
                </p>
                <div className="flex flex-wrap items-center gap-2">
                  <Button
                    variant="outline"
                    onClick={() => {
                      setDraft(data.ai_text ?? "")
                      setEditing(true)
                    }}
                  >
                    Edit
                  </Button>
                  {!confirming ? (
                    <Button variant="outline" disabled={building} onClick={() => setConfirming(true)}>
                      {building ? "Building your profile…" : "Regenerate"}
                    </Button>
                  ) : (
                    <span className="flex flex-wrap items-center gap-2 text-sm">
                      Replaces the AI-written section. Your notes and memories are kept.
                      <Button size="sm" disabled={building} onClick={() => generate.mutate()}>Confirm</Button>
                      <Button size="sm" variant="ghost" onClick={() => setConfirming(false)}>Cancel</Button>
                    </span>
                  )}
                </div>
              </>
            )}
            {building && (
              <p className="animate-pulse text-sm opacity-70">
                Building your profile… this can take a minute. You can leave this page.
              </p>
            )}
            {buildError && (
              <p className="text-sm text-[var(--color-danger)]">
                {buildError.status === 503 ? (
                  <>
                    Coach not configured —{" "}
                    <Link to="/settings" className="underline underline-offset-4">open Settings</Link>.
                  </>
                ) : (
                  buildError.message
                )}
              </p>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Your notes</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            <p className="text-sm text-[var(--color-ink-secondary)]">
              Things the data can't know — injuries, schedule, why you train. The coach
              reads this every time.
            </p>
            <Label htmlFor="user-notes">Your notes</Label>
            {/* disabled until the stored notes have loaded, so typing can't be clobbered by the prefill */}
            <textarea
              id="user-notes"
              className={textareaClass}
              value={notes}
              disabled={!data}
              onChange={(e) => setNotes(e.target.value)}
            />
            <div className="flex items-center gap-2">
              <Button disabled={saveNotes.isPending || !data} onClick={() => saveNotes.mutate()}>
                {saveNotes.isPending ? "Saving…" : "Save notes"}
              </Button>
              {saveNotes.isSuccess && <span className="text-sm">Saved</span>}
              {saveNotes.error && (
                <span className="text-sm text-[var(--color-danger)]">
                  {saveNotes.error instanceof Error ? saveNotes.error.message : "save failed"}
                </span>
              )}
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Memories</CardTitle>
          </CardHeader>
          <CardContent>
            {data && data.memories.length === 0 ? (
              <p className="text-sm opacity-70">
                When you tell the coach something worth keeping, it appears here.
              </p>
            ) : (
              <ul className="divide-y divide-[var(--color-hairline)]">
                {data?.memories.map((m) => (
                  <li key={m.id} className="flex items-start justify-between gap-3 py-2">
                    <div>
                      <p className="text-sm">{m.content}</p>
                      <p className="text-xs opacity-70">{m.created_at.slice(0, 10)}</p>
                    </div>
                    <Button
                      variant="ghost"
                      size="sm"
                      aria-label={`Delete memory: ${m.content}`}
                      disabled={remove.isPending}
                      onClick={() => remove.mutate(m.id)}
                    >
                      ✕
                    </Button>
                  </li>
                ))}
              </ul>
            )}
            {remove.error && (
              <p className="mt-2 text-sm text-[var(--color-danger)]">
                {remove.error instanceof Error ? remove.error.message : "delete failed"}
              </p>
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  )
}
