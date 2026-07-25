import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { render, screen, waitFor } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { afterEach, describe, expect, it, vi } from "vitest"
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

function renderDialog(onClose = vi.fn()) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <DetailDialog open title="Steps" spec={{ metric: "steps", range: "30d" }} onClose={onClose} />
    </QueryClientProvider>,
  )
}

afterEach(() => vi.clearAllMocks())

describe("DetailDialog", () => {
  it("offers the documented time ranges", async () => {
    renderDialog()
    for (const label of ["7d", "30d", "90d", "1y"]) {
      expect(await screen.findByRole("button", { name: label })).toBeInTheDocument()
    }
  })

  it("refetches with the new range when the user changes it", async () => {
    const { fetchSeries } = await import("@/lib/api")
    renderDialog()
    await userEvent.click(await screen.findByRole("button", { name: "90d" }))
    await waitFor(() =>
      expect(fetchSeries).toHaveBeenCalledWith(expect.objectContaining({ range: "90d" })),
    )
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
    const onClose = vi.fn()
    renderDialog(onClose)
    await userEvent.keyboard("{Escape}")
    await waitFor(() => expect(onClose).toHaveBeenCalled())
  })
})
