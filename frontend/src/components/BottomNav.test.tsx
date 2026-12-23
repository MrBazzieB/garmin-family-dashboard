import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { render, screen } from "@testing-library/react"
import { MemoryRouter } from "react-router"
import { afterEach, describe, expect, it, vi } from "vitest"
import { fetchCoachSettings } from "@/lib/api"
import { BottomNav } from "@/components/BottomNav"
import { ThemeProvider } from "@/lib/theme"

vi.mock("@/lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api")>()
  return {
    ...actual,
    fetchCoachSettings: vi.fn(async () => ({
      provider: "local",
      api_url: "http://x/v1",
      model: "m",
      configured: true, locked: false,
    })),
  }
})

function renderNav(initialPath = "/") {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={qc}>
      <ThemeProvider>
        <MemoryRouter initialEntries={[initialPath]}>
          <BottomNav />
        </MemoryRouter>
      </ThemeProvider>
    </QueryClientProvider>,
  )
}

afterEach(() => vi.clearAllMocks())

describe("BottomNav", () => {
  it("links the main pages, with the coach when it is set up", async () => {
    renderNav("/")
    expect(await screen.findByRole("link", { name: "Coach" })).toHaveAttribute("href", "/coach")
    expect(screen.getByRole("link", { name: "Home" })).toHaveAttribute("href", "/")
    expect(screen.getByRole("link", { name: "Activities" })).toHaveAttribute("href", "/activities")
    expect(screen.getByRole("link", { name: "Insights" })).toHaveAttribute("href", "/insights")
    expect(screen.getByRole("link", { name: "Family" })).toHaveAttribute("href", "/family")
    expect(screen.queryByRole("link", { name: "Journal" })).toBeNull()
  })

  it("gives the coach's place to the journal when there is no coach", async () => {
    vi.mocked(fetchCoachSettings).mockResolvedValue({
      provider: null,
      api_url: null,
      model: null,
      configured: false, locked: false,
    })
    renderNav("/")
    expect(await screen.findByRole("link", { name: "Journal" })).toHaveAttribute("href", "/journal")
    expect(screen.queryByRole("link", { name: "Coach" })).toBeNull()
    expect(screen.getAllByRole("link")).toHaveLength(5)
  })

  it("does the same when the coach settings can't be loaded", async () => {
    vi.mocked(fetchCoachSettings).mockRejectedValue(new Error("network error"))
    renderNav("/")
    expect(await screen.findByRole("link", { name: "Journal" })).toBeInTheDocument()
    expect(screen.queryByRole("link", { name: "Coach" })).toBeNull()
  })

  it("stays off a wall display, but not off the family page", () => {
    const wall = renderNav("/family?wall=1")
    expect(screen.queryByRole("navigation", { name: "Bottom navigation" })).toBeNull()
    wall.unmount()
    renderNav("/family")
    expect(screen.getByRole("navigation", { name: "Bottom navigation" })).toBeInTheDocument()
  })

  it("returns null on /login", () => {
    renderNav("/login")
    expect(screen.queryByRole("navigation", { name: "Bottom navigation" })).toBeNull()
  })

  it("returns null on /setup", () => {
    renderNav("/setup")
    expect(screen.queryByRole("navigation", { name: "Bottom navigation" })).toBeNull()
  })

  it("marks the active route with aria-current=page", async () => {
    renderNav("/insights")
    const current = screen.getByRole("link", { name: "Insights" })
    const homeLink = screen.getByRole("link", { name: "Home" })
    expect(current).toHaveAttribute("aria-current", "page")
    expect(homeLink).not.toHaveAttribute("aria-current")
  })
})
