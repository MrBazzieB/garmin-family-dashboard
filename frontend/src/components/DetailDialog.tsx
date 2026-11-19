import { useMutation, useQuery } from "@tanstack/react-query"
import { useEffect, useState } from "react"
import type { DateRange } from "react-day-picker"
import { useNavigate } from "react-router"
import { DataTable } from "@/components/DataTable"
import { Markdown } from "@/components/Markdown"
import { MetricChart } from "@/components/MetricChart"
import { Button } from "@/components/ui/button"
import { Calendar } from "@/components/ui/calendar"
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover"
import { Skeleton } from "@/components/ui/skeleton"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { explainChart, fetchCoachSettings, fetchSeries, type ChartSpec } from "@/lib/api"
import { RANGE_PRESETS } from "@/lib/chartSpecEnums"
import { fromISODate, isISODate, toISODate } from "@/lib/dates"

// Pinned to en-US so the rendered label ("Jul 7 – Jul 9") is stable across
// environments and testable. The UI is English throughout.
const LABEL = new Intl.DateTimeFormat("en-US", { month: "short", day: "numeric" })

export type RangePatch = {
  range: ChartSpec["range"]
  start?: string
  end?: string
}

export function DetailDialog({
  open,
  title,
  spec,
  onRangeChange,
  onClose,
}: {
  open: boolean
  title: string
  spec: ChartSpec
  onRangeChange: (patch: RangePatch) => void
  onClose: () => void
}) {
  const navigate = useNavigate()
  const [pickerOpen, setPickerOpen] = useState(false)
  // pendingRange holds the in-progress calendar selection while the picker
  // is open. It is transient UI state only — the committed range always lives
  // in spec / the URL (Task 4 wires that up).
  const [pendingRange, setPendingRange] = useState<DateRange | undefined>()

  // One clock reading per render, shared by endMonth and disabled: two separate
  // new Date() calls could straddle midnight and disagree.
  const today = new Date()

  const custom =
    spec.range === "custom" && spec.start && spec.end
      ? { from: fromISODate(spec.start), to: fromISODate(spec.end) }
      : undefined

  const { data, isLoading } = useQuery({
    queryKey: ["series", spec],
    queryFn: () => fetchSeries(spec),
    enabled: open,
  })

  const coachSettings = useQuery({
    queryKey: ["coachSettings"],
    queryFn: fetchCoachSettings,
  })

  const explain = useMutation({ mutationFn: () => explainChart(spec) })

  // Clear stale explanation when the spec changes (e.g. user picks a new range).
  const specKey = JSON.stringify(spec)
  useEffect(() => {
    explain.reset()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [specKey])

  function handlePickerOpenChange(next: boolean) {
    if (next) {
      // Seed the pending selection from the committed custom range so the
      // calendar opens with the correct highlighting.
      setPendingRange(custom)
    }
    setPickerOpen(next)
  }

  function handleSelect(next: DateRange | undefined) {
    // Range mode fires with only `from` on the first click (min={1} ensures
    // to: undefined on the first click). Half a range is not a query — wait
    // for both ends.
    setPendingRange(next)
    if (!next?.from || !next?.to) return
    onRangeChange({ range: "custom", start: toISODate(next.from), end: toISODate(next.to) })
    setPickerOpen(false)
  }

  return (
    <Dialog open={open} onOpenChange={(next) => !next && onClose()}>
      <DialogContent className="max-h-[90dvh] overflow-y-auto sm:max-w-3xl">
        <DialogHeader>
          <DialogTitle>{title}</DialogTitle>
        </DialogHeader>

        <div className="flex flex-wrap gap-1">
          {RANGE_PRESETS.map((option) => (
            <Button
              key={option}
              size="sm"
              variant={option === spec.range ? "default" : "outline"}
              onClick={() => onRangeChange({ range: option })}
            >
              {option}
            </Button>
          ))}
          <Popover open={pickerOpen} onOpenChange={handlePickerOpenChange}>
            <PopoverTrigger asChild>
              <Button size="sm" variant={custom ? "default" : "outline"}>
                {custom ? `${LABEL.format(custom.from)} – ${LABEL.format(custom.to)}` : "Custom"}
              </Button>
            </PopoverTrigger>
            <PopoverContent className="w-auto p-0" align="start">
              <Calendar
                mode="range"
                min={1}
                numberOfMonths={2}
                // endMonth caps paging at the current month, which also anchors
                // the two-month view to [previous, current] rather than
                // [current, next] — the next month is entirely in the future
                // and would render as a fully disabled, dead panel.
                endMonth={today}
                defaultMonth={custom?.from ?? (spec.end ? fromISODate(spec.end) : undefined)}
                selected={pendingRange}
                onSelect={handleSelect}
                disabled={{ after: today }}
                autoFocus
              />
            </PopoverContent>
          </Popover>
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
              <MetricChart
                series={data?.series ?? []}
                chart={spec.chart ?? "line"}
                height={320}
                granularity={spec.granularity}
                // A weekly point's date is its Monday, not a day to open.
                onDateClick={
                  spec.granularity === "week"
                    ? undefined
                    : (date) => {
                        if (isISODate(date)) navigate(`/day/${date}`)
                      }
                }
              />
            )}
          </TabsContent>
          <TabsContent value="table">
            <DataTable series={data?.series ?? []} granularity={spec.granularity} />
          </TabsContent>
        </Tabs>

        {coachSettings.data?.configured && (
          <div>
            <Button
              size="sm"
              variant="outline"
              disabled={explain.isPending}
              onClick={() => explain.mutate()}
            >
              {explain.isPending ? "Explaining…" : "Explain"}
            </Button>
            {explain.data && (
              <div className="mt-2">
                <Markdown>{explain.data.explanation}</Markdown>
              </div>
            )}
            {explain.isError && (
              <p className="mt-2 text-sm">
                Couldn&apos;t explain:{" "}
                {explain.error instanceof Error ? explain.error.message : "failed"}
              </p>
            )}
          </div>
        )}
      </DialogContent>
    </Dialog>
  )
}
