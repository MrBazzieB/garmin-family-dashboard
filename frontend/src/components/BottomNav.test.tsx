import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { render, screen, waitFor } from "@testing-library/react"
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
  it("renders all 5 items when coach is enabled", async () => {
    renderNav("/")
    // Wait for coach settings to resolve so the Coach item appears
    expect(await screen.findByRole("link", { name: "Coach" })).toBeInTheDocument()
    expect(screen.getByRole("link", { name: "Home" })).toBeInTheDocument()
    expect(screen.getByRole("link", { name: "Plans" })).toBeInTheDocument()
    expect(screen.getByRole("link", { name: "Data" })).toBeInTheDocument()
    expect(screen.getByRole("link", { name: "Settings" })).toBeInTheDocument()
  })

  it("renders 5 items with expected hrefs when coach enabled", async () => {
    renderNav("/")
    expect(await screen.findByRole("link", { name: "Coach" })).toHaveAttribute("href", "/coach")
    expect(screen.getByRole("link", { name: "Home" })).toHaveAttribute("href", "/")
    expect(screen.getByRole("link", { name: "Plans" })).toHaveAttribute("href", "/plans")
    expect(screen.getByRole("link", { name: "Data" })).toHaveAttribute("href", "/data")
    expect(screen.getByRole("link", { name: "Settings" })).toHaveAttribute("href", "/settings")
  })

  it("hides Coach item when coach is disabled", async () => {
    vi.mocked(fetchCoachSettings).mockResolvedValue({
      provider: null,
      api_url: null,
      model: null,
      configured: false, locked: false,
    })
    renderNav("/")
    // Wait for query to settle: without coach there are exactly 4 nav links
    await waitFor(() => expect(screen.getAllByRole("link")).toHaveLength(4))
    expect(screen.queryByRole("link", { name: "Coach" })).toBeNull()
  })

  it("hides Coach item when fetchCoachSettings rejects", async () => {
    vi.mocked(fetchCoachSettings).mockRejectedValue(new Error("network error"))
    renderNav("/")
    // Wait for query to settle: without coach there are exactly 4 nav links
    await waitFor(() => expect(screen.getAllByRole("link")).toHaveLength(4))
    expect(screen.queryByRole("link", { name: "Coach" })).toBeNull()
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
    renderNav("/plans")
    const plansLink = screen.getByRole("link", { name: "Plans" })
    const homeLink = screen.getByRole("link", { name: "Home" })
    expect(plansLink).toHaveAttribute("aria-current", "page")
    expect(homeLink).not.toHaveAttribute("aria-current")
  })
})
