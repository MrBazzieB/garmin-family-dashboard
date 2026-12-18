import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { act, render, screen, waitFor } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { MemoryRouter } from "react-router"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { fetchCoachSettings, sendCoachChat } from "@/lib/api"
import { CoachPopup } from "@/components/CoachPopup"
import { useDrillDown } from "@/lib/drillDown"
import { installRecognition, installSpeechSynthesis, uninstallSpeech } from "@/test-speech"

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

// Stands in for a dashboard page: owns a drill-down without rendering its dialog.
function CustomCardPage() {
  useDrillDown([{ key: "custom-0", title: "My weight", spec: { metric: "weight_kg", range: "90d" } }])
  return null
}

function renderPopup(initialPath = "/activity/123", page: React.ReactNode = null) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return { qc, ...render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={[initialPath]}>
        {page}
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
    configured: true, locked: false,
  })
})

afterEach(() => {
  vi.clearAllMocks()
  vi.restoreAllMocks()
  uninstallSpeech()
})

describe("CoachPopup", () => {
  it("opens on the latest message", async () => {
    const scrolledTo: Element[] = []
    vi.spyOn(Element.prototype, "scrollIntoView").mockImplementation(function (this: Element) {
      scrolledTo.push(this)
    })
    renderPopup()
    await userEvent.click(await screen.findByRole("button", { name: /coach/i }))
    const last = await screen.findByText("hello")
    expect(scrolledTo).not.toHaveLength(0)
    const scrolled = scrolledTo.at(-1)
    expect(!!scrolled && !!(last.compareDocumentPosition(scrolled) & Node.DOCUMENT_POSITION_FOLLOWING)).toBe(true)
  })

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

  it("describes an open custom chart by its title", async () => {
    renderPopup("/?detail=custom-0&range=7d", <CustomCardPage />)
    await userEvent.click(await screen.findByRole("button", { name: /coach/i }))
    await userEvent.type(await screen.findByPlaceholderText(/ask about this page/i), "why?")
    await userEvent.keyboard("{Enter}")
    await waitFor(() =>
      expect(sendCoachChat).toHaveBeenCalledWith(
        "why?",
        'Viewing the "My weight" chart (weight_kg, range 7d)',
      ),
    )
  })

  it("renders nothing when unconfigured", async () => {
    vi.mocked(fetchCoachSettings).mockResolvedValue({
      provider: null,
      api_url: null,
      model: null,
      configured: false, locked: false,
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

  it("reads a reply aloud and stops when the popup closes", async () => {
    const synthesis = installSpeechSynthesis()
    renderPopup()
    await userEvent.click(await screen.findByRole("button", { name: /coach/i }))
    await userEvent.click(await screen.findByRole("button", { name: "Read aloud" }))
    expect(synthesis.spoken).toEqual(["hello"])

    const cancelsBefore = synthesis.cancels
    await userEvent.click(screen.getByRole("button", { name: "✕" }))
    expect(synthesis.cancels).toBeGreaterThan(cancelsBefore)
  })

  it("dictates into the input", async () => {
    const { instances } = installRecognition()
    renderPopup()
    await userEvent.click(await screen.findByRole("button", { name: /coach/i }))
    await userEvent.click(await screen.findByRole("button", { name: "Start dictation" }))
    act(() => instances[0].say("why so high"))
    expect(screen.getByPlaceholderText("Listening…")).toHaveValue("why so high")
  })

  it("reads the reply to a dictated message aloud", async () => {
    vi.mocked(sendCoachChat).mockResolvedValue({ reply: "pong", proposed_goal_id: null, proposed_plan_id: null, remembered: 0 })
    const synthesis = installSpeechSynthesis()
    const { instances } = installRecognition()
    renderPopup()
    await userEvent.click(await screen.findByRole("button", { name: /coach/i }))
    await userEvent.click(await screen.findByRole("button", { name: "Start dictation" }))
    act(() => instances[0].say("why so high"))
    await userEvent.click(screen.getByRole("button", { name: /send/i }))
    await waitFor(() => expect(synthesis.spoken).toEqual(["", "pong"]))
  })
})
