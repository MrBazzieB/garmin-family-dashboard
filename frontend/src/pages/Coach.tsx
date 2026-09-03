import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { useState } from "react"
import { Link } from "react-router"
import { AppHeader } from "@/components/AppHeader"
import { Markdown } from "@/components/Markdown"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import {
  clearCoachChat,
  fetchCoachChat,
  fetchCoachSettings,
  fetchProfile,
  sendCoachChat,
} from "@/lib/api"

type Bubble = { role: string; content: string }

export default function Coach() {
  const queryClient = useQueryClient()
  const settings = useQuery({ queryKey: ["coachSettings"], queryFn: fetchCoachSettings })
  const history = useQuery({
    queryKey: ["coachChat"],
    queryFn: fetchCoachChat,
    enabled: settings.data?.configured === true,
  })
  const profile = useQuery({
    queryKey: ["profile"],
    queryFn: fetchProfile,
    enabled: settings.data?.configured === true,
  })
  const [draft, setDraft] = useState("")
  // Bubbles appended this session on top of the persisted history.
  const [extra, setExtra] = useState<Bubble[]>([])
  const [proposed, setProposed] = useState<"goal" | "plan" | null>(null)
  const [remembered, setRemembered] = useState(0)

  const send = useMutation({
    mutationFn: (message: string) => sendCoachChat(message),
    onMutate: (message) => {
      setExtra((prev) => [...prev, { role: "user", content: message }])
      setDraft("")
      setRemembered(0)
    },
    onSuccess: (r) => {
      setExtra([])
      queryClient.invalidateQueries({ queryKey: ["coachChat"] })
      if (r.proposed_plan_id != null) {
        setProposed("plan")
        queryClient.invalidateQueries({ queryKey: ["plans"] })
        queryClient.invalidateQueries({ queryKey: ["plan"] })
      } else if (r.proposed_goal_id != null) {
        setProposed("goal")
        queryClient.invalidateQueries({ queryKey: ["goals"] })
      }
      if (r.remembered > 0) {
        setRemembered(r.remembered)
        queryClient.invalidateQueries({ queryKey: ["profile"] })
      }
    },
    onError: (e) => {
      const message = e instanceof Error ? e.message : "request failed"
      setExtra((prev) => [...prev, { role: "error", content: `coach offline: ${message}` }])
    },
  })

  const clear = useMutation({
    mutationFn: clearCoachChat,
    onSuccess: () => {
      setExtra([])
      setProposed(null)
      setRemembered(0)
      queryClient.invalidateQueries({ queryKey: ["coachChat"] })
    },
  })

  if (settings.data && !settings.data.configured) {
    return (
      <div className="mx-auto max-w-2xl p-4 sm:p-6">
        <p>
          The coach isn't configured yet.{" "}
          <Link to="/settings" className="underline underline-offset-4">Configure it in Settings</Link>.
        </p>
      </div>
    )
  }

  const bubbles: Bubble[] = [
    ...(history.data?.messages ?? []).map((m) => ({ role: m.role, content: m.content })),
    ...extra,
  ]

  const clearAction = (
    <Button variant="ghost" size="sm" disabled={send.isPending} onClick={() => clear.mutate()}>
      Clear chat
    </Button>
  )

  return (
    <div className="flex min-h-[calc(100dvh-4rem-env(safe-area-inset-bottom))] flex-col md:min-h-screen">
      <AppHeader title="AI Coach" actions={clearAction} />
      <div className="mx-auto flex w-full max-w-2xl flex-1 flex-col p-4 sm:p-6">
        <div className="flex-1 space-y-3">
          {profile.data && !profile.data.ai_text && (
            <p className="rounded-xl border border-[var(--color-hairline)] p-3 text-sm">
              The coach doesn't have your athlete profile yet —{" "}
              <Link to="/profile" className="underline underline-offset-4">build it</Link>{" "}
              so advice fits you.
            </p>
          )}
          {bubbles.map((b, i) => (
            <div
              key={i}
              className={
                b.role === "user"
                  ? "ml-12 rounded-2xl bg-[var(--color-accent-brand)]/15 p-3 text-sm"
                  : b.role === "error"
                    ? "mr-12 rounded-2xl border border-[var(--color-danger)]/40 p-3 text-sm"
                    : "mr-12 rounded-2xl border border-[var(--color-hairline)] p-3"
              }
            >
              {b.role === "assistant" ? (
                <Markdown>{b.content}</Markdown>
              ) : (
                b.content
              )}
            </div>
          ))}
          {send.isPending && <p className="animate-pulse text-sm opacity-70">Thinking…</p>}
          {proposed === "plan" && (
            <p className="text-sm">
              The coach proposed a training plan —{" "}
              <Link to="/plans" className="underline underline-offset-4">review it on your dashboard</Link>.
            </p>
          )}
          {proposed === "goal" && (
            <p className="text-sm">
              The coach proposed a goal —{" "}
              <Link to="/" className="underline underline-offset-4">review it on your dashboard</Link>.
            </p>
          )}
          {remembered > 0 && (
            <p className="text-sm">
              Saved {remembered} {remembered === 1 ? "memory" : "memories"} —{" "}
              <Link to="/profile" className="underline underline-offset-4">see your profile</Link>.
            </p>
          )}
        </div>
        <form
          className="mt-4 flex gap-2"
          onSubmit={(e) => {
            e.preventDefault()
            if (draft.trim() && !send.isPending) send.mutate(draft.trim())
          }}
        >
          <Input
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            placeholder="Ask your coach…"
            enterKeyHint="send"
          />
          <Button type="submit" disabled={send.isPending || !draft.trim()}>
            Send
          </Button>
        </form>
      </div>
    </div>
  )
}
