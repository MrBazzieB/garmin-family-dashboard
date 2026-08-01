import { cn } from "@/lib/utils"

/** Canonical card recipe — use as a component or import `panelClass` for non-div hosts. */
export const panelClass =
  "rounded-xl border border-[var(--color-hairline)] bg-[var(--color-surface)] p-4 shadow-[var(--shadow-card)]"

export function Panel({
  className,
  children,
}: {
  className?: string
  children?: React.ReactNode
}) {
  return <div className={cn(panelClass, className)}>{children}</div>
}
