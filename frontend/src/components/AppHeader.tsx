import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import type { ReactNode } from "react"
import { Link, useLocation, useNavigate } from "react-router"
import {
  Activity,
  BarChart2,
  BookOpen,
  BrainCircuit,
  LayoutDashboard,
  LogOut,
  Moon,
  RefreshCw,
  Settings,
  Sun,
  UserRound,
} from "lucide-react"
import { Button } from "@/components/ui/button"
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"
import { fetchCoachSettings, logout, runSync } from "@/lib/api"
import { useTheme } from "@/lib/theme"
import { cn } from "@/lib/utils"

// The one header every authenticated page renders. Navigation lives in the
// menu so new pages get it for free; `actions` is the page-specific slot
// (e.g. the dashboard's Sync now button).
export function AppHeader({ title, actions }: { title: string; actions?: ReactNode }) {
  const navigate = useNavigate()
  const routerLocation = useLocation()
  const queryClient = useQueryClient()
  const { theme, toggle } = useTheme()
  const coachSettings = useQuery({
    queryKey: ["coachSettings"],
    queryFn: fetchCoachSettings,
  })
  const sync = useMutation({
    mutationFn: runSync,
    onSuccess: () => queryClient.invalidateQueries(),
  })

  function activeClass(path: string) {
    return routerLocation.pathname === path ? "text-[var(--color-accent-brand)]" : ""
  }

  return (
    <header className="sticky top-0 z-40 flex items-center justify-between border-b border-[var(--color-hairline)] bg-[var(--color-surface)]/90 px-4 py-3 backdrop-blur sm:px-6">
      <Link to="/" className="flex items-center gap-2">
        <Activity className="h-5 w-5 text-[var(--color-accent-brand)]" aria-hidden="true" />
        <h1 className="text-base font-semibold tracking-tight">{title}</h1>
      </Link>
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
              disabled={sync.isPending}
              onSelect={(e) => {
                e.preventDefault()
                sync.mutate()
              }}
            >
              <RefreshCw className="h-4 w-4" aria-hidden="true" />
              {sync.isPending ? "Syncing…" : "Sync now"}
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
