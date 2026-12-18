import { Mic } from "lucide-react"
import { useEffect, useRef, useState } from "react"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import type { CoachChat } from "@/lib/coachChat"
import { useDictation } from "@/lib/dictation"
import { stopSpeaking, unlockSpeech } from "@/lib/speech"
import { cn } from "@/lib/utils"

// The one coach message form, shared by the /coach page and the popup, with a
// mic for dictation where the browser has speech recognition. `compact` is the
// popup: small buttons on a bordered, padded bar.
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
  // Dictation contributed to the draft, so the reply is read aloud.
  const [voiced, setVoiced] = useState(false)
  // What was typed before dictation started; the transcript so far follows it.
  const base = useRef("")
  const dictation = useDictation((transcript) => {
    setDraft([base.current, transcript].filter(Boolean).join(" "))
    if (transcript) setVoiced(true)
  })

  // Leaving the page or closing the popup silences the coach.
  useEffect(() => stopSpeaking, [])

  function toggleDictation() {
    if (dictation.listening) {
      dictation.stop()
      return
    }
    stopSpeaking()
    base.current = draft.trim()
    dictation.start()
  }

  return (
    <div
      className={
        compact
          ? "border-t border-[var(--color-hairline)] p-2 pb-[max(0.5rem,env(safe-area-inset-bottom))]"
          : "mt-4"
      }
    >
      <form
        className="flex gap-2"
        onSubmit={(e) => {
          e.preventDefault()
          dictation.abort()
          if (voiced) unlockSpeech()
          if (chat.send(draft, { readReply: voiced })) {
            setDraft("")
            setVoiced(false)
          }
        }}
      >
        <Input
          value={draft}
          onChange={(e) => {
            // Typing takes over from the transcript, which would overwrite it.
            dictation.abort()
            setDraft(e.target.value)
            if (!e.target.value.trim()) setVoiced(false)
          }}
          placeholder={dictation.listening ? "Listening…" : placeholder}
          enterKeyHint="send"
        />
        {dictation.supported && (
          <Button
            type="button"
            variant="outline"
            size={compact ? "icon-sm" : "icon"}
            aria-label={dictation.listening ? "Stop dictation" : "Start dictation"}
            aria-pressed={dictation.listening}
            className={cn(
              dictation.listening &&
                "animate-pulse border-transparent bg-[var(--color-danger)] text-white hover:bg-[var(--color-danger)] hover:text-white",
            )}
            onClick={toggleDictation}
          >
            <Mic />
          </Button>
        )}
        <Button type="submit" size={compact ? "sm" : "default"} disabled={chat.pending || !draft.trim()}>
          Send
        </Button>
      </form>
      {dictation.supported && (
        <p
          role="status"
          className={cn("text-xs text-[var(--color-danger)]", dictation.error && "mt-1")}
        >
          {dictation.error}
        </p>
      )}
    </div>
  )
}
