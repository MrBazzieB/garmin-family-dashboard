import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { render, screen, waitFor } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { MemoryRouter } from "react-router"
import { afterEach, describe, expect, it, vi } from "vitest"
import type { User } from "@/lib/api"
import Dashboard from "./Dashboard"

const fetchSeries = vi.fn(async () => ({
  series: [{ metric: "steps", label: "Steps", unit: "steps", points: [] }],
}))

vi.mock("@/lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api")>()
  return {
    ...actual,
    fetchSeries: (...args: unknown[]) => fetchSeries(...(args as [])),
    fetchSummary: vi.fn(async () => ({ date: "2026-07-25", steps: 1000 })),
    fetchActivities: vi.fn(async () => ({ activities: [] })),
  }
})

const USER = { id: 1, username: "alice", garmin_linked: true } as User

function renderDashboard(url: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[url]}>
        <Dashboard user={USER} />
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

function lastSpec() {
  // mock.calls is typed as [][] (no params inferred), cast before indexing
  const calls = fetchSeries.mock.calls as unknown[][]
  return calls.at(-1)?.[0] as Record<string, unknown>
}

afterEach(() => vi.clearAllMocks())

describe("Dashboard drill-down URL state", () => {
  it("executes a custom range taken from the URL", async () => {
    // Shareable and reload-safe is the whole point of putting it in the URL.
    renderDashboard("/?detail=steps&range=custom&start=2026-07-01&end=2026-07-09")
    await waitFor(() =>
      expect(lastSpec()).toMatchObject({
        metric: "steps",
        range: "custom",
        start: "2026-07-01",
        end: "2026-07-09",
      }),
    )
  })

  it("drops custom bounds when the user picks a preset", async () => {
    // A stale start/end left beside range=7d would be sent to the API and
    // silently widen the window.
    renderDashboard("/?detail=steps&range=custom&start=2026-07-01&end=2026-07-09")
    await userEvent.click(await screen.findByRole("button", { name: "7d" }))
    await waitFor(() => expect(lastSpec()).toMatchObject({ range: "7d" }))
    expect(lastSpec().start).toBeUndefined()
    expect(lastSpec().end).toBeUndefined()
  })

  it("falls back to the card default when custom bounds are missing or malformed", async () => {
    // A truncated or hand-edited shared link must not 422 the dashboard.
    renderDashboard("/?detail=steps&range=custom&start=banana")
    await waitFor(() => expect(lastSpec()).toMatchObject({ range: "30d" }))
    expect(lastSpec().start).toBeUndefined()
  })

  it("ignores an unknown range value", async () => {
    renderDashboard("/?detail=steps&range=banana")
    await waitFor(() => expect(lastSpec()).toMatchObject({ range: "30d" }))
  })

  it("refetches when a preset is chosen inside the dialog", async () => {
    // STATUS.md documents the URL as the source of truth; before this change
    // the dialog held range locally and the URL never moved.
    renderDashboard("/?detail=steps&range=30d")
    await waitFor(() => expect(fetchSeries).toHaveBeenCalled())
    await userEvent.click(await screen.findByRole("button", { name: "90d" }))
    await waitFor(() => expect(lastSpec()).toMatchObject({ range: "90d" }))
  })
})
