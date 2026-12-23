import { useQuery, useQueryClient } from "@tanstack/react-query"
import { fetchFamily, refreshFamily, type Family } from "@/lib/api"

const POLL_MS = 3_000

// The family, for any page. Like useSync(), asking for it is what keeps it
// fresh: the server fetches whoever's data is old, and this polls until that
// is done. `every` keeps asking, for a display nobody touches.
export function useFamily(every?: number) {
  const queryClient = useQueryClient()
  return useQuery({
    queryKey: ["family"],
    queryFn: () =>
      queryClient.getQueryData<Family>(["family"])?.refreshing ? fetchFamily() : refreshFamily(),
    refetchInterval: (query) => (query.state.data?.refreshing ? POLL_MS : (every ?? false)),
  })
}
