import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { act, render, screen, waitFor, within } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { MemoryRouter } from "react-router"
import { afterEach, describe, expect, it, vi } from "vitest"
import { JournalCard } from "@/components/JournalCard"
import { fetchJournal, fetchJournalImpact, saveJournalEntry } from "@/lib/api"
import { toISODate } from "@/lib/dates"
import { renderPage } from "@/test-render"
import Journal from "./Journal"

vi.mock("@/lib/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api")>()),
  fetchJournal: vi.fn(),
  fetchJournalImpact: vi.fn(),
  saveJournalEntry: vi.fn(async (date: string, changes: object) => ({
    date,
    mood: null,
    note: null,
    tags: [],
    ...changes,
  })),
  fetchCoachSettings: vi.fn(async () => ({ configured: false })),
  syncIfStale: vi.fn(async () => ({ running: false })),
}))

const today = toISODate(new Date())
const yesterday = (() => {
  const d = new Date()
  d.setDate(d.getDate() - 1)
  return toISODate(d)
})()

function serve() {
  vi.mocked(fetchJournal).mockResolvedValue({
    entries: [{ date: yesterday, mood: 2, note: "slept badly", tags: ["alcohol"] }],
    tag_choices: ["alcohol", "nap"],
  })
  vi.mocked(fetchJournalImpact).mockResolvedValue({ min_days: 4, tags: [] })
}

afterEach(() => vi.clearAllMocks())

describe("Journal", () => {
  it("saves mood, tags, and a tag of your own for today", async () => {
    serve()
    renderPage(<Journal />, "/journal")
    await userEvent.click(await screen.findByRole("button", { name: "Good" }))
    await userEvent.click(screen.getByRole("button", { name: "nap" }))
    await userEvent.type(screen.getByLabelText("Your own tag"), "  Choir   Practice{Enter}")
    expect(screen.getByRole("button", { name: "choir practice" })).toHaveAttribute("aria-pressed", "true")
    await userEvent.click(screen.getByRole("button", { name: "Save" }))
    expect(saveJournalEntry).toHaveBeenCalledWith(today, { mood: 4, tags: ["nap", "choir practice"] })
    expect(await screen.findByText("Saved")).toBeInTheDocument()
    // An edit after saving is not saved yet, and the page must not claim it is.
    await userEvent.click(screen.getByRole("button", { name: "nap" }))
    expect(screen.queryByText("Saved")).toBeNull()
  })

  it("starts each day from that day's own entry", async () => {
    serve()
    renderPage(<Journal />, "/journal")
    await userEvent.click(await screen.findByRole("button", { name: "Great" }))
    await userEvent.click(screen.getByRole("button", { name: "Day before" }))
    expect(screen.getByRole("heading", { name: "Yesterday" })).toBeInTheDocument()
    expect(screen.getByLabelText("Note")).toHaveValue("slept badly")
    expect(screen.getByRole("button", { name: "Low" })).toHaveAttribute("aria-pressed", "true")
    expect(screen.getByRole("button", { name: "Great" })).toHaveAttribute("aria-pressed", "false")
  })

  it("sends only what was touched, so the rest of the day survives", async () => {
    serve()
    renderPage(<Journal />, "/journal")
    await userEvent.click(await screen.findByRole("button", { name: "Day before" }))
    await userEvent.click(screen.getByRole("button", { name: "nap" }))
    await userEvent.click(screen.getByRole("button", { name: "Save" }))
    expect(saveJournalEntry).toHaveBeenCalledWith(yesterday, { tags: ["alcohol", "nap"] })
  })

  it("the dashboard card picks up an entry written elsewhere since it was cached", async () => {
    vi.mocked(fetchJournal).mockResolvedValue({
      entries: [{ date: today, mood: 5, note: "ran with Sam", tags: ["nap"] }],
      tag_choices: ["alcohol", "nap"],
    })
    const client = new QueryClient({ defaultOptions: { queries: { staleTime: 60_000 } } })
    client.setQueryData(["journal", 30], { entries: [], tag_choices: ["alcohol", "nap"] })
    render(
      <QueryClientProvider client={client}>
        <MemoryRouter>
          <JournalCard />
        </MemoryRouter>
      </QueryClientProvider>,
    )
    // Tapped while the card still shows the old, empty day.
    await userEvent.click(screen.getByRole("button", { name: "alcohol" }))
    await waitFor(() => expect(screen.getByRole("button", { name: "Great" })).toHaveAttribute("aria-pressed", "true"))
    await userEvent.click(screen.getByRole("button", { name: "Save" }))
    expect(saveJournalEntry).toHaveBeenCalledWith(today, { tags: ["nap", "alcohol"] })
  })

  it("keeps a half-written note when a refresh fails", async () => {
    serve()
    const { client } = renderPage(<Journal />, "/journal")
    await userEvent.type(await screen.findByLabelText("Note"), "half a thought")
    vi.mocked(fetchJournal).mockRejectedValue(new Error("502"))
    await act(() => client.refetchQueries({ queryKey: ["journal"] }))
    expect(client.getQueryState(["journal", 90])?.status).toBe("error")
    expect(screen.getByLabelText("Note")).toHaveValue("half a thought")
  })

  it("cannot open tomorrow", async () => {
    serve()
    renderPage(<Journal />, "/journal")
    expect(await screen.findByRole("button", { name: "Day after" })).toBeDisabled()
  })

  it("shows clear effects and hides the ones that could be chance", async () => {
    serve()
    const effect = { unit: "ms", days_with: 9, days_without: 40, metric: "m" }
    vi.mocked(fetchJournalImpact).mockResolvedValue({
      min_days: 4,
      tags: [
        {
          tag: "alcohol",
          days: 9,
          effects: [
            { ...effect, metric: "a", label: "HRV overnight", with_tag: 45.8, without_tag: 58.3, verdict: "worse" },
            { ...effect, metric: "b", label: "Sleep", with_tag: 7.4, without_tag: 7.5, verdict: "unclear" },
          ],
        },
      ],
    })
    renderPage(<Journal />, "/journal")
    const row = (await screen.findByText("-12.5 ms")).closest("li")!
    expect(within(row).getByText("HRV overnight")).toBeInTheDocument()
    await waitFor(() => expect(screen.queryByText("Sleep")).toBeNull())
  })
})
