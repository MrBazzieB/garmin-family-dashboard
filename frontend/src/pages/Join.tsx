import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { useEffect, useState } from "react"
import { Link, useNavigate } from "react-router"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { fetchMe, joinFamily, lookUpInvite } from "@/lib/api"
import { clearInvite, takeInviteFromUrl } from "@/lib/invite"
import { isApiStatus } from "@/lib/queryState"

export default function Join() {
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const [code] = useState(takeInviteFromUrl)
  const invite = useQuery({
    queryKey: ["invite", code],
    queryFn: () => lookUpInvite(code!),
    enabled: code !== null,
    retry: false,
  })
  const spent = isApiStatus(invite.error, 404)
  useEffect(() => {
    // Left in the tab, a dead code would be sent along with, and sink, an
    // ordinary sign-up.
    if (spent) clearInvite()
  }, [spent])
  const me = useQuery({ queryKey: ["me"], queryFn: fetchMe, retry: false })
  const join = useMutation({
    mutationFn: () => joinFamily(code!),
    onSuccess: (family) => {
      clearInvite()
      queryClient.setQueryData(["family"], family)
      navigate("/family", { replace: true })
    },
  })

  if (invite.isLoading || me.isLoading) return null
  const from = invite.data?.invited_by
  return (
    <div className="flex min-h-screen items-center justify-center p-4 sm:p-6">
      <Card className="w-full max-w-md">
        <CardHeader>
          <CardTitle>{from ? `${from} invited you to their family` : "This invite doesn't work"}</CardTitle>
        </CardHeader>
        <CardContent className="space-y-4 text-sm">
          {from ? (
            <>
              <p className="text-[var(--color-ink-secondary)]">
                You'll see what the others share. They see your name, and nothing else until you choose to share it.
              </p>
              {me.data ? (
                <Button className="w-full" onClick={() => join.mutate()} disabled={join.isPending}>
                  Join as {me.data.display_name ?? me.data.username}
                </Button>
              ) : (
                <div className="space-y-2">
                  <Button className="w-full" asChild>
                    <Link to="/setup">Create an account</Link>
                  </Button>
                  <Button className="w-full" variant="outline" asChild>
                    <Link to="/login">I already have one</Link>
                  </Button>
                </div>
              )}
              {join.isError ? (
                <p role="alert" className="text-[var(--color-danger)]">
                  {join.error.message}
                </p>
              ) : null}
            </>
          ) : (
            <>
              <p className="text-[var(--color-ink-secondary)]">
                Invite links work once and for a week. Ask for a new one.
              </p>
              <Button variant="outline" asChild>
                <Link to="/">Go to the dashboard</Link>
              </Button>
            </>
          )}
        </CardContent>
      </Card>
    </div>
  )
}
