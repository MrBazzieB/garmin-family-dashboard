import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { render, screen, waitFor, fireEvent } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { MemoryRouter, Route, Routes } from "react-router"
import { afterEach, describe, expect, it, vi } from "vitest"
import { fetchSeries, fetchCoachSettings, explainChart } from "@/lib/api"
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
    fetchCoachSettings: vi.fn(async () => ({
      configured: false, locked: false,
      provider: null,
      api_url: null,
      model: null,
    })),
    explainChart: vi.fn(),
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
      <MemoryRouter>
        <DetailDialog open title="Steps" {...props} />
      </MemoryRouter>
    </QueryClientProvider>,
  )
  return props
}

// react-day-picker's gridcell carries data-day={isoDate}; the button inside
// it is what receives the click. Targeting ISO avoids depending on locale
// formatting, which the shadcn day button uses for its own data-day.
function day(iso: string) {
  const cell = document.querySelector(`[role="gridcell"][data-day="${iso}"]`)
  if (!cell) throw new Error(`no day cell for ${iso}`)
  const button = cell.querySelector("button") ?? cell
  return button as HTMLElement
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
    // set. Forwarding that would query a range with no end — the guard at
    // DetailDialog.tsx:74 checks both `from` and `to` before committing.
    const { onRangeChange } = renderDialog({
      spec: { metric: "steps", range: "30d", end: "2026-07-09" } as ChartSpec,
    })
    await userEvent.click(await screen.findByRole("button", { name: /custom/i }))
    await userEvent.click(day("2026-07-07"))
    expect(onRangeChange).not.toHaveBeenCalled()
    // Nothing was committed: popover stays open and trigger still reads "Custom"
    // (not a formatted range label). Dropping the !next?.to guard causes
    // toISODate(undefined) to throw, crashing the handler without a named
    // assertion ever failing — these two checks make the contract explicit.
    expect(screen.getByRole("button", { name: /^Custom$/i })).toBeInTheDocument()
    expect(document.querySelector("[data-state='open']")).not.toBeNull()
  })

  it("ignores a same-day click so a range always spans real days", async () => {
    // min={1} makes the first click report to: undefined. Without it,
    // react-day-picker reports from === to and a half-finished selection
    // would commit as a one-day chart.
    const { onRangeChange } = renderDialog({
      spec: { metric: "steps", range: "30d", end: "2026-07-09" } as ChartSpec,
    })
    await userEvent.click(await screen.findByRole("button", { name: /custom/i }))
    await userEvent.click(day("2026-07-07"))
    await userEvent.click(day("2026-07-07"))
    expect(onRangeChange).not.toHaveBeenCalled()
  })

  it("never shows a month that is entirely in the future", async () => {
    // With numberOfMonths={2} and no endMonth, the calendar anchors on the
    // current month and pairs it with the NEXT one — every day of which is
    // future-dated and therefore disabled, so half the popover is dead space.
    // endMonth caps paging at today, shifting the pair to [previous, current].
    // Only Date is faked; real timers keep userEvent working.
    vi.useFakeTimers({ toFake: ["Date"] })
    vi.setSystemTime(new Date(2026, 6, 26))
    try {
      renderDialog()
      await userEvent.click(await screen.findByRole("button", { name: /custom/i }))
      const months = [...document.querySelectorAll("[role=grid]")]
      expect(months).toHaveLength(2)
      for (const month of months) {
        // :not([data-outside]) matters — a grid for an all-future month still
        // renders the previous month's trailing days as enabled outside cells,
        // so counting every enabled button would never reach zero.
        expect(
          month.querySelectorAll("[role=gridcell]:not([data-outside]) button:not([disabled])")
            .length,
        ).toBeGreaterThan(0)
      }
    } finally {
      vi.useRealTimers()
    }
  })

  it("disables future days so a user cannot pick a range with no data", async () => {
    // disabled={{ after: today }} on the Calendar prevents silent empty charts:
    // a future range passes readRange and chart_spec.py validation and returns
    // zero points with no error. Only today must be enabled; tomorrow must not.
    // System time mid-month keeps both days in the same rendered grid.
    vi.useFakeTimers({ toFake: ["Date"] })
    vi.setSystemTime(new Date(2026, 6, 15))
    try {
      renderDialog()
      await userEvent.click(await screen.findByRole("button", { name: /custom/i }))
      expect(day("2026-07-15")).not.toBeDisabled()
      expect(day("2026-07-16")).toBeDisabled()
    } finally {
      vi.useRealTimers()
    }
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

  it("hides Explain when coach is not configured", async () => {
    // configured:false → no button. Coach settings gate keeps the button hidden
    // so users without a coach config don't see a button that would fail.
    vi.mocked(fetchCoachSettings).mockResolvedValue({
      configured: false, locked: false,
      provider: null,
      api_url: null,
      model: null,
    })
    renderDialog()
    // Wait for the dialog to finish loading (series fetched)
    await screen.findByRole("button", { name: "7d" })
    expect(screen.queryByRole("button", { name: /explain/i })).not.toBeInTheDocument()
  })

  it("explains the current chart on demand", async () => {
    // Click → explainChart called with the dialog's spec; explanation text appears.
    vi.mocked(fetchCoachSettings).mockResolvedValue({
      configured: true, locked: false,
      provider: "anthropic",
      api_url: null,
      model: "claude-3-haiku-20240307",
    })
    vi.mocked(explainChart).mockResolvedValue({
      explanation: "Your steps trend looks healthy.",
    })
    const spec: ChartSpec = { metric: "steps", range: "30d" }
    renderDialog({ spec })
    const explainBtn = await screen.findByRole("button", { name: /^explain$/i })
    await userEvent.click(explainBtn)
    expect(explainChart).toHaveBeenCalledWith(spec)
    expect(await screen.findByText("Your steps trend looks healthy.")).toBeInTheDocument()
  })

  it("renders explanation Markdown — **trend** becomes a strong element", async () => {
    // The explanation is rendered via the Markdown component; bold markers must
    // produce <strong> elements, not literal asterisks.
    vi.mocked(fetchCoachSettings).mockResolvedValue({
      configured: true, locked: false,
      provider: "anthropic",
      api_url: null,
      model: "claude-3-haiku-20240307",
    })
    vi.mocked(explainChart).mockResolvedValue({
      explanation: "Your **trend** is improving.",
    })
    renderDialog()
    const explainBtn = await screen.findByRole("button", { name: /^explain$/i })
    await userEvent.click(explainBtn)
    const strong = await screen.findByText("trend", { selector: "strong" })
    expect(strong).toBeInTheDocument()
  })

  it("shows an honest error when explain fails", async () => {
    // On rejection the dialog shows "Couldn't explain: <message>" rather than
    // silently hiding the failure — the user must know the explanation isn't available.
    vi.mocked(fetchCoachSettings).mockResolvedValue({
      configured: true, locked: false,
      provider: "anthropic",
      api_url: null,
      model: "claude-3-haiku-20240307",
    })
    vi.mocked(explainChart).mockRejectedValue(new Error("LLM unavailable"))
    renderDialog()
    const explainBtn = await screen.findByRole("button", { name: /^explain$/i })
    await userEvent.click(explainBtn)
    expect(await screen.findByText(/couldn't explain:/i)).toBeInTheDocument()
    expect(await screen.findByText(/LLM unavailable/i)).toBeInTheDocument()
  })
})

// DetailDialog chart click → navigate tests.
// Uses chart="bar" so bar clicks fire synchronously via fireEvent (activeDot
// clicks require hover state and are unreliable in jsdom).
// Each test renders inside a MemoryRouter with a /day/:date probe route so we
// can assert whether navigation actually happened.

function renderDialogWithRouter(spec: ChartSpec) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const { container } = render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={["/"]}>
        <Routes>
          <Route
            path="/"
            element={
              <DetailDialog
                open
                title="Steps"
                spec={spec}
                onRangeChange={vi.fn()}
                onClose={vi.fn()}
              />
            }
          />
          <Route path="/day/:date" element={<p>day page</p>} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
  return container
}

// Waits for the skeleton placeholder to disappear, meaning the chart has loaded.
async function waitForChart() {
  await waitFor(() => {
    if (document.querySelector("[data-slot='skeleton']")) throw new Error("still loading")
  })
}

describe("DetailDialog chart click → navigation guard", () => {
  it("navigates to /day/:date when a day-granularity bar is clicked", async () => {
    vi.mocked(fetchSeries).mockResolvedValueOnce({
      series: [
        {
          metric: "steps",
          label: "Steps",
          unit: "steps",
          points: [{ date: "2026-07-29", value: 8000 }],
        },
      ],
    })
    renderDialogWithRouter({ metric: "steps", range: "7d", chart: "bar" })
    await waitForChart()
    const barEls = document.querySelectorAll(".recharts-bar-rectangle")
    expect(barEls.length).toBeGreaterThan(0)
    fireEvent.click(barEls[0] as HTMLElement)
    expect(await screen.findByText("day page")).toBeInTheDocument()
  })

  it("does NOT navigate when a week-bucket bar is clicked", async () => {
    // Weekly points are keyed by their Monday, a valid ISO date, so only the
    // granularity check keeps this click from opening /day/2026-07-13.
    vi.mocked(fetchSeries).mockResolvedValueOnce({
      series: [
        {
          metric: "steps",
          label: "Steps",
          unit: "steps",
          points: [
            { date: "2026-07-13", value: 9000 },
            { date: "2026-07-20", value: 5000 },
          ],
        },
      ],
    })
    renderDialogWithRouter({
      metric: "steps",
      range: "30d",
      granularity: "week",
      chart: "bar",
    })
    await waitForChart()
    const barEls = document.querySelectorAll(".recharts-bar-rectangle")
    expect(barEls.length).toBeGreaterThan(0)
    fireEvent.click(barEls[0] as HTMLElement)
    // Guard blocks navigation — dialog stays, day probe page must NOT render.
    expect(screen.queryByText("day page")).not.toBeInTheDocument()
    expect(screen.getByText("Steps")).toBeInTheDocument()
  })

  it("labels weekly rows in the table by the week they start", async () => {
    vi.mocked(fetchSeries).mockResolvedValueOnce({
      series: [
        {
          metric: "steps",
          label: "Steps",
          unit: "steps",
          points: [{ date: "2020-12-28", value: 9000 }],
        },
      ],
    })
    renderDialogWithRouter({ metric: "steps", range: "30d", granularity: "week", chart: "bar" })
    await waitForChart()
    await userEvent.click(screen.getByRole("tab", { name: "Table" }))
    expect(await screen.findByRole("cell", { name: "Week of 28 Dec" })).toBeInTheDocument()
  })
})
