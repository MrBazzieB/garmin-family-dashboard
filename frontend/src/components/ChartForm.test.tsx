import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { render, screen } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { describe, expect, it, vi } from "vitest"
import { type DashboardChart } from "@/lib/api"
import { ChartForm } from "@/components/ChartForm"

vi.mock("@/lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api")>()
  return {
    ...actual,
    fetchCatalog: vi.fn(async () => ({
      metrics: [
        { name: "steps", label: "Steps", unit: "steps", table: "daily_summary" },
        { name: "sleep_hours", label: "Sleep", unit: "h", table: "sleep" },
      ],
    })),
  }
})

function renderForm(
  onSubmit: (chart: DashboardChart) => void,
  initial?: DashboardChart,
) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={qc}>
      <ChartForm initial={initial} onSubmit={onSubmit} onCancel={() => {}} />
    </QueryClientProvider>,
  )
}

describe("ChartForm", () => {
  it("submits a default spec", async () => {
    const onSubmit = vi.fn<(chart: DashboardChart) => void>()
    renderForm(onSubmit)
    await screen.findByLabelText(/metric/i)
    await userEvent.click(screen.getByRole("button", { name: /save/i }))
    expect(onSubmit).toHaveBeenCalledOnce()
    const chart = onSubmit.mock.calls[0][0]
    expect(chart.spec.range).toBe("30d")
  })

  it("preserves custom range start/end when editing an AI-built chart", async () => {
    const onSubmit = vi.fn<(chart: DashboardChart) => void>()
    const initial: DashboardChart = {
      title: "Custom run",
      spec: {
        metric: "steps",
        range: "custom",
        start: "2026-01-01",
        end: "2026-03-31",
        chart: "bar",
        granularity: "day",
      },
    }
    renderForm(onSubmit, initial)
    await screen.findByLabelText(/metric/i)
    // Range select should show "custom (kept)"
    expect(screen.getByRole("option", { name: /custom \(kept\)/i })).toBeInTheDocument()
    // Submit without changing anything
    await userEvent.click(screen.getByRole("button", { name: /save/i }))
    expect(onSubmit).toHaveBeenCalledOnce()
    const chart = onSubmit.mock.calls[0][0]
    expect(chart.spec.range).toBe("custom")
    expect(chart.spec.start).toBe("2026-01-01")
    expect(chart.spec.end).toBe("2026-03-31")
  })

  it("drops start/end when user switches custom to a preset", async () => {
    const onSubmit = vi.fn<(chart: DashboardChart) => void>()
    const initial: DashboardChart = {
      title: "Custom run",
      spec: {
        metric: "steps",
        range: "custom",
        start: "2026-01-01",
        end: "2026-03-31",
        chart: "bar",
        granularity: "day",
      },
    }
    renderForm(onSubmit, initial)
    await screen.findByLabelText(/range/i)
    await userEvent.selectOptions(screen.getByLabelText(/range/i), "30d")
    await userEvent.click(screen.getByRole("button", { name: /save/i }))
    expect(onSubmit).toHaveBeenCalledOnce()
    const chart = onSubmit.mock.calls[0][0]
    expect(chart.spec.range).toBe("30d")
    expect(chart.spec.start).toBeUndefined()
    expect(chart.spec.end).toBeUndefined()
  })
})
