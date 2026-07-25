import { useQuery } from "@tanstack/react-query"
import { useState } from "react"
import { DataTable } from "@/components/DataTable"
import { MetricChart } from "@/components/MetricChart"
import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { Skeleton } from "@/components/ui/skeleton"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { fetchSeries, type ChartSpec } from "@/lib/api"

const RANGES = ["7d", "30d", "90d", "1y"] as const

export function DetailDialog({
  open,
  title,
  spec,
  onClose,
}: {
  open: boolean
  title: string
  spec: ChartSpec
  onClose: () => void
}) {
  const [range, setRange] = useState<(typeof RANGES)[number]>(
    (spec.range as (typeof RANGES)[number]) ?? "30d",
  )
  const activeSpec: ChartSpec = { ...spec, range }
  const { data, isLoading } = useQuery({
    queryKey: ["series", activeSpec],
    queryFn: () => fetchSeries(activeSpec),
    enabled: open,
  })

  return (
    <Dialog open={open} onOpenChange={(next) => !next && onClose()}>
      <DialogContent className="sm:max-w-3xl">
        <DialogHeader>
          <DialogTitle>{title}</DialogTitle>
        </DialogHeader>

        <div className="flex gap-1">
          {RANGES.map((option) => (
            <Button
              key={option}
              size="sm"
              variant={option === range ? "default" : "outline"}
              onClick={() => setRange(option)}
            >
              {option}
            </Button>
          ))}
        </div>

        <Tabs defaultValue="chart">
          <TabsList>
            <TabsTrigger value="chart">Chart</TabsTrigger>
            <TabsTrigger value="table">Table</TabsTrigger>
          </TabsList>
          <TabsContent value="chart">
            {isLoading ? (
              <Skeleton className="h-[320px] w-full" />
            ) : (
              <MetricChart series={data?.series ?? []} chart={spec.chart ?? "line"} height={320} />
            )}
          </TabsContent>
          <TabsContent value="table">
            <DataTable series={data?.series ?? []} />
          </TabsContent>
        </Tabs>
      </DialogContent>
    </Dialog>
  )
}
