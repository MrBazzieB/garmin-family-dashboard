import { useQuery, useQueryClient } from "@tanstack/react-query"
import { useState } from "react"
import { Navigate, useNavigate } from "react-router"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { fetchMe, fetchSetupStatus, login } from "@/lib/api"
import { pendingInvite } from "@/lib/invite"

export default function Login() {
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const [username, setUsername] = useState("")
  const [password, setPassword] = useState("")
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  // An installed app can relaunch straight onto /login (its saved start page);
  // a still-valid session should go to the dashboard, not ask again.
  // Asked fresh under its own key: a cached ["me"] can outlive a sign-out.
  const session = useQuery({
    queryKey: ["session-probe"],
    queryFn: async () => {
      const user = await fetchMe()
      // Hand Gate the identity before redirecting to it, so a stale failed
      // (or still in-flight) ["me"] can't bounce the user back here.
      await queryClient.cancelQueries({ queryKey: ["me"] })
      queryClient.setQueryData(["me"], user)
      return user
    },
    retry: false,
    staleTime: 0,
    gcTime: 0,
  })

  const setup = useQuery({ queryKey: ["setup"], queryFn: fetchSetupStatus })

  async function submit(event: React.FormEvent) {
    event.preventDefault()
    setBusy(true)
    setError(null)
    try {
      await login(username, password)
      queryClient.clear()
      navigate(pendingInvite() ? "/join" : "/")
    } catch (err) {
      setError(err instanceof Error ? err.message : "Login failed")
    } finally {
      setBusy(false)
    }
  }

  if (session.isLoading) return null
  if (session.isSuccess && !busy) return <Navigate to="/" replace />

  return (
    <div className="flex min-h-screen items-center justify-center p-4 sm:p-6">
      <Card className="w-full max-w-sm">
        <CardHeader>
          <CardTitle>Sign in</CardTitle>
        </CardHeader>
        <CardContent>
          <form onSubmit={submit} className="space-y-4">
            <div className="space-y-2">
              <Label htmlFor="username">Username</Label>
              <Input id="username" value={username} autoComplete="username"
                onChange={(e: React.ChangeEvent<HTMLInputElement>) => setUsername(e.target.value)} required />
            </div>
            <div className="space-y-2">
              <Label htmlFor="password">Password</Label>
              <Input id="password" type="password" value={password}
                autoComplete="current-password"
                onChange={(e: React.ChangeEvent<HTMLInputElement>) => setPassword(e.target.value)} required />
            </div>
            {error && <p role="alert" className="text-sm text-[var(--color-danger)]">{error}</p>}
            <Button type="submit" className="w-full" disabled={busy}>
              {busy ? "Signing in…" : "Sign in"}
            </Button>
            {setup.data?.allow_registration !== false && (
              <a href="/setup" className="block text-center text-sm text-[var(--color-ink-muted)]">
                Add a person
              </a>
            )}
          </form>
        </CardContent>
      </Card>
    </div>
  )
}
