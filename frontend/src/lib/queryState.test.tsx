import { QueryClient, QueryClientProvider, useMutation, useQuery } from "@tanstack/react-query"
import { render, screen } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { MemoryRouter, Route, Routes } from "react-router"
import { describe, expect, it } from "vitest"
import { ApiError } from "@/lib/api"
import { QueryState, RedirectOnUnauthorized } from "@/lib/queryState"

function renderAt(path: string, routes: Record<string, React.ReactNode>) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>
        <RedirectOnUnauthorized />
        <Routes>
          {Object.entries(routes).map(([p, element]) => (
            <Route key={p} path={p} element={element} />
          ))}
          <Route path="/login" element={<p>login page</p>} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

function FailingQuery({ status }: { status: number }) {
  const q = useQuery({
    queryKey: ["fails", status],
    queryFn: () => Promise.reject(new ApiError(status, "nope")),
  })
  return <p>{q.isError ? "page error" : "page"}</p>
}

function FailingMutation() {
  const m = useMutation({ mutationFn: () => Promise.reject(new ApiError(401, "expired")) })
  return <button onClick={() => m.mutate()}>save</button>
}

describe("RedirectOnUnauthorized", () => {
  it("sends a 401 from any query to /login", async () => {
    renderAt("/thing", { "/thing": <FailingQuery status={401} /> })
    expect(await screen.findByText("login page")).toBeInTheDocument()
  })

  it("sends a 401 from a mutation to /login", async () => {
    renderAt("/thing", { "/thing": <FailingMutation /> })
    await userEvent.click(screen.getByRole("button", { name: "save" }))
    expect(await screen.findByText("login page")).toBeInTheDocument()
  })

  it("leaves other errors to the page", async () => {
    renderAt("/thing", { "/thing": <FailingQuery status={500} /> })
    expect(await screen.findByText("page error")).toBeInTheDocument()
    expect(screen.queryByText("login page")).toBeNull()
  })

  it("does not redirect from the public pages", async () => {
    renderAt("/setup", { "/setup": <FailingQuery status={401} /> })
    expect(await screen.findByText("page error")).toBeInTheDocument()
    expect(screen.queryByText("login page")).toBeNull()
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
