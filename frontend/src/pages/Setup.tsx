import { useQuery } from "@tanstack/react-query"
import { useState } from "react"
import { Link, useNavigate } from "react-router"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { apiPost, fetchMe, fetchSetupStatus } from "@/lib/api"
import { clearInvite, pendingInvite } from "@/lib/invite"
import { isApiStatus } from "@/lib/queryState"

type Step = "account" | "garmin" | "mfa" | "syncing"

export default function Setup() {
  const navigate = useNavigate()
  // A signed-in user arrives here to reconnect Garmin, not to make an account.
  const me = useQuery({ queryKey: ["me"], queryFn: fetchMe, retry: false })
  const setup = useQuery({ queryKey: ["setup"], queryFn: fetchSetupStatus })
  const [invite, setInvite] = useState(pendingInvite)
  const closed = setup.data && !setup.data.needs_setup && !setup.data.allow_registration && !invite
  const [chosenStep, setStep] = useState<Step | null>(null)
  const step: Step = chosenStep ?? (me.data ? "garmin" : "account")
  const [form, setForm] = useState({
    username: "",
    password: "",
    displayName: "",
    garminEmail: "",
    garminPassword: "",
    code: "",
  })
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  const set = (key: keyof typeof form) => (e: React.ChangeEvent<HTMLInputElement>) =>
    setForm((current) => ({ ...current, [key]: e.target.value }))

  async function run(action: () => Promise<void>) {
    setBusy(true)
    setError(null)
    try {
      await action()
    } catch (err) {
      setError(err instanceof Error ? err.message : "Something went wrong")
    } finally {
      setBusy(false)
    }
  }

  const createAccount = (e: React.FormEvent) => {
    e.preventDefault()
    return run(async () => {
      try {
        await apiPost("/api/setup/account", {
          username: form.username,
          password: form.password,
          display_name: form.displayName || null,
          invite,
        })
      } catch (err) {
        if (invite && isApiStatus(err, 404)) {
          clearInvite()
          setInvite(null)
        }
        throw err
      }
      clearInvite()
      setStep("garmin")
    })
  }

  const linkGarmin = (e: React.FormEvent) => {
    e.preventDefault()
    return run(async () => {
      const result = await apiPost<{ status: string }>("/api/setup/garmin", {
        email: form.garminEmail,
        password: form.garminPassword,
      })
      setStep(result.status === "mfa_required" ? "mfa" : "syncing")
      if (result.status !== "mfa_required") finish()
    })
  }

  const submitMfa = (e: React.FormEvent) => {
    e.preventDefault()
    return run(async () => {
      await apiPost("/api/setup/garmin/mfa", { code: form.code })
      setStep("syncing")
      finish()
    })
  }

  function finish() {
    setTimeout(() => navigate("/"), 1500)
  }

  if (me.isLoading) return null

  return (
    <div className="flex min-h-screen items-center justify-center p-4 sm:p-6">
      <Card className="w-full max-w-md">
        <CardHeader>
          <CardTitle>
            {step === "account" && "Create your dashboard account"}
            {step === "garmin" && "Connect your Garmin account"}
            {step === "mfa" && "Enter your verification code"}
            {step === "syncing" && "Pulling your Garmin history…"}
          </CardTitle>
        </CardHeader>
        <CardContent>
          {step === "account" && closed && (
            <div className="space-y-4 text-sm">
              <p className="text-[var(--color-ink-secondary)]">
                New accounts need an invite link here. Ask someone who already uses this dashboard to send you one from
                their Family page.
              </p>
              <Link to="/login" className="underline underline-offset-4">
                I already have an account
              </Link>
            </div>
          )}

          {step === "account" && !closed && (
            <form onSubmit={createAccount} className="space-y-4">
              <div className="space-y-2">
                <Label htmlFor="username">Username</Label>
                <Input id="username" value={form.username} onChange={set("username")} required />
              </div>
              <div className="space-y-2">
                <Label htmlFor="password">Password</Label>
                <Input
                  id="password"
                  type="password"
                  value={form.password}
                  onChange={set("password")}
                  minLength={8}
                  required
                />
              </div>
              <div className="space-y-2">
                <Label htmlFor="displayName">Display name (optional)</Label>
                <Input id="displayName" value={form.displayName} onChange={set("displayName")} />
              </div>
              {error && (
                <p role="alert" className="text-sm text-[var(--color-danger)]">
                  {error}
                </p>
              )}
              <Button type="submit" className="w-full" disabled={busy}>
                Continue
              </Button>
            </form>
          )}

          {step === "garmin" && (
            <form onSubmit={linkGarmin} className="space-y-4">
              <p className="text-sm text-[var(--color-ink-secondary)]">
                Your Garmin password is used once to obtain an access token and is never stored.
              </p>
              <div className="space-y-2">
                <Label htmlFor="garminEmail">Garmin email</Label>
                <Input
                  id="garminEmail"
                  type="email"
                  value={form.garminEmail}
                  onChange={set("garminEmail")}
                  required
                />
              </div>
              <div className="space-y-2">
                <Label htmlFor="garminPassword">Garmin password</Label>
                <Input
                  id="garminPassword"
                  type="password"
                  value={form.garminPassword}
                  onChange={set("garminPassword")}
                  required
                />
              </div>
              {error && (
                <p role="alert" className="text-sm text-[var(--color-danger)]">
                  {error}
                </p>
              )}
              <Button type="submit" className="w-full" disabled={busy}>
                Link Garmin account
              </Button>
            </form>
          )}

          {step === "mfa" && (
            <form onSubmit={submitMfa} className="space-y-4">
              <div className="space-y-2">
                <Label htmlFor="code">Verification code</Label>
                <Input id="code" value={form.code} onChange={set("code")} required />
              </div>
              {error && (
                <p role="alert" className="text-sm text-[var(--color-danger)]">
                  {error}
                </p>
              )}
              <Button type="submit" className="w-full" disabled={busy}>
                Verify
              </Button>
            </form>
          )}

          {step === "syncing" && (
            <p className="text-sm text-[var(--color-ink-secondary)]">
              We're pulling your history in the background. Taking you to your dashboard…
            </p>
          )}
        </CardContent>
      </Card>
    </div>
  )
}
