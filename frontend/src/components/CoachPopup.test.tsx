import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { render, screen, waitFor } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { MemoryRouter } from "react-router"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { fetchCoachSettings, sendCoachChat } from "@/lib/api"
import { CoachPopup } from "@/components/CoachPopup"

vi.mock("@/lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api")>()
  return {
    ...actual,
    fetchCoachSettings: vi.fn(),
    fetchCoachChat: vi.fn(async () => ({
      messages: [
        { role: "user", content: "hi", created_at: "2026-07-31T10:00:00Z" },
        { role: "assistant", content: "hello", created_at: "2026-07-31T10:00:01Z" },
      ],
    })),
    sendCoachChat: vi.fn(async () => ({ reply: "pong", proposed_goal_id: null, remembered: 0 })),
  }
})

function renderPopup(initialPath = "/activity/123") {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return { qc, ...render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={[initialPath]}>
        <CoachPopup />
      </MemoryRouter>
    </QueryClientProvider>,
  ) }
}

beforeEach(() => {
  vi.mocked(fetchCoachSettings).mockResolvedValue({
    provider: "local",
    api_url: "http://x/v1",
    model: "m",
    configured: true,
  })
})

afterEach(() => vi.clearAllMocks())

describe("CoachPopup", () => {
  it("opens from the floating button and shows shared history", async () => {
    renderPopup()
    await userEvent.click(await screen.findByRole("button", { name: /coach/i }))
    expect(await screen.findByText("hello")).toBeInTheDocument()
  })

  it("sends the page context with the message", async () => {
    renderPopup("/activity/123")
    await userEvent.click(await screen.findByRole("button", { name: /coach/i }))
    await userEvent.type(
      await screen.findByPlaceholderText(/ask about this page/i),
      "why so high?",
    )
    await userEvent.keyboard("{Enter}")
    await waitFor(() =>
      expect(sendCoachChat).toHaveBeenCalledWith("why so high?", "Viewing activity 123"),
    )
  })

  it("renders nothing when unconfigured", async () => {
    vi.mocked(fetchCoachSettings).mockResolvedValue({
      provider: null,
      api_url: null,
      model: null,
      configured: false,
    })
    renderPopup()
    await waitFor(() => expect(fetchCoachSettings).toHaveBeenCalled())
    expect(screen.queryByRole("button", { name: /coach/i })).toBeNull()
  })

  it("renders nothing on the coach page itself", async () => {
    renderPopup("/coach")
    await waitFor(() => expect(fetchCoachSettings).toHaveBeenCalled())
    expect(screen.queryByRole("button", { name: /coach/i })).toBeNull()
  })

  it("invalidates ['plans'] and ['plan'] when a plan is proposed", async () => {
    vi.mocked(sendCoachChat).mockResolvedValue({
      reply: "plan ready",
      proposed_goal_id: null,
      proposed_plan_id: 5,
      remembered: 0,
    })
    const { qc } = renderPopup()
    const invalidate = vi.spyOn(qc, "invalidateQueries")
    await userEvent.click(await screen.findByRole("button", { name: /coach/i }))
    await userEvent.type(
      await screen.findByPlaceholderText(/ask about this page/i),
      "make me a plan",
    )
    await userEvent.keyboard("{Enter}")
    await waitFor(() => expect(sendCoachChat).toHaveBeenCalled())
    // Both ["plans"] (list) and ["plan"] (prefix-matching ["plan", id]) must be invalidated.
    await waitFor(() => {
      const keys = invalidate.mock.calls.map((c) => (c[0] as { queryKey?: unknown[] }).queryKey)
      expect(keys).toContainEqual(["plans"])
      expect(keys).toContainEqual(["plan"])
    })
  })

  it("invalidates the profile query when the coach remembered something", async () => {
    // The popup is compact — it only invalidates so /profile refetches fresh
    // on next visit, it doesn't show a memory notice like the full Coach page.
    vi.mocked(sendCoachChat).mockResolvedValue({
      reply: "noted",
      proposed_goal_id: null,
      proposed_plan_id: null,
      remembered: 1,
    })
    const { qc } = renderPopup("/activity/123")
    const spy = vi.spyOn(qc, "invalidateQueries")
    await userEvent.click(await screen.findByRole("button", { name: /coach/i }))
    await userEvent.type(await screen.findByPlaceholderText(/ask about this page/i), "knee sore")
    await userEvent.keyboard("{Enter}")
    await waitFor(() => expect(spy).toHaveBeenCalledWith({ queryKey: ["profile"] }))
  })
})
