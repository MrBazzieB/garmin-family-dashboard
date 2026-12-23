import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { Copy, Monitor, UserPlus } from "lucide-react"
import { useEffect, useState } from "react"
import { useSearchParams } from "react-router"
import { ChallengeForm } from "@/components/ChallengeForm"
import { Choice } from "@/components/Choice"
import { ChallengeCard, FeedRow, MemberCard, memberColors } from "@/components/FamilyBoard"
import { LoadError, LoadingBlocks, Page, SectionTitle } from "@/components/PageState"
import { Panel, panelClass } from "@/components/Panel"
import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import {
  cheerWorkout,
  createChallenge,
  createFamilyInvite,
  deleteChallenge,
  enterChallenge,
  fetchMe,
  leaveFamily,
  setFamilySharing,
  type ChallengeSpec,
  type Family as FamilyData,
  type SharingCategory,
} from "@/lib/api"
import { useFamily } from "@/lib/family"
import { QueryState } from "@/lib/queryState"
import { cn } from "@/lib/utils"

const CATEGORIES: { id: SharingCategory; label: string; what: string }[] = [
  { id: "movement", label: "Steps", what: "Daily steps, step goal and streak" },
  { id: "workouts", label: "Workouts", what: "Name, sport, time and distance of each workout. Never the route or heart rate" },
  { id: "sleep", label: "Sleep", what: "Hours and sleep score" },
  { id: "recovery", label: "Recovery", what: "Training readiness, Body Battery and resting heart rate" },
]

const FEED_SHOWN = 6
const WALL_REFRESH_MS = 60_000
const KEEP_SIGNED_IN_MS = 6 * 60 * 60_000

// Every family change answers with the whole family, so the page never shows a
// mix of before and after.
function useFamilyAction<T>(action: (input: T) => Promise<FamilyData>, onDone?: () => void) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: action,
    onSuccess: (family) => {
      queryClient.setQueryData(["family"], family)
      onDone?.()
    },
  })
}

function Invite() {
  const queryClient = useQueryClient()
  const [copied, setCopied] = useState(false)
  const invite = useMutation({
    mutationFn: createFamilyInvite,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["family"] }),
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
        {link ? "Make a new link" : "Invite someone"}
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

function Sharing({ family }: { family: FamilyData }) {
  const save = useFamilyAction(setFamilySharing)
  function toggle(id: SharingCategory) {
    const on = family.sharing.includes(id)
    save.mutate(on ? family.sharing.filter((c) => c !== id) : [...family.sharing, id])
  }
  return (
    <Panel>
      <SectionTitle hint="Off until you switch it on, and gone from everyone's screen when you switch it off. Weight, your journal, goals and coach chats can't be shared at all.">
        What you share
      </SectionTitle>
      <ul className="space-y-3">
        {CATEGORIES.map((c) => (
          <li key={c.id} className="flex items-center gap-3">
            <Choice on={family.sharing.includes(c.id)} onToggle={() => toggle(c.id)} disabled={save.isPending}>
              {c.label}
            </Choice>
            <span className="text-xs text-[var(--color-ink-secondary)]">{c.what}</span>
          </li>
        ))}
      </ul>
      {save.isError ? <p className="mt-2 text-sm text-[var(--color-danger)]">{save.error.message}</p> : null}
    </Panel>
  )
}

function Leave() {
  const [asking, setAsking] = useState(false)
  const leave = useFamilyAction(() => leaveFamily())
  return asking ? (
    <div className="flex flex-wrap items-center gap-2 text-sm">
      Leave this family? You stop seeing each other right away.
      <Button size="sm" variant="destructive" disabled={leave.isPending} onClick={() => leave.mutate(undefined)}>
        Leave
      </Button>
      <Button size="sm" variant="ghost" onClick={() => setAsking(false)}>
        Stay
      </Button>
    </div>
  ) : (
    <Button size="sm" variant="ghost" onClick={() => setAsking(true)}>
      Leave family
    </Button>
  )
}

// A tablet on the wall: keep the screen on while this is showing.
function useScreenAwake(on: boolean) {
  useEffect(() => {
    if (!on || !("wakeLock" in navigator)) return
    let lock: WakeLockSentinel | null = null
    const request = () => {
      if (document.visibilityState === "visible") {
        navigator.wakeLock.request("screen").then((l) => (lock = l), () => {})
      }
    }
    request()
    document.addEventListener("visibilitychange", request)
    return () => {
      document.removeEventListener("visibilitychange", request)
      void lock?.release()
    }
  }, [on])
}

function Board({ family, wall }: { family: FamilyData; wall: boolean }) {
  const [formOpen, setFormOpen] = useState(false)
  const [allWorkouts, setAllWorkouts] = useState(false)
  const create = useFamilyAction((spec: ChallengeSpec) => createChallenge(spec), () => setFormOpen(false))
  const enter = useFamilyAction(({ id, on }: { id: number; on: boolean }) => enterChallenge(id, on))
  const remove = useFamilyAction((id: number) => deleteChallenge(id))
  const cheer = useFamilyAction(({ owner, activity, on }: { owner: number; activity: string; on: boolean }) =>
    cheerWorkout(owner, activity, on),
  )
  const colors = memberColors(family.members)
  const failed = enter.error ?? remove.error ?? cheer.error
  const feed = allWorkouts ? family.feed : family.feed.slice(0, FEED_SHOWN)

  return (
    <>
      <div className={"grid gap-4 sm:grid-cols-[repeat(auto-fit,minmax(270px,1fr))]"}>
        {family.members.map((m) => (
          <MemberCard key={m.user_id} member={m} color={colors.get(m.user_id)!} />
        ))}
      </div>

      {failed ? (
        <p role="alert" className="text-sm text-[var(--color-danger)]">
          {failed.message}
        </p>
      ) : null}

      <section>
        <div className="mb-3 flex items-center justify-between">
          <h2 className="text-sm font-semibold">Challenges</h2>
          {wall ? null : (
            <Button size="sm" variant="outline" onClick={() => setFormOpen(true)}>
              New challenge
            </Button>
          )}
        </div>
        {family.challenges.length === 0 ? (
          <p className="text-sm text-[var(--color-ink-secondary)]">
            Nothing running. Start one: most steps this week, or 100 km together this month.
          </p>
        ) : (
          <div className="grid gap-4 sm:grid-cols-2">
            {family.challenges.map((c) => (
              <ChallengeCard
                key={c.id}
                challenge={c}
                colors={colors}
                onEnter={wall ? undefined : (on) => enter.mutate({ id: c.id, on })}
                onDelete={() => remove.mutate(c.id)}
              />
            ))}
          </div>
        )}
      </section>

      {feed.length > 0 ? (
        <section>
          <h2 className="mb-3 text-sm font-semibold">Recent workouts</h2>
          <ul className={cn(panelClass, "divide-y divide-[var(--color-hairline)] p-0")}>
            {feed.map((item) => (
              <FeedRow
                key={`${item.owner_id}-${item.activity_id}`}
                item={item}
                color={colors.get(item.owner_id)!}
                onCheer={
                  wall
                    ? undefined
                    : (on) => cheer.mutate({ owner: item.owner_id, activity: item.activity_id, on })
                }
              />
            ))}
          </ul>
          {feed.length < family.feed.length && !wall ? (
            <Button className="mt-3" variant="outline" onClick={() => setAllWorkouts(true)}>
              Show more
            </Button>
          ) : null}
        </section>
      ) : null}

      <Dialog open={formOpen} onOpenChange={setFormOpen}>
        <DialogContent className="sm:max-w-md">
          <DialogHeader>
            <DialogTitle>New challenge</DialogTitle>
          </DialogHeader>
          <ChallengeForm
            metrics={family.challenge_metrics}
            pending={create.isPending}
            error={create.error?.message ?? null}
            onSubmit={(spec) => create.mutate(spec)}
            onCancel={() => setFormOpen(false)}
          />
        </DialogContent>
      </Dialog>
    </>
  )
}

function Intro() {
  return (
    <Panel className="space-y-4 p-6">
      <div>
        <h2 className="text-xl font-semibold tracking-tight">Do it together</h2>
        <p className="mt-1 max-w-prose text-sm text-[var(--color-ink-secondary)]">
          Invite the people you live with to see each other's steps and workouts, cheer each other on, and take on
          challenges. Until someone chooses to share something, all anyone sees is their name.
        </p>
      </div>
      <Invite />
    </Panel>
  )
}

export default function Family() {
  const [params, setParams] = useSearchParams()
  const wall = params.get("wall") === "1"
  const query = useFamily(wall ? WALL_REFRESH_MS : undefined)
  // Asking who is signed in is what renews the session, and a wall display
  // never gets reloaded.
  useQuery({ queryKey: ["me"], queryFn: fetchMe, enabled: wall, refetchInterval: KEEP_SIGNED_IN_MS })
  useScreenAwake(wall)

  const content = (
    <QueryState query={query} loading={<LoadingBlocks heights={[220, 160]} />} error={<LoadError what="your family" />}>
      {(family) =>
        !family.in_family ? (
          <Intro />
        ) : (
          <>
            <Board family={family} wall={wall} />
            {wall ? null : (
              <>
                <Sharing family={family} />
                <Panel className="flex flex-wrap items-start justify-between gap-4">
                  <Invite />
                  <Leave />
                </Panel>
              </>
            )}
          </>
        )
      }
    </QueryState>
  )

  if (wall) {
    return (
      <main className="min-h-screen space-y-6 p-6" aria-label="Family wall display">
        {content}
        <button type="button" className="text-xs text-[var(--color-ink-muted)] underline" onClick={() => setParams({})}>
          Leave wall display
        </button>
      </main>
    )
  }
  return (
    <Page
      title="Family"
      className="max-w-5xl"
      actions={
        query.data?.in_family ? (
          <Button size="sm" variant="ghost" onClick={() => setParams({ wall: "1" })}>
            <Monitor aria-hidden="true" />
            <span className="hidden sm:inline">Wall display</span>
          </Button>
        ) : null
      }
    >
      {content}
    </Page>
  )
}
