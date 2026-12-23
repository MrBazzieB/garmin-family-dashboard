import { useMutation, useQuery } from "@tanstack/react-query"
import { Download } from "lucide-react"
import { useState } from "react"
import { Link } from "react-router"
import { InviteLink } from "@/components/InviteLink"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { changePassword, deleteAccount, EXPORT_URL, fetchMe, signOutOthers } from "@/lib/api"

function Problem({ error }: { error: Error | null }) {
  return error ? (
    <p role="alert" className="text-sm text-[var(--color-danger)]">
      {error.message}
    </p>
  ) : null
}

function Password() {
  const [current, setCurrent] = useState("")
  const [next, setNext] = useState("")
  const change = useMutation({
    mutationFn: () => changePassword(current, next),
    onSuccess: () => {
      setCurrent("")
      setNext("")
    },
  })
  return (
    <form
      className="space-y-3"
      onSubmit={(e) => {
        e.preventDefault()
        change.mutate()
      }}
    >
      <div className="grid gap-3 sm:grid-cols-2">
        <div className="space-y-1">
          <Label htmlFor="current-password">Current password</Label>
          <Input id="current-password" type="password" autoComplete="current-password" required value={current} onChange={(e) => setCurrent(e.target.value)} />
        </div>
        <div className="space-y-1">
          <Label htmlFor="new-password">New password</Label>
          <Input id="new-password" type="password" autoComplete="new-password" minLength={8} required value={next} onChange={(e) => setNext(e.target.value)} />
        </div>
      </div>
      <div className="flex items-center gap-3">
        <Button type="submit" variant="outline" disabled={change.isPending}>
          Change password
        </Button>
        {change.isSuccess ? <span className="text-sm">Changed. Your other devices are signed out.</span> : null}
      </div>
      <Problem error={change.error} />
    </form>
  )
}

function OtherDevices() {
  const end = useMutation({ mutationFn: signOutOthers })
  return (
    <div className="space-y-2">
      <div className="flex items-center gap-3">
        <Button variant="outline" onClick={() => end.mutate()} disabled={end.isPending}>
          Sign out other devices
        </Button>
        {end.data ? (
          <span className="text-sm">
            {end.data.ended === 0 ? "You weren't signed in anywhere else." : `Signed out ${end.data.ended}.`}
          </span>
        ) : null}
      </div>
      <Problem error={end.error} />
    </div>
  )
}

function DeleteAccount() {
  const [asking, setAsking] = useState(false)
  const [password, setPassword] = useState("")
  const remove = useMutation({
    mutationFn: () => deleteAccount(password),
    onSuccess: () => location.assign("/login"),
  })
  if (!asking) {
    return (
      <Button variant="destructive" onClick={() => setAsking(true)}>
        Delete my account
      </Button>
    )
  }
  return (
    <form
      className="space-y-3"
      onSubmit={(e) => {
        e.preventDefault()
        remove.mutate()
      }}
    >
      <p className="text-sm">
        This removes your account, everything synced from Garmin, your journal, goals and chats from this server. It
        can't be undone. Your Garmin account isn't touched.
      </p>
      <div className="space-y-1">
        <Label htmlFor="delete-password">Your password, to confirm</Label>
        <Input id="delete-password" type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} />
      </div>
      <div className="flex gap-2">
        <Button type="submit" variant="destructive" disabled={remove.isPending}>
          Delete everything
        </Button>
        <Button type="button" variant="ghost" onClick={() => setAsking(false)}>
          Keep my account
        </Button>
      </div>
      <Problem error={remove.error} />
    </form>
  )
}

export function AccountSettings() {
  const me = useQuery({ queryKey: ["me"], queryFn: fetchMe })
  return (
    <>
      <Card>
        <CardHeader>
          <CardTitle>Account</CardTitle>
        </CardHeader>
        <CardContent className="space-y-6">
          {me.data ? (
            <p className="text-sm text-[var(--color-ink-secondary)]">
              Signed in as {me.data.username}. This account is separate from your Garmin one.
            </p>
          ) : null}
          <Password />
          <OtherDevices />
        </CardContent>
      </Card>
      <Card>
        <CardHeader>
          <CardTitle>Let someone else use this dashboard</CardTitle>
        </CardHeader>
        <CardContent className="space-y-3">
          <p className="text-sm text-[var(--color-ink-secondary)]">
            They get their own private account. You don't see each other's data, and they don't join your family. To
            share with someone, invite them from the{" "}
            <Link to="/family" className="underline underline-offset-4">
              Family page
            </Link>{" "}
            instead.
          </p>
          <InviteLink />
        </CardContent>
      </Card>
      <Card>
        <CardHeader>
          <CardTitle>Your data</CardTitle>
        </CardHeader>
        <CardContent className="space-y-6">
          <div className="space-y-2">
            <p className="text-sm text-[var(--color-ink-secondary)]">
              Everything this dashboard holds about you, as spreadsheet files in a zip.
            </p>
            <Button variant="outline" asChild>
              <a href={EXPORT_URL} download>
                <Download aria-hidden="true" />
                Download my data
              </a>
            </Button>
          </div>
          <DeleteAccount />
        </CardContent>
      </Card>
    </>
  )
}
