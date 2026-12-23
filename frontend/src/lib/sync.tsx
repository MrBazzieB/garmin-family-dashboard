import { useMutation, useQuery, useQueryClient, type QueryClient } from "@tanstack/react-query"
import { useCallback, useEffect, useSyncExternalStore } from "react"
import { fetchSyncStatus, runSync, syncIfStale, type SyncStatus } from "@/lib/api"

const SYNC_KEY = ["sync"]
const POLL_MS = 2_000
// While a long first sync runs, how often the page picks up what has arrived.
const FILL_IN_MS = 30_000

function refreshEverythingElse(queryClient: QueryClient) {
  return queryClient.invalidateQueries({ predicate: (q) => q.queryKey[0] !== SYNC_KEY[0] })
}

// Sync state for any page. Asking for it is also what keeps data fresh: the
// server starts a sync if the last one is old, both on opening the app and on
// coming back to it (the query refetches on focus).
export function useSync() {
  const queryClient = useQueryClient()
  const status = useQuery({
    queryKey: SYNC_KEY,
    queryFn: () =>
      queryClient.getQueryData<SyncStatus>(SYNC_KEY)?.running ? fetchSyncStatus() : syncIfStale(),
    refetchInterval: (query) => (query.state.data?.running ? POLL_MS : false),
  })
  const start = useMutation({
    mutationFn: runSync,
    onSuccess: (started) => queryClient.setQueryData(SYNC_KEY, started),
  })
  return {
    status: status.data,
    running: start.isPending || (status.data?.running ?? false),
    start: () => start.mutate(),
    error: start.error,
  }
}

// Reloads the page's data as a sync delivers it and once more when it ends.
// Mount once; it only watches the status useSync() keeps, and fetches nothing.
// It reads the cache rather than observing the query, because signing in clears
// the cache and an observer would keep watching the query that was removed.
export function SyncWatcher() {
  const queryClient = useQueryClient()
  const running = useSyncExternalStore(
    useCallback((notify) => queryClient.getQueryCache().subscribe(notify), [queryClient]),
    () => queryClient.getQueryData<SyncStatus>(SYNC_KEY)?.running ?? false,
  )

  useEffect(() => {
    if (!running) return
    const timer = setInterval(() => refreshEverythingElse(queryClient), FILL_IN_MS)
    return () => {
      clearInterval(timer)
      void refreshEverythingElse(queryClient)
    }
  }, [running, queryClient])

  return null
}

const STAGES: Record<string, string> = {
  starting: "Starting",
  activities: "Activity list",
  days: "Daily data",
  fitness: "Fitness scores",
  intraday: "Minute-by-minute data",
  details: "Activity details",
  tracks: "Routes and charts",
}

// "Daily data, 34 of 365"
export function describeProgress(status: SyncStatus): string {
  const stage = STAGES[status.stage ?? "starting"] ?? "Syncing"
  return status.total > 0 ? `${stage}, ${status.done} of ${status.total}` : stage
}
