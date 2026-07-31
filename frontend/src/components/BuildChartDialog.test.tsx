import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { render, screen } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { buildChart, type BuildChartResult } from "@/lib/api"
import { BuildChartDialog } from "@/components/BuildChartDialog"

vi.mock("@/lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api")>()
  return { ...actual, buildChart: vi.fn() }
})

const OK_RESULT: BuildChartResult = {
  ok: true,
  title: "Steps trend",
  spec: { metric: "steps", range: "90d", granularity: "week", chart: "bar" },
  series: [
    {
      metric: "steps",
      label: "Steps",
      unit: "steps",
      points: [{ date: "2026-07-01", value: 9000 }],
    },
  ],
  message: null,
}

function renderDialog(onAdd = vi.fn(), onClose = vi.fn()) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(
    <QueryClientProvider client={qc}>
      <BuildChartDialog onClose={onClose} onAdd={onAdd} />
    </QueryClientProvider>,
  )
  return { onAdd, onClose }
}

beforeEach(() => {
  vi.mocked(buildChart).mockResolvedValue(OK_RESULT)
})

afterEach(() => vi.clearAllMocks())

describe("BuildChartDialog", () => {
  it("builds and previews, then adds the chart", async () => {
    const { onAdd } = renderDialog()
    await userEvent.type(
      screen.getByPlaceholderText(/describe the chart/i),
      "steps over 3 months",
    )
    await userEvent.click(screen.getByRole("button", { name: /^build$/i }))
    expect(await screen.findByText("Steps trend")).toBeInTheDocument()
    await userEvent.click(screen.getByRole("button", { name: /add to dashboard/i }))
    expect(onAdd).toHaveBeenCalledWith({ title: "Steps trend", spec: OK_RESULT.spec })
  })

  it("shows the honest failure message with no add button", async () => {
    vi.mocked(buildChart).mockResolvedValue({
      ok: false,
      title: null,
      spec: null,
      series: null,
      message: "I can't chart blood type.",
    })
    renderDialog()
    await userEvent.type(screen.getByPlaceholderText(/describe the chart/i), "blood type")
    await userEvent.click(screen.getByRole("button", { name: /^build$/i }))
    expect(await screen.findByText("I can't chart blood type.")).toBeInTheDocument()
    expect(screen.queryByRole("button", { name: /add to dashboard/i })).toBeNull()
  })

  it("shows the upstream error on 502", async () => {
    const { ApiError } = await import("@/lib/api")
    vi.mocked(buildChart).mockRejectedValue(new ApiError(502, "connection failed"))
    renderDialog()
    await userEvent.type(screen.getByPlaceholderText(/describe the chart/i), "steps")
    await userEvent.click(screen.getByRole("button", { name: /^build$/i }))
    expect(await screen.findByText(/connection failed/)).toBeInTheDocument()
  })

  it("a rebuild replaces the previous preview", async () => {
    renderDialog()
    await userEvent.type(screen.getByPlaceholderText(/describe the chart/i), "steps")
    await userEvent.click(screen.getByRole("button", { name: /^build$/i }))
    await screen.findByText("Steps trend")
    vi.mocked(buildChart).mockResolvedValue({
      ...OK_RESULT,
      title: "Sleep trend",
      spec: { metric: "sleep_hours", range: "30d", chart: "line" },
    })
    await userEvent.clear(screen.getByPlaceholderText(/describe the chart/i))
    await userEvent.type(screen.getByPlaceholderText(/describe the chart/i), "sleep")
    await userEvent.click(screen.getByRole("button", { name: /^build$/i }))
    expect(await screen.findByText("Sleep trend")).toBeInTheDocument()
    expect(screen.queryByText("Steps trend")).toBeNull()
  })
})
