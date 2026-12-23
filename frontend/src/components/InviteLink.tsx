import { useMutation, useQueryClient } from "@tanstack/react-query"
import { Copy, UserPlus } from "lucide-react"
import { useState } from "react"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { createInvite } from "@/lib/api"

// Makes a single-use link: into the user's family, or only onto this server.
export function InviteLink({ toFamily = false }: { toFamily?: boolean }) {
  const queryClient = useQueryClient()
  const [copied, setCopied] = useState(false)
  const invite = useMutation({
    mutationFn: () => createInvite(toFamily),
    onSuccess: () => {
      setCopied(false)
      // The first family invite is what starts a family.
      if (toFamily) void queryClient.invalidateQueries({ queryKey: ["family"] })
    },
  })
  // In the fragment, which browsers never send, so the code stays out of
  // server and proxy logs.
  const link = invite.data ? `${location.origin}/join#${invite.data.code}` : null

  async function copy() {
    if (!link) return
    // Clipboard access needs HTTPS; on a plain-HTTP home network the link is
    // there to select by hand.
    await navigator.clipboard?.writeText(link)
    setCopied(Boolean(navigator.clipboard))
  }

  return (
    <div className="space-y-2">
      <Button variant="outline" onClick={() => invite.mutate()} disabled={invite.isPending}>
        <UserPlus aria-hidden="true" />
        {link ? "Make a new link" : toFamily ? "Invite to your family" : "Make an invite link"}
      </Button>
      {link ? (
        <div className="space-y-1">
          <div className="flex gap-2">
            <Input readOnly aria-label="Invite link" value={link} onFocus={(e) => e.target.select()} />
            <Button variant="outline" onClick={copy}>
              <Copy aria-hidden="true" />
              {copied ? "Copied" : "Copy"}
            </Button>
          </div>
          <p className="text-xs text-[var(--color-ink-secondary)]">
            Works once, for one person, for a week. Making another link cancels this one.
          </p>
        </div>
      ) : null}
      {invite.isError ? <p className="text-sm text-[var(--color-danger)]">{invite.error.message}</p> : null}
    </div>
  )
}
