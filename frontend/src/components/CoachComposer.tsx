import { Mic } from "lucide-react"
import { useEffect, useRef, useState } from "react"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import type { CoachChat } from "@/lib/coachChat"
import { useDictation } from "@/lib/dictation"
import { stopSpeaking, unlockSpeech } from "@/lib/speech"
import { cn } from "@/lib/utils"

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
  const [dictated, setDictated] = useState(false)
  const typedBeforeDictation = useRef("")
  const dictation = useDictation((transcript) => {
    setDraft([typedBeforeDictation.current, transcript].filter(Boolean).join(" "))
    if (transcript) setDictated(true)
  })

  useEffect(() => stopSpeaking, [])

  function typeOverDictation(value: string) {
    dictation.abort()
    setDraft(value)
    if (!value.trim()) setDictated(false)
  }

  function toggleDictation() {
    if (dictation.listening) {
      dictation.stop()
      return
    }
    stopSpeaking()
    typedBeforeDictation.current = draft.trim()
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
          if (dictated) unlockSpeech()
          if (chat.send(draft, { readReply: dictated })) {
            setDraft("")
            setDictated(false)
          }
        }}
      >
        <Input
          value={draft}
          onChange={(e) => typeOverDictation(e.target.value)}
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
