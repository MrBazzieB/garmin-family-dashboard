import { useLayoutEffect, useRef } from "react"
import type { CoachChat } from "@/lib/coachChat"

// Scrolls the coach thread to its end when it opens, a message is sent, or a reply lands.
export function ThreadEnd({ chat, className }: { chat: CoachChat; className?: string }) {
  const end = useRef<HTMLDivElement>(null)
  useLayoutEffect(() => {
    end.current?.scrollIntoView({ block: "end" })
  }, [chat.bubbles.length, chat.pending])
  return <div ref={end} className={className} />
}
