import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { useState } from "react"
import { useLocation } from "react-router"
import { Markdown } from "@/components/Markdown"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { fetchCoachChat, fetchCoachSettings, sendCoachChat } from "@/lib/api"
import { useOpenDrillDown } from "@/lib/drillDown"
import { pageContext } from "@/lib/pageContext"
import { cn } from "@/lib/utils"
import { panelClass } from "@/components/Panel"

type Bubble = { role: string; content: string }

// Floating coach on every authenticated page except /coach. Shares the
// persisted /coach thread; sends what page the user is looking at as
// prompt-only context.
export function CoachPopup() {
  const location = useLocation()
  const openChart = useOpenDrillDown()
  const queryClient = useQueryClient()
  const [open, setOpen] = useState(false)
  const [draft, setDraft] = useState("")
  const [extra, setExtra] = useState<Bubble[]>([])
  const settings = useQuery({ queryKey: ["coachSettings"], queryFn: fetchCoachSettings })
  const history = useQuery({
    queryKey: ["coachChat"],
    queryFn: fetchCoachChat,
    enabled: open && settings.data?.configured === true,
  })

  const send = useMutation({
    mutationFn: (message: string) =>
      sendCoachChat(message, pageContext(location.pathname, location.search, openChart) ?? undefined),
    onMutate: (message) => {
      setExtra((prev) => [...prev, { role: "user", content: message }])
      setDraft("")
    },
    onSuccess: (r) => {
      setExtra([])
      queryClient.invalidateQueries({ queryKey: ["coachChat"] })
      if (r.proposed_goal_id != null) queryClient.invalidateQueries({ queryKey: ["goals"] })
      if (r.proposed_plan_id != null) {
        queryClient.invalidateQueries({ queryKey: ["plans"] })
        queryClient.invalidateQueries({ queryKey: ["plan"] })
      }
    },
    onError: (e) => {
      const message = e instanceof Error ? e.message : "request failed"
      setExtra((prev) => [...prev, { role: "error", content: `coach offline: ${message}` }])
    },
  })

  if (location.pathname === "/coach") return null
  if (!settings.data?.configured) return null

  const bubbles: Bubble[] = [
    ...(history.data?.messages ?? []).map((m) => ({ role: m.role, content: m.content })),
    ...extra,
  ]

  return (
    <div className="fixed right-4 bottom-20 z-50 flex flex-col items-end gap-2 md:bottom-4">
      {open && (
        <div className={cn(panelClass, "animate-in fade-in-0 slide-in-from-bottom-2 fixed inset-0 z-50 flex flex-col rounded-none border-0 p-0 shadow-lg sm:relative sm:inset-auto sm:h-[60vh] sm:w-[380px] sm:rounded-xl sm:border")}>
          <div className="flex items-center justify-between border-b border-[var(--color-hairline)] px-3 py-2">
            <span className="text-sm font-semibold">AI Coach</span>
            <Button variant="ghost" size="sm" onClick={() => setOpen(false)}>✕</Button>
          </div>
          <div className="flex-1 space-y-2 overflow-y-auto p-3">
            {bubbles.map((b, i) => (
              <div
                key={i}
                className={
                  b.role === "user"
                    ? "ml-8 rounded-2xl bg-[var(--color-accent-brand)]/15 p-2 text-sm"
                    : b.role === "error"
                      ? "mr-8 rounded-2xl border border-[var(--color-danger)]/40 p-2 text-sm"
                      : "mr-8 rounded-2xl border border-[var(--color-hairline)] p-2 text-sm"
                }
              >
                {b.role === "assistant" ? <Markdown>{b.content}</Markdown> : b.content}
              </div>
            ))}
            {send.isPending && <p className="animate-pulse text-xs opacity-70">Thinking…</p>}
          </div>
          <form
            className="flex gap-2 border-t border-[var(--color-hairline)] p-2 pb-[max(0.5rem,env(safe-area-inset-bottom))]"
            onSubmit={(e) => {
              e.preventDefault()
              if (draft.trim() && !send.isPending) send.mutate(draft.trim())
            }}
          >
            <Input
              value={draft}
              onChange={(e) => setDraft(e.target.value)}
              placeholder="Ask about this page…"
              enterKeyHint="send"
            />
            <Button type="submit" size="sm" disabled={send.isPending || !draft.trim()}>
              Send
            </Button>
          </form>
        </div>
      )}
      {!open && (
        <Button aria-label="Coach" onClick={() => setOpen(true)}>
          Coach
        </Button>
      )}
    </div>
  )
}
