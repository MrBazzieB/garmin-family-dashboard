import { useQuery } from "@tanstack/react-query"
import { BrainCircuit, Home, Lightbulb, ListOrdered, NotebookPen, UsersRound } from "lucide-react"
import { Link, useLocation } from "react-router"
import { fetchCoachSettings } from "@/lib/api"
import { cn } from "@/lib/utils"

// Routes where the bottom nav should not appear.
const HIDDEN_PATHS = new Set(["/login", "/setup", "/join"])

// The family page on a wall display is only the family page.
export const isWallDisplay = (location: { pathname: string; search: string }) =>
  location.pathname === "/family" && new URLSearchParams(location.search).get("wall") === "1"

interface NavItem {
  to: string
  label: string
  icon: React.ReactNode
}

export function BottomNav() {
  const location = useLocation()
  const coachSettings = useQuery({
    queryKey: ["coachSettings"],
    queryFn: fetchCoachSettings,
  })

  if (HIDDEN_PATHS.has(location.pathname) || isWallDisplay(location)) return null

  const icon = "h-5 w-5"
  const items: NavItem[] = [
    { to: "/", label: "Home", icon: <Home className={icon} aria-hidden="true" /> },
    { to: "/activities", label: "Activities", icon: <ListOrdered className={icon} aria-hidden="true" /> },
    { to: "/insights", label: "Insights", icon: <Lightbulb className={icon} aria-hidden="true" /> },
    { to: "/family", label: "Family", icon: <UsersRound className={icon} aria-hidden="true" /> },
    coachSettings.data?.configured
      ? { to: "/coach", label: "Coach", icon: <BrainCircuit className={icon} aria-hidden="true" /> }
      : { to: "/journal", label: "Journal", icon: <NotebookPen className={icon} aria-hidden="true" /> },
  ]

  return (
    <>
      {/* Flow spacer — occupies the same height as the fixed bar in normal flow on mobile */}
      <div className="h-[calc(4rem+env(safe-area-inset-bottom))] md:hidden" aria-hidden="true" />
      <nav
        aria-label="Bottom navigation"
        className="fixed bottom-0 left-0 right-0 z-40 flex border-t border-[var(--color-hairline)] bg-[var(--color-surface)]/90 pb-[env(safe-area-inset-bottom)] backdrop-blur md:hidden"
      >
        {items.map((item) => {
          const isActive = location.pathname === item.to
          return (
            <Link
              key={item.to}
              to={item.to}
              aria-label={item.label}
              aria-current={isActive ? "page" : undefined}
              className={cn(
                "flex min-h-[44px] flex-1 flex-col items-center justify-center gap-0.5 text-xs",
                isActive
                  ? "text-[var(--color-accent-brand)]"
                  : "text-[var(--color-ink-secondary)]",
              )}
            >
              {item.icon}
              <span>{item.label}</span>
            </Link>
          )
        })}
      </nav>
    </>
  )
}
