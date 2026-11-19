import { useQuery } from "@tanstack/react-query"
import { MetricChart } from "@/components/MetricChart"
import { Skeleton } from "@/components/ui/skeleton"
import { fetchSeries, type ChartSpec } from "@/lib/api"
import { cn } from "@/lib/utils"
import { panelClass } from "@/components/Panel"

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
      className={cn(panelClass, "w-full text-left transition-[box-shadow,border-color] hover:shadow-[var(--shadow-card-hover)] hover:border-[var(--color-accent-brand)]/50")}
    >
      <p className="mb-2 text-sm font-semibold">{title}</p>
      {isLoading ? (
        <Skeleton className="h-[200px] w-full" />
      ) : (
        <MetricChart
          series={data?.series ?? []}
          chart={spec.chart ?? "line"}
          height={200}
          granularity={spec.granularity}
        />
      )}
    </button>
  )
}
