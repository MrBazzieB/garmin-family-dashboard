import { useState } from "react"
import { ChartForm } from "@/components/ChartForm"
import { Button } from "@/components/ui/button"
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
import type { ChartSpec } from "@/lib/api"

// Presented inside edit mode: shows builtin cards that are currently hidden
// (i.e. not in draft) as plain buttons, plus a "Add a metric chart…" entry
// that opens the ChartForm to build a custom card.
export function AddCardPanel({
  hidden,
  onAddBuiltin,
  onAddCustom,
  onClose,
}: {
  hidden: { id: string; name: string }[]
  onAddBuiltin: (id: string) => void
  onAddCustom: (chart: { title: string; spec: ChartSpec }) => void
  onClose: () => void
}) {
  const [chartFormOpen, setChartFormOpen] = useState(false)

  return (
    <>
      <Dialog open onOpenChange={(open) => !open && onClose()}>
        <DialogContent className="sm:max-w-md">
          <DialogHeader>
            <DialogTitle>Add a card</DialogTitle>
          </DialogHeader>
          <div className="space-y-2">
            {hidden.map((card) => (
              <Button
                key={card.id}
                variant="ghost"
                className="w-full justify-start"
                onClick={() => {
                  onAddBuiltin(card.id)
                  onClose()
                }}
              >
                {card.name}
              </Button>
            ))}
            <Button
              variant="outline"
              className="w-full justify-start"
              onClick={() => setChartFormOpen(true)}
            >
              Add a metric chart…
            </Button>
          </div>
        </DialogContent>
      </Dialog>

      <Dialog open={chartFormOpen} onOpenChange={(open) => !open && setChartFormOpen(false)}>
        <DialogContent className="sm:max-w-lg">
          <DialogHeader>
            <DialogTitle>Add a metric chart</DialogTitle>
          </DialogHeader>
          <ChartForm
            onSubmit={(chart) => {
              onAddCustom(chart)
              setChartFormOpen(false)
              onClose()
            }}
            onCancel={() => setChartFormOpen(false)}
          />
        </DialogContent>
      </Dialog>
    </>
  )
}
