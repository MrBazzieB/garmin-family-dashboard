import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { act, renderHook, waitFor } from "@testing-library/react"
import type { ReactNode } from "react"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import {
  clearCoachChat,
  fetchCoachChat,
  fetchCoachSettings,
  sendCoachChat,
  type ChatMessage,
} from "@/lib/api"
import { useCoachChat } from "@/lib/coachChat"

vi.mock("@/lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api")>()
  return {
    ...actual,
    fetchCoachSettings: vi.fn(),
    fetchCoachChat: vi.fn(),
    sendCoachChat: vi.fn(),
    clearCoachChat: vi.fn(),
  }
})

const msg = (role: string, content: string): ChatMessage => ({ role, content, created_at: "2026-07-31T10:00:00Z" })

function setup(options?: Parameters<typeof useCoachChat>[0]) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const invalidate = vi.spyOn(client, "invalidateQueries")
  const wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={client}>{children}</QueryClientProvider>
  )
  const hook = renderHook(() => useCoachChat(options), { wrapper })
  const invalidated = () =>
    invalidate.mock.calls.map((c) => (c[0] as { queryKey?: unknown[] }).queryKey)
  return { hook, invalidated }
}

const contents = (bubbles: { content: string }[]) => bubbles.map((b) => b.content)

beforeEach(() => {
  vi.mocked(fetchCoachSettings).mockResolvedValue({
    provider: "local",
    api_url: "http://x/v1",
    model: "m",
    configured: true, locked: false,
  })
  vi.mocked(fetchCoachChat).mockResolvedValue({ messages: [msg("user", "q"), msg("assistant", "a")] })
})

afterEach(() => vi.clearAllMocks())

describe("useCoachChat", () => {
  it("defers history until active", async () => {
    const { hook } = setup({ active: false })
    await waitFor(() => expect(hook.result.current.configured).toBe(true))
    expect(fetchCoachChat).not.toHaveBeenCalled()
  })

  it("sends the page context with the message", async () => {
    vi.mocked(sendCoachChat).mockResolvedValue({ reply: "r", proposed_goal_id: null, proposed_plan_id: null })
    const { hook } = setup({ pageContext: "Viewing activity 1" })
    await waitFor(() => expect(hook.result.current.bubbles).toHaveLength(2))
    act(() => void hook.result.current.send("  hi  "))
    await waitFor(() => expect(sendCoachChat).toHaveBeenCalledWith("hi", "Viewing activity 1"))
  })

  it("refuses blank messages", async () => {
    const { hook } = setup()
    let sent = true
    act(() => void (sent = hook.result.current.send("   ")))
    expect(sent).toBe(false)
    expect(sendCoachChat).not.toHaveBeenCalled()
  })

  it("shows the message at once and each bubble exactly once after the refetch", async () => {
    let reply!: (r: Awaited<ReturnType<typeof sendCoachChat>>) => void
    vi.mocked(sendCoachChat).mockReturnValue(new Promise((resolve) => (reply = resolve)))
    const { hook } = setup()
    await waitFor(() => expect(hook.result.current.bubbles).toHaveLength(2))

    act(() => void hook.result.current.send("ping"))
    await waitFor(() => expect(contents(hook.result.current.bubbles)).toEqual(["q", "a", "ping"]))
    expect(hook.result.current.pending).toBe(true)

    vi.mocked(fetchCoachChat).mockResolvedValue({
      messages: [msg("user", "q"), msg("assistant", "a"), msg("user", "ping"), msg("assistant", "pong")],
    })
    await act(async () => reply({ reply: "pong", proposed_goal_id: null, proposed_plan_id: null }))
    await waitFor(() => expect(hook.result.current.pending).toBe(false))
    expect(contents(hook.result.current.bubbles)).toEqual(["q", "a", "ping", "pong"])
  })

  it("keeps a confirmed exchange when the history refetch fails", async () => {
    vi.mocked(sendCoachChat).mockResolvedValue({ reply: "pong", proposed_goal_id: null, proposed_plan_id: null })
    const { hook } = setup()
    await waitFor(() => expect(hook.result.current.bubbles).toHaveLength(2))

    vi.mocked(fetchCoachChat).mockRejectedValue(new Error("history down"))
    act(() => void hook.result.current.send("ping"))
    await waitFor(() => expect(fetchCoachChat).toHaveBeenCalledTimes(2))
    await waitFor(() => expect(hook.result.current.pending).toBe(false))
    expect(contents(hook.result.current.bubbles)).toEqual(["q", "a", "ping", "pong"])
  })

  it("empties the thread on clear without waiting on a refetch", async () => {
    vi.mocked(clearCoachChat).mockResolvedValue({ ok: true })
    const { hook } = setup()
    await waitFor(() => expect(hook.result.current.bubbles).toHaveLength(2))

    vi.mocked(fetchCoachChat).mockRejectedValue(new Error("history down"))
    act(() => hook.result.current.clear())
    await waitFor(() => expect(hook.result.current.bubbles).toEqual([]))
    expect(fetchCoachChat).toHaveBeenCalledTimes(1)
  })

  it("keeps the message and adds an error bubble when sending fails", async () => {
    vi.mocked(sendCoachChat).mockRejectedValue(new Error("down"))
    const { hook } = setup()
    await waitFor(() => expect(hook.result.current.bubbles).toHaveLength(2))
    act(() => void hook.result.current.send("ping"))
    await waitFor(() =>
      expect(contents(hook.result.current.bubbles)).toEqual(["q", "a", "ping", "coach offline: down"]),
    )
  })

  it("invalidates goals and plans independently when both are proposed", async () => {
    vi.mocked(sendCoachChat).mockResolvedValue({ reply: "r", proposed_goal_id: 3, proposed_plan_id: 5 })
    const { hook, invalidated } = setup()
    act(() => void hook.result.current.send("plan please"))
    await waitFor(() => expect(hook.result.current.proposed).toBe("plan"))
    expect(invalidated()).toEqual(expect.arrayContaining([["goals"], ["plans"], ["plan"], ["coachChat"]]))
  })

  it("invalidates only goals for a goal proposal", async () => {
    vi.mocked(sendCoachChat).mockResolvedValue({ reply: "r", proposed_goal_id: 3, proposed_plan_id: null })
    const { hook, invalidated } = setup()
    act(() => void hook.result.current.send("goal please"))
    await waitFor(() => expect(hook.result.current.proposed).toBe("goal"))
    expect(invalidated()).toContainEqual(["goals"])
    expect(invalidated()).not.toContainEqual(["plans"])
  })
})
