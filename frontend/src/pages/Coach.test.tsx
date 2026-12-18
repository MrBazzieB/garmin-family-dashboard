import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { act, render, screen, waitFor } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { MemoryRouter } from "react-router"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import {
  ApiError,
  clearCoachChat,
  fetchCoachChat,
  fetchCoachSettings,
  fetchProfile,
  sendCoachChat,
} from "@/lib/api"
import { ThemeProvider } from "@/lib/theme"
import Coach from "@/pages/Coach"
import { installSpeechSynthesis, uninstallSpeech } from "@/test-speech"

vi.mock("@/lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api")>()
  return {
    ...actual,
    fetchCoachSettings: vi.fn(async () => ({
      provider: "anthropic",
      api_url: "https://api.anthropic.com",
      model: "claude-opus-5",
      configured: true, locked: false,
    })),
    fetchCoachChat: vi.fn(async () => ({
      messages: [
        { role: "user", content: "q", created_at: "2026-07-31T10:00:00Z" },
        { role: "assistant", content: "a", created_at: "2026-07-31T10:00:01Z" },
      ],
    })),
    sendCoachChat: vi.fn(async () => ({ reply: "pong", proposed_goal_id: null, proposed_plan_id: null, remembered: 0 })),
    clearCoachChat: vi.fn(async () => ({ ok: true })),
    fetchProfile: vi.fn(async () => ({
      ai_text: "## T",
      ai_generated_at: "2026-09-03 08:00:00",
      ai_model: "local/m",
      user_notes: null,
      memories: [],
      has_data: true,      generating: false,      generate_error: null,
    })),
    runSync: vi.fn(async () => ({ days: 0, activities: 0, error: null })),
    logout: vi.fn(async () => ({ ok: true })),
  }
})

function renderPage() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={qc}>
      <ThemeProvider>
        <MemoryRouter>
          <Coach />
        </MemoryRouter>
      </ThemeProvider>
    </QueryClientProvider>,
  )
}

beforeEach(() => {
  vi.mocked(fetchCoachSettings).mockResolvedValue({
    provider: "anthropic",
    api_url: "https://api.anthropic.com",
    model: "claude-opus-5",
    configured: true, locked: false,
  })
  vi.mocked(fetchCoachChat).mockResolvedValue({
    messages: [
      { role: "user", content: "q", created_at: "2026-07-31T10:00:00Z" },
      { role: "assistant", content: "a", created_at: "2026-07-31T10:00:01Z" },
    ],
  })
  vi.mocked(sendCoachChat).mockResolvedValue({ reply: "pong", proposed_goal_id: null, proposed_plan_id: null, remembered: 0 })
  vi.mocked(clearCoachChat).mockResolvedValue({ ok: true })
  vi.mocked(fetchProfile).mockResolvedValue({
    ai_text: "## T",
    ai_generated_at: "2026-09-03 08:00:00",
    ai_model: "local/m",
    user_notes: null,
    memories: [],
    has_data: true,    generating: false,    generate_error: null,
  })
})

afterEach(() => vi.clearAllMocks())

describe("Coach", () => {
  it("renders history oldest first", async () => {
    renderPage()
    // Both bubbles must be visible with user message before assistant reply.
    // compareDocumentPosition DOCUMENT_POSITION_FOLLOWING (4) means a follows q.
    const q = await screen.findByText("q")
    const a = await screen.findByText("a")
    expect(q).toBeInTheDocument()
    expect(a).toBeInTheDocument()
    expect(q.compareDocumentPosition(a) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
  })

  it("sends a message and renders the reply", async () => {
    vi.mocked(sendCoachChat).mockResolvedValue({ reply: "pong", proposed_goal_id: null, proposed_plan_id: null, remembered: 0 })
    // After the send succeeds the query is invalidated; simulate the refetch returning
    // the full updated history so the reply comes from the server, not extra state.
    vi.mocked(fetchCoachChat)
      .mockResolvedValueOnce({
        messages: [
          { role: "user", content: "q", created_at: "2026-07-31T10:00:00Z" },
          { role: "assistant", content: "a", created_at: "2026-07-31T10:00:01Z" },
        ],
      })
      .mockResolvedValueOnce({
        messages: [
          { role: "user", content: "q", created_at: "2026-07-31T10:00:00Z" },
          { role: "assistant", content: "a", created_at: "2026-07-31T10:00:01Z" },
          { role: "user", content: "ping", created_at: "2026-07-31T10:01:00Z" },
          { role: "assistant", content: "pong", created_at: "2026-07-31T10:01:01Z" },
        ],
      })
    renderPage()
    await screen.findByText("q") // wait for history to load
    await userEvent.type(screen.getByPlaceholderText(/ask your coach/i), "ping")
    await userEvent.click(screen.getByRole("button", { name: /send/i }))
    await waitFor(() => expect(screen.getByText("pong")).toBeInTheDocument())
    expect(vi.mocked(sendCoachChat).mock.calls[0][0]).toBe("ping")
  })

  it("does not duplicate bubbles after history refetch", async () => {
    vi.mocked(sendCoachChat).mockResolvedValue({ reply: "pong", proposed_goal_id: null, proposed_plan_id: null, remembered: 0 })
    // The refetched history contains the same messages that were briefly in extra;
    // each message must appear exactly once — no duplicates.
    vi.mocked(fetchCoachChat)
      .mockResolvedValueOnce({
        messages: [
          { role: "user", content: "q", created_at: "2026-07-31T10:00:00Z" },
          { role: "assistant", content: "a", created_at: "2026-07-31T10:00:01Z" },
        ],
      })
      .mockResolvedValueOnce({
        messages: [
          { role: "user", content: "q", created_at: "2026-07-31T10:00:00Z" },
          { role: "assistant", content: "a", created_at: "2026-07-31T10:00:01Z" },
          { role: "user", content: "ping", created_at: "2026-07-31T10:01:00Z" },
          { role: "assistant", content: "pong", created_at: "2026-07-31T10:01:01Z" },
        ],
      })
    renderPage()
    await screen.findByText("q")
    await userEvent.type(screen.getByPlaceholderText(/ask your coach/i), "ping")
    await userEvent.click(screen.getByRole("button", { name: /send/i }))
    // Wait for the reply to appear, then confirm nothing is duplicated.
    await waitFor(() => expect(screen.getByText("pong")).toBeInTheDocument())
    expect(screen.getAllByText("ping")).toHaveLength(1)
    expect(screen.getAllByText("pong")).toHaveLength(1)
    expect(screen.getAllByText("q")).toHaveLength(1)
    expect(screen.getAllByText("a")).toHaveLength(1)
  })

  it("shows proposal notice when a goal was proposed", async () => {
    vi.mocked(sendCoachChat).mockResolvedValue({ reply: "done", proposed_goal_id: 7, proposed_plan_id: null, remembered: 0 })
    renderPage()
    await screen.findByText("q")
    await userEvent.type(screen.getByPlaceholderText(/ask your coach/i), "suggest something")
    await userEvent.click(screen.getByRole("button", { name: /send/i }))
    await waitFor(() => expect(screen.getByText(/proposed a goal/i)).toBeInTheDocument())
    // Plan notice must NOT appear when only a goal was proposed.
    expect(screen.queryByText(/proposed a training plan/i)).toBeNull()
  })

  it("shows plan proposal notice when a plan was proposed", async () => {
    vi.mocked(sendCoachChat).mockResolvedValue({ reply: "done", proposed_goal_id: 99, proposed_plan_id: 3, remembered: 0 })
    renderPage()
    await screen.findByText("q")
    await userEvent.type(screen.getByPlaceholderText(/ask your coach/i), "build me a plan")
    await userEvent.click(screen.getByRole("button", { name: /send/i }))
    await waitFor(() => expect(screen.getByText(/proposed a training plan/i)).toBeInTheDocument())
    // Goal-only notice must NOT appear when a plan was proposed (plan wins).
    expect(screen.queryByText(/proposed a goal/i)).toBeNull()
  })

  it("renders coach offline on error", async () => {
    vi.mocked(sendCoachChat).mockRejectedValue(new ApiError(502, "connection failed"))
    renderPage()
    await screen.findByText("q")
    await userEvent.type(screen.getByPlaceholderText(/ask your coach/i), "hello")
    await userEvent.click(screen.getByRole("button", { name: /send/i }))
    await waitFor(() =>
      expect(screen.getByText(/coach offline: connection failed/i)).toBeInTheDocument(),
    )
    // The optimistic user bubble (onMutate append) must still be visible alongside the error.
    expect(screen.getByText("hello")).toBeInTheDocument()
  })

  it("points to settings when unconfigured", async () => {
    vi.mocked(fetchCoachSettings).mockResolvedValue({
      provider: null,
      api_url: null,
      model: null,
      configured: false, locked: false,
    })
    renderPage()
    const link = await screen.findByRole("link", { name: /configure it in settings/i })
    expect(link).toHaveAttribute("href", "/settings")
  })

  it("renders assistant Markdown as formatted elements — bold becomes strong", async () => {
    // LLM output with **bold** must produce a <strong> element, not literal asterisks.
    vi.mocked(fetchCoachChat).mockResolvedValue({
      messages: [
        {
          role: "assistant",
          content: "Here is **bold** text.",
          created_at: "2026-07-31T10:00:00Z",
        },
      ],
    })
    renderPage()
    // strong element with text "bold" must be present in the DOM
    const strong = await screen.findByText("bold", { selector: "strong" })
    expect(strong).toBeInTheDocument()
  })

  it("does NOT render user messages as Markdown — asterisks stay literal", async () => {
    // User input is plain text; rendering it as Markdown would mangle e.g. * in a message.
    vi.mocked(fetchCoachChat).mockResolvedValue({
      messages: [
        {
          role: "user",
          content: "What about **intervals**?",
          created_at: "2026-07-31T10:00:00Z",
        },
      ],
    })
    renderPage()
    // The literal asterisks must appear in the DOM, not a <strong> element
    await screen.findByText("What about **intervals**?")
    expect(screen.queryByRole("strong")).not.toBeInTheDocument()
  })

  it("nudges to build a profile when none exists", async () => {
    vi.mocked(fetchProfile).mockResolvedValue({
      ai_text: null,
      ai_generated_at: null,
      ai_model: null,
      user_notes: null,
      memories: [],
      has_data: true,      generating: false,      generate_error: null,
    })
    renderPage()
    const link = await screen.findByRole("link", { name: /build it/i })
    expect(link).toHaveAttribute("href", "/profile")
  })

  it("does not nudge when a profile exists", async () => {
    renderPage()
    await screen.findByText("q")
    expect(screen.queryByRole("link", { name: /build it/i })).toBeNull()
  })

  it("shows a memory notice when the coach remembered something", async () => {
    vi.mocked(sendCoachChat).mockResolvedValue({
      reply: "noted",
      proposed_goal_id: null,
      proposed_plan_id: null,
      remembered: 2,
    })
    renderPage()
    await screen.findByText("q")
    await userEvent.type(screen.getByPlaceholderText(/ask your coach/i), "knee sore")
    await userEvent.click(screen.getByRole("button", { name: /send/i }))
    expect(await screen.findByText(/saved 2 memories/i)).toBeInTheDocument()
    expect(screen.getByRole("link", { name: /see your profile/i })).toHaveAttribute("href", "/profile")
  })

  it("uses the singular for one memory and hides the notice when none", async () => {
    // Copy is user-visible: "1 memory" not "1 memories"; the notice must also
    // clear on the next send so it doesn't linger after later replies.
    vi.mocked(sendCoachChat).mockResolvedValueOnce({
      reply: "noted",
      proposed_goal_id: null,
      proposed_plan_id: null,
      remembered: 1,
    })
    renderPage()
    await screen.findByText("q")
    await userEvent.type(screen.getByPlaceholderText(/ask your coach/i), "knee sore")
    await userEvent.click(screen.getByRole("button", { name: /send/i }))
    expect(await screen.findByText(/saved 1 memory\b/i)).toBeInTheDocument()
    vi.mocked(sendCoachChat).mockResolvedValueOnce({
      reply: "ok",
      proposed_goal_id: null,
      proposed_plan_id: null,
      remembered: 0,
    })
    await userEvent.type(screen.getByPlaceholderText(/ask your coach/i), "thanks")
    await userEvent.click(screen.getByRole("button", { name: /send/i }))
    await waitFor(() => expect(screen.queryByText(/saved 1 memory/i)).toBeNull())
  })
})

describe("Coach read aloud", () => {
  afterEach(uninstallSpeech)

  it("offers no read aloud without speech synthesis", async () => {
    renderPage()
    await screen.findByText("a")
    expect(screen.queryByRole("button", { name: /read aloud/i })).toBeNull()
  })

  it("reads a reply aloud as speakable chunks and stops on demand", async () => {
    const synthesis = installSpeechSynthesis()
    vi.mocked(fetchCoachChat).mockResolvedValue({
      messages: [
        {
          role: "assistant",
          content: "Here is **bold** text.\n\n- one\n- two",
          created_at: "2026-07-31T10:00:00Z",
        },
      ],
    })
    renderPage()
    await userEvent.click(await screen.findByRole("button", { name: "Read aloud" }))
    expect(synthesis.spoken).toEqual(["Here is bold text.", "one", "two"])

    const cancelsBefore = synthesis.cancels
    await userEvent.click(screen.getByRole("button", { name: "Stop reading" }))
    expect(synthesis.cancels).toBeGreaterThan(cancelsBefore)
    expect(screen.getByRole("button", { name: "Read aloud" })).toBeInTheDocument()
  })

  it("goes back to Read aloud when the reply finishes", async () => {
    const synthesis = installSpeechSynthesis()
    renderPage()
    await userEvent.click(await screen.findByRole("button", { name: "Read aloud" }))
    expect(screen.getByRole("button", { name: "Stop reading" })).toBeInTheDocument()
    act(() => synthesis.finish())
    expect(screen.getByRole("button", { name: "Read aloud" })).toBeInTheDocument()
  })

  it("keeps showing the reply being read when it replaces another", async () => {
    const synthesis = installSpeechSynthesis()
    vi.mocked(fetchCoachChat).mockResolvedValue({
      messages: [
        { role: "assistant", content: "first", created_at: "2026-07-31T10:00:00Z" },
        { role: "assistant", content: "second", created_at: "2026-07-31T10:00:01Z" },
      ],
    })
    renderPage()
    const [first] = await screen.findAllByRole("button", { name: "Read aloud" })
    await userEvent.click(first)
    await userEvent.click(screen.getAllByRole("button", { name: "Read aloud" })[0])
    // The browser reports the first reply's cancelled utterance after the
    // second one has started; that must not end the second.
    await act(async () => {})
    expect(synthesis.spoken).toEqual(["first", "second"])
    expect(screen.getAllByRole("button", { name: /read aloud|stop reading/i }).map((b) => b.getAttribute("aria-label"))).toEqual(["Read aloud", "Stop reading"])
  })

  it("stops reading when the chat is cleared", async () => {
    const synthesis = installSpeechSynthesis()
    renderPage()
    await userEvent.click(await screen.findByRole("button", { name: "Read aloud" }))
    const cancelsBefore = synthesis.cancels
    await userEvent.click(screen.getByRole("button", { name: /clear chat/i }))
    await waitFor(() => expect(synthesis.cancels).toBeGreaterThan(cancelsBefore))
  })
})
