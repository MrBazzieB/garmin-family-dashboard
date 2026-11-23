/**
 * This household has two people sharing one browser. Without cache.clear() on login,
 * the previous user's ["me"] (and ["summary"], ["activities"] added in Task 10) sits
 * in the React Query cache for up to staleTime=60s. Alice logs in, navigates away,
 * Bob logs in — Gate renders "Alice" until the stale entry expires. cache.clear()
 * must fire before navigate("/") so the new user always starts fresh.
 */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { render, screen } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { afterEach, describe, expect, it, vi } from "vitest"
import { MemoryRouter, Route, Routes } from "react-router"
import Login from "./Login"

afterEach(() => vi.unstubAllGlobals())

function renderLogin(queryClient: QueryClient) {
  render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={["/login"]}>
        <Login />
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

describe("Login cache clearing", () => {
  it("clears the query cache on successful login so the previous user's data does not survive", async () => {
    const user = userEvent.setup()
    const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })

    // Pre-seed cache with Alice's identity (simulates a previous logged-in session)
    queryClient.setQueryData(["me"], { id: 1, username: "alice", display_name: "Alice" })
    expect(queryClient.getQueryData(["me"])).toBeDefined()

    // Stub fetch so login POST resolves successfully
    vi.stubGlobal(
      "fetch",
      vi.fn(async (path: string) =>
        path === "/api/auth/me"
          ? { ok: false, status: 401, json: async () => ({ detail: "Not authenticated" }) }
          : { ok: true, json: async () => ({ id: 2, username: "bob", display_name: "Bob" }) },
      ),
    )

    renderLogin(queryClient)

    await user.type(await screen.findByLabelText(/username/i), "bob")
    await user.type(screen.getByLabelText(/password/i), "secret")
    await user.click(screen.getByRole("button", { name: /sign in/i }))

    // After successful login, the cache must be empty — no stale identity survives
    expect(queryClient.getQueryData(["me"])).toBeUndefined()
  })
})

describe("Login when already signed in", () => {
  it("goes straight to the dashboard instead of asking again", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => ({ ok: true, json: async () => ({ id: 1, username: "alice" }) })),
    )
    const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter initialEntries={["/login"]}>
          <Routes>
            <Route path="/login" element={<Login />} />
            <Route path="/" element={<p>DASHBOARD</p>} />
          </Routes>
        </MemoryRouter>
      </QueryClientProvider>,
    )
    expect(await screen.findByText("DASHBOARD")).toBeInTheDocument()
  })

  it("ignores a cached identity when the session has actually ended", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => ({ ok: false, status: 401, json: async () => ({ detail: "x" }) })),
    )
    const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    queryClient.setQueryData(["me"], { id: 1, username: "alice" })
    render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter initialEntries={["/login"]}>
          <Routes>
            <Route path="/login" element={<Login />} />
            <Route path="/" element={<p>DASHBOARD</p>} />
          </Routes>
        </MemoryRouter>
      </QueryClientProvider>,
    )
    expect(await screen.findByLabelText(/username/i)).toBeInTheDocument()
    expect(screen.queryByText("DASHBOARD")).not.toBeInTheDocument()
  })
})
