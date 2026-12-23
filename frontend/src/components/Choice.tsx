import type { ReactNode } from "react"
import { cn } from "@/lib/utils"

// A pressable pill: filters, tags, sharing switches.
export function Choice({
  on,
  onToggle,
  disabled,
  children,
}: {
  on: boolean
  onToggle: () => void
  disabled?: boolean
  children: ReactNode
}) {
  return (
    <button
      type="button"
      aria-pressed={on}
      disabled={disabled}
      onClick={onToggle}
      className={cn(
        "inline-flex min-h-8 items-center gap-1.5 rounded-full border px-3 py-1 text-sm transition-colors outline-none focus-visible:ring-3 focus-visible:ring-ring/50 disabled:opacity-50",
        on
          ? "border-[var(--color-accent-brand)] bg-[var(--color-accent-brand)]/12 text-[var(--color-ink)]"
          : "border-[var(--color-hairline)] bg-[var(--color-surface)] text-[var(--color-ink-secondary)] hover:text-[var(--color-ink)]",
      )}
    >
      {children}
    </button>
  )
}
