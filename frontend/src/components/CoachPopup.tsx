import { useState } from "react"
import { useLocation } from "react-router"
import { isWallDisplay } from "@/components/BottomNav"
import { CoachComposer } from "@/components/CoachComposer"
import { Markdown } from "@/components/Markdown"
import { ReadAloudButton } from "@/components/ReadAloudButton"
import { ThreadEnd } from "@/components/ThreadEnd"
import { Button } from "@/components/ui/button"
import { useCoachChat } from "@/lib/coachChat"
import { useOpenDrillDown } from "@/lib/drillDown"
import { pageContext } from "@/lib/pageContext"
import { cn } from "@/lib/utils"
import { panelClass } from "@/components/Panel"

// Floating coach on every authenticated page except /coach. Shares the
// persisted /coach thread; sends what page the user is looking at as
// prompt-only context.
export function CoachPopup() {
  const location = useLocation()
  const openChart = useOpenDrillDown()
  const [open, setOpen] = useState(false)
  const chat = useCoachChat({
    active: open,
    pageContext: pageContext(location.pathname, location.search, openChart),
  })

  if (location.pathname === "/coach" || isWallDisplay(location)) return null
  if (!chat.configured) return null

  return (
    <div className="fixed right-4 bottom-20 z-50 flex flex-col items-end gap-2 md:bottom-4">
      {open && (
        <div className={cn(panelClass, "animate-in fade-in-0 slide-in-from-bottom-2 fixed inset-0 z-50 flex flex-col rounded-none border-0 p-0 shadow-lg sm:relative sm:inset-auto sm:h-[60vh] sm:w-[380px] sm:rounded-xl sm:border")}>
          <div className="flex items-center justify-between border-b border-[var(--color-hairline)] px-3 py-2">
            <span className="text-sm font-semibold">AI Coach</span>
            <Button variant="ghost" size="sm" onClick={() => setOpen(false)}>✕</Button>
          </div>
          <div className="flex-1 space-y-2 overflow-y-auto p-3">
            {chat.bubbles.map((b, i) => (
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
                {b.role === "assistant" ? (
                  <>
                    <Markdown>{b.content}</Markdown>
                    <ReadAloudButton text={b.content} />
                  </>
                ) : (
                  b.content
                )}
              </div>
            ))}
            {chat.pending && <p className="animate-pulse text-xs opacity-70">Thinking…</p>}
            <ThreadEnd chat={chat} />
          </div>
          <CoachComposer chat={chat} placeholder="Ask about this page…" compact />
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
