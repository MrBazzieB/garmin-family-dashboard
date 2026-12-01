import { useQuery } from "@tanstack/react-query"
import { useState } from "react"
import { Link } from "react-router"
import { AppHeader } from "@/components/AppHeader"
import { Markdown } from "@/components/Markdown"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { fetchProfile } from "@/lib/api"
import { useCoachChat } from "@/lib/coachChat"

export default function Coach() {
  const chat = useCoachChat()
  const profile = useQuery({
    queryKey: ["profile"],
    queryFn: fetchProfile,
    enabled: chat.configured === true,
  })
  const [draft, setDraft] = useState("")

  if (chat.configured === false) {
    return (
      <div className="mx-auto max-w-2xl p-4 sm:p-6">
        <p>
          The coach isn't configured yet.{" "}
          <Link to="/settings" className="underline underline-offset-4">Configure it in Settings</Link>.
        </p>
      </div>
    )
  }

  const clearAction = (
    <Button variant="ghost" size="sm" disabled={chat.pending} onClick={chat.clear}>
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
          {chat.bubbles.map((b, i) => (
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
          {chat.pending && <p className="animate-pulse text-sm opacity-70">Thinking…</p>}
          {chat.proposed === "plan" && (
            <p className="text-sm">
              The coach proposed a training plan —{" "}
              <Link to="/plans" className="underline underline-offset-4">review it on your dashboard</Link>.
            </p>
          )}
          {chat.proposed === "goal" && (
            <p className="text-sm">
              The coach proposed a goal —{" "}
              <Link to="/" className="underline underline-offset-4">review it on your dashboard</Link>.
            </p>
          )}
          {chat.remembered > 0 && (
            <p className="text-sm">
              Saved {chat.remembered} {chat.remembered === 1 ? "memory" : "memories"} —{" "}
              <Link to="/profile" className="underline underline-offset-4">see your profile</Link>.
            </p>
          )}
        </div>
        <form
          className="mt-4 flex gap-2"
          onSubmit={(e) => {
            e.preventDefault()
            if (chat.send(draft)) setDraft("")
          }}
        >
          <Input
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            placeholder="Ask your coach…"
            enterKeyHint="send"
          />
          <Button type="submit" disabled={chat.pending || !draft.trim()}>
            Send
          </Button>
        </form>
      </div>
    </div>
  )
}
