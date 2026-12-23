import { RefreshCw } from "lucide-react"
import { Panel } from "@/components/Panel"
import { Button } from "@/components/ui/button"
import { formatAgo } from "@/lib/format"
import { describeProgress, useSync } from "@/lib/sync"
import { cn } from "@/lib/utils"

export function SyncControl() {
  const { status, running, start } = useSync()
  const label = running
    ? status?.running
      ? describeProgress(status)
      : "Starting"
    : status?.last_sync_at
      ? `Updated ${formatAgo(status.last_sync_at)}`
      : null
  return (
    <div className="flex items-center gap-2">
      {label ? (
        <span className="hidden text-xs text-[var(--color-ink-muted)] sm:inline">{label}</span>
      ) : null}
      <Button size="sm" variant="outline" onClick={start} disabled={running}>
        <RefreshCw className={cn(running && "animate-spin")} aria-hidden="true" />
        {running ? "Syncing…" : "Sync now"}
      </Button>
    </div>
  )
}

// The first sync pulls a year and takes most of an hour. Without this the
// dashboard looks broken until it ends.
export function FirstSyncNotice() {
  const { status } = useSync()
  if (!status?.running || status.last_sync_at) return null
  const share = status.total > 0 ? status.done / status.total : 0
  return (
    <Panel className="mx-4 mt-4 sm:mx-6">
      <p className="text-sm font-semibold">Pulling your Garmin history</p>
      <p className="mt-1 text-sm text-[var(--color-ink-secondary)]">
        {describeProgress(status)}. Newest days come first and the dashboard fills in as they
        arrive, so you can close this page and come back.
      </p>
      <div className="mt-3 h-1.5 rounded-full bg-[var(--color-hairline)]">
        <div
          className="h-full rounded-full bg-[var(--color-accent-brand)] transition-[width]"
          style={{ width: `${share * 100}%` }}
        />
      </div>
    </Panel>
  )
}
