import { useQuery } from "@tanstack/react-query"
import type { ReactNode } from "react"
import { Link, useLocation, useNavigate } from "react-router"
import {
  Activity,
  BarChart2,
  BookOpen,
  BrainCircuit,
  Lightbulb,
  LayoutDashboard,
  ListOrdered,
  LogOut,
  Moon,
  NotebookPen,
  RefreshCw,
  Settings,
  Sun,
  UserRound,
  UsersRound,
} from "lucide-react"
import { Button } from "@/components/ui/button"
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"
import { fetchCoachSettings, logout } from "@/lib/api"
import { useSync } from "@/lib/sync"
import { useTheme } from "@/lib/theme"
import { cn } from "@/lib/utils"

const PAGES = [
  { path: "/activities", label: "Activities", icon: ListOrdered },
  { path: "/insights", label: "Insights", icon: Lightbulb },
  { path: "/journal", label: "Journal", icon: NotebookPen },
  { path: "/family", label: "Family", icon: UsersRound },
]

// The one header every authenticated page renders. Navigation lives in the
// menu so new pages get it for free; `actions` is the page-specific slot
// (e.g. the dashboard's Sync now button).
export function AppHeader({ title, actions }: { title: string; actions?: ReactNode }) {
  const navigate = useNavigate()
  const routerLocation = useLocation()
  const { theme, toggle } = useTheme()
  const coachSettings = useQuery({
    queryKey: ["coachSettings"],
    queryFn: fetchCoachSettings,
  })
  const sync = useSync()

  function activeClass(path: string) {
    return routerLocation.pathname === path ? "text-[var(--color-accent-brand)]" : ""
  }

  return (
    <header className="sticky top-0 z-40 flex items-center justify-between border-b border-[var(--color-hairline)] bg-[var(--color-surface)]/90 px-4 py-3 backdrop-blur sm:px-6">
      <Link to="/" className="flex items-center gap-2">
        <Activity className="h-5 w-5 text-[var(--color-accent-brand)]" aria-hidden="true" />
        <h1 className="text-base font-semibold tracking-tight">{title}</h1>
      </Link>
      {/* Wide screens get the main pages in reach; narrow ones have BottomNav. */}
      <nav aria-label="Main" className="hidden items-center gap-1 lg:flex">
        {PAGES.map(({ path, label }) => (
          <Link
            key={path}
            to={path}
            aria-current={routerLocation.pathname === path ? "page" : undefined}
            className={cn(
              "rounded-lg px-2.5 py-1 text-sm text-[var(--color-ink-secondary)] transition-colors hover:text-[var(--color-ink)]",
              activeClass(path),
            )}
          >
            {label}
          </Link>
        ))}
      </nav>
      <div className="flex items-center gap-2">
        {actions}
        <DropdownMenu>
          <DropdownMenuTrigger asChild>
            <Button variant="ghost" size="sm" aria-label="Menu">
              Menu
            </Button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="end">
            <DropdownMenuItem
              className={cn("gap-2", activeClass("/"))}
              onSelect={() => navigate("/")}
            >
              <LayoutDashboard className="h-4 w-4" aria-hidden="true" />
              Dashboard
            </DropdownMenuItem>
            {PAGES.map(({ path, label, icon: Icon }) => (
              <DropdownMenuItem
                key={path}
                className={cn("gap-2", activeClass(path))}
                onSelect={() => navigate(path)}
              >
                <Icon className="h-4 w-4" aria-hidden="true" />
                {label}
              </DropdownMenuItem>
            ))}
            {coachSettings.data?.configured && (
              <>
                <DropdownMenuItem
                  className={cn("gap-2", activeClass("/coach"))}
                  onSelect={() => navigate("/coach")}
                >
                  <BrainCircuit className="h-4 w-4" aria-hidden="true" />
                  Coach
                </DropdownMenuItem>
                <DropdownMenuItem
                  className={cn("gap-2", activeClass("/profile"))}
                  onSelect={() => navigate("/profile")}
                >
                  <UserRound className="h-4 w-4" aria-hidden="true" />
                  Athlete profile
                </DropdownMenuItem>
              </>
            )}
            <DropdownMenuItem
              className={cn("gap-2", activeClass("/dashboards"))}
              onSelect={() => navigate("/dashboards")}
            >
              <BarChart2 className="h-4 w-4" aria-hidden="true" />
              Saved dashboards
            </DropdownMenuItem>
            <DropdownMenuItem
              className={cn("gap-2", activeClass("/plans"))}
              onSelect={() => navigate("/plans")}
            >
              <BookOpen className="h-4 w-4" aria-hidden="true" />
              Training plans
            </DropdownMenuItem>
            <DropdownMenuItem
              className={cn("gap-2", activeClass("/data"))}
              onSelect={() => navigate("/data")}
            >
              <BarChart2 className="h-4 w-4" aria-hidden="true" />
              Browse data
            </DropdownMenuItem>
            <DropdownMenuItem
              className={cn("gap-2", activeClass("/settings"))}
              onSelect={() => navigate("/settings")}
            >
              <Settings className="h-4 w-4" aria-hidden="true" />
              Settings
            </DropdownMenuItem>
            <DropdownMenuSeparator />
            <DropdownMenuItem className="gap-2" onSelect={toggle}>
              {theme === "light" ? (
                <>
                  <Moon className="h-4 w-4" aria-hidden="true" />
                  Dark theme
                </>
              ) : (
                <>
                  <Sun className="h-4 w-4" aria-hidden="true" />
                  Light theme
                </>
              )}
            </DropdownMenuItem>
            <DropdownMenuItem
              className="gap-2"
              disabled={sync.running}
              onSelect={(e) => {
                e.preventDefault()
                sync.start()
              }}
            >
              <RefreshCw className="h-4 w-4" aria-hidden="true" />
              {sync.running ? "Syncing…" : "Sync now"}
            </DropdownMenuItem>
            <DropdownMenuItem
              className="gap-2"
              onSelect={() => logout().then(() => location.assign("/login"))}
            >
              <LogOut className="h-4 w-4" aria-hidden="true" />
              Sign out
            </DropdownMenuItem>
          </DropdownMenuContent>
        </DropdownMenu>
      </div>
    </header>
  )
}
