import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { useState } from "react"
import {
  clearCoachChat,
  fetchCoachChat,
  fetchCoachSettings,
  sendCoachChat,
  type ChatMessage,
} from "@/lib/api"
import { speak, stopSpeaking } from "@/lib/speech"

export type Bubble = { role: string; content: string }

export type CoachChat = ReturnType<typeof useCoachChat>

// The coach thread shared by the /coach page and the popup: persisted
// history, the optimistic overlay for an in-flight message, and the cache
// invalidation a reply implies. `active: false` defers loading history (the
// popup while closed); `pageContext` is sent with each message.
//
// The cached history is the record of what the server holds: a confirmed
// exchange is written into it directly, so the background refetch only
// replaces it with the same messages and a failed refetch loses nothing.
export function useCoachChat({
  active = true,
  pageContext,
}: { active?: boolean; pageContext?: string | null } = {}) {
  const queryClient = useQueryClient()
  const settings = useQuery({ queryKey: ["coachSettings"], queryFn: fetchCoachSettings })
  const configured = settings.data?.configured
  const history = useQuery({
    queryKey: ["coachChat"],
    queryFn: fetchCoachChat,
    enabled: active && configured === true,
  })
  // Bubbles the server has no record of: the in-flight message, and failed
  // exchanges with their error.
  const [extra, setExtra] = useState<Bubble[]>([])
  const [proposed, setProposed] = useState<"goal" | "plan" | null>(null)
  // Memories the last reply saved; cleared on the next send.
  const [remembered, setRemembered] = useState(0)

  const send = useMutation({
    mutationFn: ({ message }: { message: string; readReply: boolean }) =>
      sendCoachChat(message, pageContext ?? undefined),
    onMutate: ({ message }) => {
      stopSpeaking()
      setExtra((prev) => [...prev, { role: "user", content: message }])
      setRemembered(0)
    },
    onSuccess: async (r, { message, readReply }) => {
      if (readReply) speak(r.reply)
      if (r.proposed_goal_id != null) queryClient.invalidateQueries({ queryKey: ["goals"] })
      if (r.proposed_plan_id != null) {
        queryClient.invalidateQueries({ queryKey: ["plans"] })
        queryClient.invalidateQueries({ queryKey: ["plan"] })
      }
      // A plan proposal carries its own goal, so the plan is the news.
      if (r.proposed_plan_id != null) setProposed("plan")
      else if (r.proposed_goal_id != null) setProposed("goal")
      if (r.remembered) {
        setRemembered(r.remembered)
        queryClient.invalidateQueries({ queryKey: ["profile"] })
      }
      // A refetch started before the exchange was stored would overwrite it.
      await queryClient.cancelQueries({ queryKey: ["coachChat"] })
      const createdAt = new Date().toISOString()
      queryClient.setQueryData<{ messages: ChatMessage[] }>(["coachChat"], (prev) => ({
        messages: [
          ...(prev?.messages ?? []),
          { role: "user", content: message, created_at: createdAt },
          { role: "assistant", content: r.reply, created_at: createdAt },
        ],
      }))
      setExtra([])
      queryClient.invalidateQueries({ queryKey: ["coachChat"] })
    },
    onError: (e) => {
      // The server kept no record of a failed exchange, so the overlay stays.
      const message = e instanceof Error ? e.message : "request failed"
      setExtra((prev) => [...prev, { role: "error", content: `coach offline: ${message}` }])
    },
  })

  const clear = useMutation({
    mutationFn: clearCoachChat,
    onSuccess: async () => {
      stopSpeaking()
      await queryClient.cancelQueries({ queryKey: ["coachChat"] })
      queryClient.setQueryData<{ messages: ChatMessage[] }>(["coachChat"], { messages: [] })
      setExtra([])
      setProposed(null)
      setRemembered(0)
    },
  })

  const bubbles: Bubble[] = [
    ...(history.data?.messages ?? []).map((m) => ({ role: m.role, content: m.content })),
    ...extra,
  ]

  return {
    configured,
    bubbles,
    proposed,
    remembered,
    pending: send.isPending,
    // Returns false when nothing was sent (blank, or a reply is pending).
    // `readReply` reads the reply aloud when it arrives.
    send: (message: string, { readReply = false } = {}): boolean => {
      const text = message.trim()
      if (!text || send.isPending) return false
      send.mutate({ message: text, readReply })
      return true
    },
    clear: () => clear.mutate(),
  }
}
