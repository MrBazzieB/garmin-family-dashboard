import type { ReactNode } from "react"
import { AppHeader } from "@/components/AppHeader"
import { Skeleton } from "@/components/ui/skeleton"
import { cn } from "@/lib/utils"

// The frame every newer page shares: header plus a centred column.
export function Page({
  title,
  actions,
  className,
  children,
}: {
  title: string
  actions?: ReactNode
  className?: string
  children: ReactNode
}) {
  return (
    <div className="min-h-screen">
      <AppHeader title={title} actions={actions} />
      <main className={cn("mx-auto max-w-4xl space-y-4 p-4 sm:p-6", className)}>{children}</main>
    </div>
  )
}

export function LoadingBlocks({ heights = [120, 240] }: { heights?: number[] }) {
  return (
    <div className="space-y-4" aria-busy="true">
      {heights.map((height, i) => (
        <Skeleton key={i} className="w-full rounded-xl" style={{ height }} />
      ))}
    </div>
  )
}

export function LoadError({ what }: { what: string }) {
  return (
    <p role="alert" className="text-sm text-[var(--color-danger)]">
      Couldn't load {what}. Reload the page to try again.
    </p>
  )
}

export function SectionTitle({ children, hint }: { children: ReactNode; hint?: ReactNode }) {
  return (
    <div className="mb-3">
      <h2 className="text-sm font-semibold">{children}</h2>
      {hint ? <p className="mt-0.5 text-xs text-[var(--color-ink-secondary)]">{hint}</p> : null}
    </div>
  )
}
