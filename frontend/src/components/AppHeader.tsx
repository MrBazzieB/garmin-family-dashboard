import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import type { ReactNode } from "react"
import { useNavigate } from "react-router"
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

// The one header every authenticated page renders. Navigation lives in the
// menu so new pages get it for free; `actions` is the page-specific slot
// (e.g. the dashboard's Sync now button).
export function AppHeader({ title, actions }: { title: string; actions?: ReactNode }) {
  const navigate = useNavigate()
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

  return (
    <header className="sticky top-0 z-40 flex items-center justify-between border-b border-[var(--color-hairline)] bg-[var(--color-surface)] px-6 py-3">
      <h1 className="text-sm font-bold">{title}</h1>
      <div className="flex items-center gap-2">
        {actions}
        <DropdownMenu>
          <DropdownMenuTrigger asChild>
            <Button variant="ghost" size="sm" aria-label="Menu">
              Menu
            </Button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="end">
            <DropdownMenuItem onSelect={() => navigate("/")}>Dashboard</DropdownMenuItem>
            {coachSettings.data?.configured && (
              <DropdownMenuItem onSelect={() => navigate("/coach")}>Coach</DropdownMenuItem>
            )}
            <DropdownMenuItem onSelect={() => navigate("/dashboards")}>
              Saved dashboards
            </DropdownMenuItem>
            <DropdownMenuItem onSelect={() => navigate("/plans")}>
              Training plans
            </DropdownMenuItem>
            <DropdownMenuItem onSelect={() => navigate("/data")}>
              Browse data
            </DropdownMenuItem>
            <DropdownMenuItem onSelect={() => navigate("/settings")}>
              Settings
            </DropdownMenuItem>
            <DropdownMenuSeparator />
            <DropdownMenuItem onSelect={toggle}>
              {theme === "light" ? "Dark theme" : "Light theme"}
            </DropdownMenuItem>
            <DropdownMenuItem
              disabled={sync.isPending}
              onSelect={(e) => {
                e.preventDefault()
                sync.mutate()
              }}
            >
              {sync.isPending ? "Syncing…" : "Sync now"}
            </DropdownMenuItem>
            <DropdownMenuItem onSelect={() => logout().then(() => location.assign("/login"))}>
              Sign out
            </DropdownMenuItem>
          </DropdownMenuContent>
        </DropdownMenu>
      </div>
    </header>
  )
}
