import { useQuery } from "@tanstack/react-query"
import { BarChart2, BrainCircuit, Home, ListChecks, Settings } from "lucide-react"
import { Link, useLocation } from "react-router"
import { fetchCoachSettings } from "@/lib/api"
import { cn } from "@/lib/utils"

// Routes where the bottom nav should not appear.
const HIDDEN_PATHS = new Set(["/login", "/setup"])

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

  if (HIDDEN_PATHS.has(location.pathname)) return null

  const items: NavItem[] = [
    { to: "/", label: "Home", icon: <Home className="h-5 w-5" aria-hidden="true" /> },
    ...(coachSettings.data?.configured
      ? [
          {
            to: "/coach",
            label: "Coach",
            icon: <BrainCircuit className="h-5 w-5" aria-hidden="true" />,
          },
        ]
      : []),
    { to: "/plans", label: "Plans", icon: <ListChecks className="h-5 w-5" aria-hidden="true" /> },
    { to: "/data", label: "Data", icon: <BarChart2 className="h-5 w-5" aria-hidden="true" /> },
    {
      to: "/settings",
      label: "Settings",
      icon: <Settings className="h-5 w-5" aria-hidden="true" />,
    },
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
