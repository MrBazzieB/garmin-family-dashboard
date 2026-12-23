import { Link } from "react-router"
import { ChallengeCard, memberColors } from "@/components/FamilyBoard"
import { SectionTitle } from "@/components/PageState"
import { Panel } from "@/components/Panel"
import { Button } from "@/components/ui/button"
import { useFamily } from "@/lib/family"

// The dashboard's family card: today's steps, and the challenge that's on.
export function FamilyCard() {
  const { data } = useFamily()
  if (!data) return null
  if (!data.in_family) {
    return (
      <Panel>
        <SectionTitle hint="See each other's steps and workouts, and take on challenges together. You choose what you share.">
          Family
        </SectionTitle>
        <Button asChild size="sm" variant="outline">
          <Link to="/family">Set up your family</Link>
        </Button>
      </Panel>
    )
  }
  const colors = memberColors(data.members)
  const sharing = data.members
    .filter((m) => m.movement)
    .sort((a, b) => (b.movement?.steps_today ?? 0) - (a.movement?.steps_today ?? 0))
  const most = Math.max(...sharing.map((m) => m.movement?.steps_today ?? 0), 1)
  const running = data.challenges.find((c) => c.status === "running")
  return (
    <div className="space-y-3">
      <Panel>
        <div className="flex items-start justify-between">
          <SectionTitle>Family steps today</SectionTitle>
          <Link to="/family" className="text-xs underline underline-offset-4">
            Open family
          </Link>
        </div>
        {sharing.length === 0 ? (
          <p className="text-sm text-[var(--color-ink-secondary)]">Nobody is sharing steps yet.</p>
        ) : (
          <ul className="space-y-2">
            {sharing.map((m) => (
              <li key={m.user_id} className="text-sm">
                <div className="flex items-baseline justify-between">
                  <span>{m.name}</span>
                  <span className="tabular-nums text-[var(--color-ink-secondary)]">
                    {(m.movement?.steps_today ?? 0).toLocaleString()}
                  </span>
                </div>
                <div className="mt-1 h-1.5 rounded-full bg-[var(--color-hairline)]/60">
                  <div
                    className="h-full rounded-full"
                    style={{
                      width: `${((m.movement?.steps_today ?? 0) / most) * 100}%`,
                      background: colors.get(m.user_id),
                    }}
                  />
                </div>
              </li>
            ))}
          </ul>
        )}
      </Panel>
      {running ? <ChallengeCard challenge={running} colors={colors} /> : null}
    </div>
  )
}
