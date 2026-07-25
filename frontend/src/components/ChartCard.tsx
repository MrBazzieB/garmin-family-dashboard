import { useQuery } from "@tanstack/react-query"
import { MetricChart } from "@/components/MetricChart"
import { Skeleton } from "@/components/ui/skeleton"
import { fetchSeries, type ChartSpec } from "@/lib/api"

export function ChartCard({
  title,
  spec,
  onOpen,
}: {
  title: string
  spec: ChartSpec
  onOpen: () => void
}) {
  const { data, isLoading } = useQuery({
    queryKey: ["series", spec],
    queryFn: () => fetchSeries(spec),
  })
  return (
    <button
      type="button"
      onClick={onOpen}
      className="w-full rounded-lg border border-[var(--color-hairline)] bg-[var(--color-surface)] p-4 text-left transition hover:border-[var(--color-series-1)]"
    >
      <p className="mb-2 text-xs font-semibold">{title}</p>
      {isLoading ? (
        <Skeleton className="h-[200px] w-full" />
      ) : (
        <MetricChart series={data?.series ?? []} chart={spec.chart ?? "line"} height={200} />
      )}
    </button>
  )
}
