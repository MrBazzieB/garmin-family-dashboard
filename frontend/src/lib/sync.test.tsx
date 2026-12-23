import { QueryClientProvider } from "@tanstack/react-query"
import { act, render, screen, waitFor } from "@testing-library/react"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { SyncControl, FirstSyncNotice } from "@/components/SyncControl"
import { fetchSyncStatus, runSync, syncIfStale, type SyncStatus } from "@/lib/api"
import { SyncWatcher } from "@/lib/sync"
import { renderPage } from "@/test-render"

const idle: SyncStatus = {
  running: false,
  stage: null,
  done: 0,
  total: 0,
  last_sync_at: "2026-12-23 05:00:00",
  last_sync_error: null,
}
const running: SyncStatus = { ...idle, running: true, stage: "days", done: 34, total: 365 }

vi.mock("@/lib/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api")>()),
  syncIfStale: vi.fn(),
  fetchSyncStatus: vi.fn(),
  runSync: vi.fn(),
}))

beforeEach(() => vi.useFakeTimers({ shouldAdvanceTime: true }))
afterEach(() => {
  vi.useRealTimers()
  vi.clearAllMocks()
})

describe("sync", () => {
  it("polls while a sync runs, then reloads the page's data once it ends", async () => {
    vi.mocked(syncIfStale).mockResolvedValue(running)
    vi.mocked(fetchSyncStatus).mockResolvedValueOnce(running).mockResolvedValue(idle)
    const { client } = renderPage(
      <>
        <SyncWatcher />
        <SyncControl />
      </>,
    )
    client.setQueryData(["summary"], { steps: 1 })
    expect(await screen.findByText("Daily data, 34 of 365")).toBeInTheDocument()
    expect(screen.getByRole("button", { name: "Syncing…" })).toBeDisabled()
    expect(client.getQueryState(["summary"])?.isInvalidated).toBe(false)

    await act(() => vi.advanceTimersByTimeAsync(4500))

    await waitFor(() => expect(screen.getByRole("button", { name: "Sync now" })).toBeEnabled())
    expect(client.getQueryState(["summary"])?.isInvalidated).toBe(true)
    // Polling asks for the status; only opening the app may start a sync.
    expect(syncIfStale).toHaveBeenCalledTimes(1)
    const polls = vi.mocked(fetchSyncStatus).mock.calls.length
    await act(() => vi.advanceTimersByTimeAsync(10_000))
    expect(fetchSyncStatus).toHaveBeenCalledTimes(polls)
  })

  it("still notices the end of a sync after signing in cleared the cache", async () => {
    vi.mocked(syncIfStale).mockResolvedValue(running)
    vi.mocked(fetchSyncStatus).mockResolvedValue(idle)
    const { client } = renderPage(<SyncWatcher />)
    client.clear()
    render(
      <QueryClientProvider client={client}>
        <SyncControl />
      </QueryClientProvider>,
    )
    client.setQueryData(["summary"], { steps: 1 })
    await screen.findByText("Daily data, 34 of 365")
    await act(() => vi.advanceTimersByTimeAsync(2500))
    await screen.findByRole("button", { name: "Sync now" })
    await waitFor(() => expect(client.getQueryState(["summary"])?.isInvalidated).toBe(true))
  })

  it("starts a sync by hand", async () => {
    vi.mocked(syncIfStale).mockResolvedValue(idle)
    vi.mocked(runSync).mockResolvedValue(running)
    vi.mocked(fetchSyncStatus).mockResolvedValue(running)
    renderPage(<SyncControl />)
    const button = await screen.findByRole("button", { name: "Sync now" })
    await screen.findByText(/^Updated/)
    act(() => button.click())
    expect(await screen.findByText("Daily data, 34 of 365")).toBeInTheDocument()
  })

  it("explains the long first sync, and only that one", async () => {
    vi.mocked(syncIfStale).mockResolvedValue({ ...running, last_sync_at: null })
    vi.mocked(fetchSyncStatus).mockResolvedValue({ ...running, last_sync_at: null })
    const first = renderPage(<FirstSyncNotice />)
    expect(await screen.findByText("Pulling your Garmin history")).toBeInTheDocument()
    first.unmount()

    vi.mocked(syncIfStale).mockResolvedValue(running)
    renderPage(<FirstSyncNotice />)
    await act(() => vi.advanceTimersByTimeAsync(100))
    expect(screen.queryByText("Pulling your Garmin history")).toBeNull()
  })
})
