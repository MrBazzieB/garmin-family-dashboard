import { QueryClient, QueryClientProvider, useMutation, useQuery } from "@tanstack/react-query"
import { render, screen, waitFor } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { useState } from "react"
import { MemoryRouter, Route, Routes, useLocation } from "react-router"
import { afterEach, describe, expect, it, vi } from "vitest"
import { ApiError, apiGet, apiPost, login } from "@/lib/api"
import { QueryState, RedirectOnUnauthorized } from "@/lib/queryState"

afterEach(() => vi.unstubAllGlobals())

function respondWith(status: number) {
  const fetchMock = vi.fn(async () => ({ ok: status < 400, status, json: async () => ({ detail: "nope" }) }) as Response)
  vi.stubGlobal("fetch", fetchMock)
  return fetchMock
}

function LocationKey() {
  return <p data-testid="location-key">{useLocation().key}</p>
}

function renderAt(path: string, routes: Record<string, React.ReactNode>) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>
        <RedirectOnUnauthorized />
        <LocationKey />
        <Routes>
          {Object.entries(routes).map(([p, element]) => (
            <Route key={p} path={p} element={element} />
          ))}
          {"/login" in routes ? null : <Route path="/login" element={<p>login page</p>} />}
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

function FailingQuery() {
  const q = useQuery({ queryKey: ["fails"], queryFn: () => apiGet("/api/thing") })
  return <p>{q.isError ? "page error" : "page"}</p>
}

function FailingMutation() {
  const m = useMutation({ mutationFn: () => apiPost("/api/thing") })
  return <button onClick={() => m.mutate()}>save</button>
}

// The shape the review found unhandled: a plain await outside React Query.
function ImperativeRequest({ request = () => apiPost("/api/sync") }: { request?: () => Promise<unknown> }) {
  const [state, setState] = useState("idle")
  return (
    <button onClick={() => request().catch(() => setState("failed"))}>
      sync {state}
    </button>
  )
}

describe("RedirectOnUnauthorized", () => {
  it("sends a 401 from any query to /login", async () => {
    respondWith(401)
    renderAt("/thing", { "/thing": <FailingQuery /> })
    expect(await screen.findByText("login page")).toBeInTheDocument()
  })

  it("sends a 401 from a mutation to /login", async () => {
    respondWith(401)
    renderAt("/thing", { "/thing": <FailingMutation /> })
    await userEvent.click(screen.getByRole("button", { name: "save" }))
    expect(await screen.findByText("login page")).toBeInTheDocument()
  })

  it("sends a 401 from a directly awaited request to /login", async () => {
    respondWith(401)
    renderAt("/thing", { "/thing": <ImperativeRequest /> })
    await userEvent.click(screen.getByRole("button", { name: /sync/ }))
    expect(await screen.findByText("login page")).toBeInTheDocument()
  })

  it("leaves a wrong-password 401 from login to the form", async () => {
    respondWith(401)
    renderAt("/thing", { "/thing": <ImperativeRequest request={() => login("a", "b")} /> })
    await userEvent.click(screen.getByRole("button", { name: /sync/ }))
    expect(await screen.findByText("sync failed")).toBeInTheDocument()
    expect(screen.queryByText("login page")).toBeNull()
  })

  it("leaves other errors to the page", async () => {
    respondWith(500)
    renderAt("/thing", { "/thing": <FailingQuery /> })
    expect(await screen.findByText("page error")).toBeInTheDocument()
    expect(screen.queryByText("login page")).toBeNull()
  })

  it("does not redirect from the public pages", async () => {
    respondWith(401)
    renderAt("/setup", { "/setup": <FailingQuery /> })
    expect(await screen.findByText("page error")).toBeInTheDocument()
    expect(screen.queryByText("login page")).toBeNull()
  })

  it("does not navigate again when a request 401s on /login", async () => {
    const fetchMock = respondWith(401)
    renderAt("/login", { "/login": <ImperativeRequest /> })
    const key = screen.getByTestId("location-key").textContent
    await userEvent.click(screen.getByRole("button", { name: /sync/ }))
    expect(await screen.findByText("sync failed")).toBeInTheDocument()
    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(1))
    expect(screen.getByTestId("location-key").textContent).toBe(key)
  })
})

describe("QueryState", () => {
  const view = (query: { data: string | undefined; error: unknown }, withNotFound = true) =>
    render(
      <QueryState
        query={query}
        loading={<p>loading</p>}
        notFound={withNotFound ? <p>not found</p> : undefined}
        error={<p>error</p>}
      >
        {(data) => <p>data: {data}</p>}
      </QueryState>,
    )

  it("renders the loading state until data arrives", () => {
    view({ data: undefined, error: null })
    expect(screen.getByText("loading")).toBeInTheDocument()
  })

  it("renders children with the data", () => {
    view({ data: "x", error: null })
    expect(screen.getByText("data: x")).toBeInTheDocument()
  })

  it("renders not-found for a 404, and the generic error without a notFound", () => {
    const { unmount } = view({ data: undefined, error: new ApiError(404, "gone") })
    expect(screen.getByText("not found")).toBeInTheDocument()
    unmount()
    view({ data: undefined, error: new ApiError(404, "gone") }, false)
    expect(screen.getByText("error")).toBeInTheDocument()
  })

  it("renders the error over stale data", () => {
    view({ data: "stale", error: new Error("boom") })
    expect(screen.getByText("error")).toBeInTheDocument()
    expect(screen.queryByText(/stale/)).toBeNull()
  })

  it("renders nothing for a 401, which the redirect handles", () => {
    const { container } = view({ data: undefined, error: new ApiError(401, "expired") })
    expect(container).toBeEmptyDOMElement()
  })
})
