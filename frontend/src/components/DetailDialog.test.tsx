import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { render, screen, waitFor } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { afterEach, describe, expect, it, vi } from "vitest"
import type { ChartSpec } from "@/lib/api"
import { DetailDialog } from "./DetailDialog"

vi.mock("@/lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api")>()
  return {
    ...actual,
    fetchSeries: vi.fn(async (spec) => ({
      series: [
        {
          metric: spec.metric,
          label: "Steps",
          unit: "steps",
          points: [
            { date: "2026-07-20", value: 10000 },
            { date: "2026-07-21", value: 11000 },
          ],
        },
      ],
    })),
  }
})

function renderDialog(
  overrides: { spec?: ChartSpec; onRangeChange?: () => void; onClose?: () => void } = {},
) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const props = {
    spec: { metric: "steps", range: "30d" } as ChartSpec,
    onRangeChange: vi.fn(),
    onClose: vi.fn(),
    ...overrides,
  }
  render(
    <QueryClientProvider client={client}>
      <DetailDialog open title="Steps" {...props} />
    </QueryClientProvider>,
  )
  return props
}

// CalendarDayButton sets data-day via toLocaleDateString(locale?.code).
// In the jsdom/Node test environment (no explicit locale code) that yields
// "M/D/YYYY" (e.g. "7/7/2026"), not ISO. Build the attribute value the same
// way the component does so the selector stays in sync if the locale changes.
function day(iso: string) {
  const [y, m, d] = iso.split("-").map(Number)
  const localeStr = new Date(y, m - 1, d).toLocaleDateString()
  const el = document.querySelector(`[data-day="${localeStr}"]`)
  if (!el) throw new Error(`no day cell for ${iso} (looked for data-day="${localeStr}")`)
  return el as HTMLElement
}

afterEach(() => vi.clearAllMocks())

describe("DetailDialog", () => {
  it("offers the documented time ranges", async () => {
    renderDialog()
    for (const label of ["7d", "30d", "90d", "1y"]) {
      expect(await screen.findByRole("button", { name: label })).toBeInTheDocument()
    }
  })

  it("reports a preset change to the caller instead of holding it locally", async () => {
    // The URL is the source of truth for drill-down state (STATUS.md), so the
    // dialog must not silently own a range the URL doesn't know about.
    const { onRangeChange } = renderDialog()
    await userEvent.click(await screen.findByRole("button", { name: "90d" }))
    expect(onRangeChange).toHaveBeenCalledWith({ range: "90d" })
  })

  it("requests a custom range once both ends are chosen", async () => {
    const { onRangeChange } = renderDialog({
      spec: { metric: "steps", range: "30d", end: "2026-07-09" } as ChartSpec,
    })
    await userEvent.click(await screen.findByRole("button", { name: /custom/i }))
    await userEvent.click(day("2026-07-07"))
    await userEvent.click(day("2026-07-09"))
    expect(onRangeChange).toHaveBeenCalledWith({
      range: "custom",
      start: "2026-07-07",
      end: "2026-07-09",
    })
  })

  it("does not request anything from half a range", async () => {
    // react-day-picker fires onSelect on the first click with only `from`
    // set. Forwarding that would query a range with no end.
    const { onRangeChange } = renderDialog({
      spec: { metric: "steps", range: "30d", end: "2026-07-09" } as ChartSpec,
    })
    await userEvent.click(await screen.findByRole("button", { name: /custom/i }))
    await userEvent.click(day("2026-07-07"))
    expect(onRangeChange).not.toHaveBeenCalled()
  })

  it("labels the control with the active custom range", async () => {
    renderDialog({ spec: { metric: "steps", range: "custom", start: "2026-07-07", end: "2026-07-09" } })
    expect(await screen.findByRole("button", { name: /Jul 7\s*–\s*Jul 9/ })).toBeInTheDocument()
  })

  it("exposes the same values in a table so data is never chart-only", async () => {
    renderDialog()
    await userEvent.click(await screen.findByRole("tab", { name: /table/i }))
    // Scoped to cells: Recharts leaves a hidden text-measurement span in the
    // body, so a bare getByText would also match the chart's axis labels.
    expect(await screen.findByRole("cell", { name: "10,000" })).toBeInTheDocument()
    expect(screen.getByRole("cell", { name: "2026-07-21" })).toBeInTheDocument()
  })

  it("calls onClose so the caller can clear the URL parameters", async () => {
    const { onClose } = renderDialog()
    await userEvent.keyboard("{Escape}")
    await waitFor(() => expect(onClose).toHaveBeenCalled())
  })
})
