import { useEffect, useState } from "react"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import type { CoachChat } from "@/lib/coachChat"
import { stopSpeaking } from "@/lib/speech"
import { cn } from "@/lib/utils"

// The one coach message form, shared by the /coach page and the popup.
// `compact` is the popup: a small Send button on a bordered, padded bar.
export function CoachComposer({
  chat,
  placeholder,
  compact = false,
}: {
  chat: CoachChat
  placeholder: string
  compact?: boolean
}) {
  const [draft, setDraft] = useState("")

  // Leaving the page or closing the popup silences the coach.
  useEffect(() => stopSpeaking, [])

  return (
    <form
      className={cn(
        "flex gap-2",
        compact
          ? "border-t border-[var(--color-hairline)] p-2 pb-[max(0.5rem,env(safe-area-inset-bottom))]"
          : "mt-4",
      )}
      onSubmit={(e) => {
        e.preventDefault()
        if (chat.send(draft)) setDraft("")
      }}
    >
      <Input
        value={draft}
        onChange={(e) => setDraft(e.target.value)}
        placeholder={placeholder}
        enterKeyHint="send"
      />
      <Button type="submit" size={compact ? "sm" : "default"} disabled={chat.pending || !draft.trim()}>
        Send
      </Button>
    </form>
  )
}
