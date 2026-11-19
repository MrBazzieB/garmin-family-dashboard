import { useMutation } from "@tanstack/react-query"
import { useState } from "react"
import { MetricChart } from "@/components/MetricChart"
import { Button } from "@/components/ui/button"
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
import { buildChart, type BuildChartResult, type DashboardChart } from "@/lib/api"

// LLM chart building. The model only ever returns a validated spec + series
// preview; nothing is saved until the user clicks "Add to dashboard" (which
// PUTs through the normal dashboards API). ok=false renders the model's own
// honest message — never a guessed chart.
export function BuildChartDialog({
  onClose,
  onAdd,
}: {
  onClose: () => void
  onAdd: (chart: DashboardChart) => void
}) {
  const [prompt, setPrompt] = useState("")
  const [result, setResult] = useState<BuildChartResult | null>(null)

  const build = useMutation({
    mutationFn: buildChart,
    onSuccess: setResult,
  })

  const preview = result?.ok && result.spec && result.series ? result : null

  return (
    <Dialog open onOpenChange={(open) => !open && onClose()}>
      <DialogContent className="sm:max-w-lg">
        <DialogHeader>
          <DialogTitle>Build a chart with AI</DialogTitle>
        </DialogHeader>
        <form
          className="flex gap-2"
          onSubmit={(e) => {
            e.preventDefault()
            if (prompt.trim() && !build.isPending) {
              setResult(null)
              build.mutate(prompt.trim())
            }
          }}
        >
          <textarea
            className="min-h-16 flex-1 rounded-md border border-[var(--color-hairline)] bg-transparent p-2 text-sm"
            value={prompt}
            maxLength={2000}
            placeholder="Describe the chart, e.g. compare my sleep and resting heart rate over 3 months"
            onChange={(e) => setPrompt(e.target.value)}
          />
          <Button type="submit" disabled={build.isPending || !prompt.trim()}>
            Build
          </Button>
        </form>
        {build.isPending && <p className="text-sm opacity-70">Building…</p>}
        {build.error && (
          <p className="text-sm text-[var(--color-danger)]">
            {build.error instanceof Error ? build.error.message : "Request failed"}
          </p>
        )}
        {result && !result.ok && (
          <p className="rounded-lg border border-[var(--color-hairline)] p-3 text-sm">
            {result.message ?? "The model could not build that chart."}
          </p>
        )}
        {preview && (
          <div className="space-y-2">
            <p className="text-sm font-semibold">{preview.title}</p>
            <MetricChart
              series={preview.series ?? []}
              chart={preview.spec?.chart ?? "line"}
              height={200}
              granularity={preview.spec?.granularity}
            />
            <div className="flex justify-end">
              <Button
                onClick={() =>
                  onAdd({
                    title: preview.title ?? preview.spec!.metric,
                    spec: preview.spec!,
                  })
                }
              >
                Add to dashboard
              </Button>
            </div>
          </div>
        )}
      </DialogContent>
    </Dialog>
  )
}
