/**
 * Gate ("/") and Login ("/login") each redirect to the other, so they must
 * agree on when someone is signed in. Mounted as the real route tree; only
 * the dashboard page itself is stubbed.
 */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { render, screen, waitFor } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { MemoryRouter, useLocation } from "react-router"
import { afterEach, describe, expect, it, vi } from "vitest"
import { AppRoutes } from "@/App"
import { ApiError, type User } from "@/lib/api"
import { ThemeProvider } from "@/lib/theme"

vi.mock("@/pages/Dashboard", () => ({
  default: ({ user }: { user: User }) => <p>DASHBOARD {user.username}</p>,
}))

afterEach(() => vi.unstubAllGlobals())

const alice = {
  id: 1,
  username: "alice",
  display_name: "Alice",
  garmin_linked: true,
  last_sync_at: null,
  last_sync_error: null,
} satisfies User

type Reply = { status: number; body: unknown }

// /api/auth/me answers with `me()`; setup is done; anything else is a 404.
function stubApi(me: () => Reply) {
  const meCalls = vi.fn()
  vi.stubGlobal(
    "fetch",
    vi.fn(async (path: string) => {
      await new Promise((resolve) => setTimeout(resolve, 5))
      let reply: Reply = { status: 404, body: { detail: "Not Found" } }
      if (path === "/api/setup/status") {
        reply = { status: 200, body: { needs_setup: false, allow_registration: true } }
      } else if (path === "/api/auth/me") {
        meCalls()
        reply = me()
      }
      return {
        ok: reply.status < 400,
        status: reply.status,
        json: async () => reply.body,
      }
    }),
  )
  return meCalls
}

function renderApp(queryClient: QueryClient, path: string) {
  const visited: string[] = []
  function TrackLocation() {
    const { pathname } = useLocation()
    if (visited.at(-1) !== pathname) visited.push(pathname)
    return null
  }
  render(
    <QueryClientProvider client={queryClient}>
      <ThemeProvider>
        <MemoryRouter initialEntries={[path]}>
          <TrackLocation />
          <AppRoutes />
        </MemoryRouter>
      </ThemeProvider>
    </QueryClientProvider>,
  )
  return visited
}

const newClient = () =>
  new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: 60_000 } } })

const settle = () => new Promise((resolve) => setTimeout(resolve, 100))

describe("Gate and Login", () => {
  it("lands on the dashboard once when a cached failed identity meets a live session", async () => {
    // An identity whose last refresh said 401, since signed back in (e.g. in
    // another tab). Gate refetches it, but an errored ["me"] must not bounce
    // the user back to /login while that refetch is in flight.
    const queryClient = newClient()
    queryClient.setQueryData(["setup"], { needs_setup: false, allow_registration: true })
    queryClient.setQueryData(["me"], alice)
    await queryClient.prefetchQuery({
      queryKey: ["me"],
      queryFn: () => Promise.reject(new ApiError(401, "Session ended")),
      staleTime: 0,
    })
    expect(queryClient.getQueryState(["me"])?.status).toBe("error")
    stubApi(() => ({ status: 200, body: alice }))

    const visited = renderApp(queryClient, "/login")

    expect(await screen.findByText("DASHBOARD alice")).toBeInTheDocument()
    await settle()
    expect(screen.getByText("DASHBOARD alice")).toBeInTheDocument()
    expect(visited).toEqual(["/login", "/"])
  })

  it("sends a signed-out user to the sign-in form", async () => {
    stubApi(() => ({ status: 401, body: { detail: "Not authenticated" } }))

    const visited = renderApp(newClient(), "/")

    expect(await screen.findByLabelText(/username/i)).toBeInTheDocument()
    expect(visited.at(-1)).toBe("/login")
  })

  it("keeps showing the dashboard when a refresh of a known identity fails", async () => {
    const queryClient = newClient()
    queryClient.setQueryData(["me"], alice, { updatedAt: 0 })
    const meCalls = stubApi(() => ({ status: 500, body: { detail: "Server error" } }))

    const visited = renderApp(queryClient, "/")

    await waitFor(() => expect(queryClient.getQueryState(["me"])?.status).toBe("error"))
    expect(meCalls).toHaveBeenCalled()
    await settle()
    expect(screen.getByText("DASHBOARD alice")).toBeInTheDocument()
    expect(visited).toEqual(["/"])
  })

  it("offers a retry, not the sign-in form, when the server can't say who you are", async () => {
    const user = userEvent.setup()
    let reply: Reply = { status: 503, body: { detail: "Service unavailable" } }
    stubApi(() => reply)

    const visited = renderApp(newClient(), "/")

    const retry = await screen.findByRole("button", { name: /try again/i })
    expect(visited).toEqual(["/"])
    reply = { status: 200, body: alice }
    await user.click(retry)
    expect(await screen.findByText("DASHBOARD alice")).toBeInTheDocument()
  })
})
