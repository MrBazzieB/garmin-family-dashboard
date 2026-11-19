import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { useState } from "react"
import { clearCoachChat, fetchCoachChat, fetchCoachSettings, sendCoachChat } from "@/lib/api"

export type Bubble = { role: string; content: string }

// The coach thread shared by the /coach page and the popup: persisted
// history, the optimistic overlay for an in-flight message, and the cache
// invalidation a reply implies. `active: false` defers loading history (the
// popup while closed); `pageContext` is sent with each message.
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
  // Bubbles shown on top of the persisted history until it is refetched.
  const [extra, setExtra] = useState<Bubble[]>([])
  const [proposed, setProposed] = useState<"goal" | "plan" | null>(null)

  const send = useMutation({
    mutationFn: (message: string) => sendCoachChat(message, pageContext ?? undefined),
    onMutate: (message) => {
      setExtra((prev) => [...prev, { role: "user", content: message }])
    },
    onSuccess: async (r) => {
      if (r.proposed_goal_id != null) queryClient.invalidateQueries({ queryKey: ["goals"] })
      if (r.proposed_plan_id != null) {
        queryClient.invalidateQueries({ queryKey: ["plans"] })
        queryClient.invalidateQueries({ queryKey: ["plan"] })
      }
      // A plan proposal carries its own goal, so the plan is the news.
      if (r.proposed_plan_id != null) setProposed("plan")
      else if (r.proposed_goal_id != null) setProposed("goal")
      // The server history now holds both the message and the reply. Drop
      // the overlay only once it is back, so nothing shows twice or blinks out.
      await queryClient.invalidateQueries({ queryKey: ["coachChat"] })
      setExtra([])
    },
    onError: (e) => {
      // The server kept no record of a failed exchange, so the overlay stays.
      const message = e instanceof Error ? e.message : "request failed"
      setExtra((prev) => [...prev, { role: "error", content: `coach offline: ${message}` }])
    },
  })

  const clear = useMutation({
    mutationFn: clearCoachChat,
    onSuccess: () => {
      setExtra([])
      setProposed(null)
      queryClient.invalidateQueries({ queryKey: ["coachChat"] })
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
    pending: send.isPending,
    // Returns false when nothing was sent (blank, or a reply is pending).
    send: (message: string): boolean => {
      const text = message.trim()
      if (!text || send.isPending) return false
      send.mutate(text)
      return true
    },
    clear: () => clear.mutate(),
  }
}
