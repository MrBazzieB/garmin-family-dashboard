import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { render, screen, within } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { MemoryRouter } from "react-router"
import { afterEach, describe, expect, it, vi } from "vitest"
import { fetchCoachSettings } from "@/lib/api"
import { AppHeader } from "@/components/AppHeader"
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
    syncIfStale: vi.fn(async () => ({ running: false })),
    logout: vi.fn(async () => ({ ok: true })),
  }
})

function renderHeader() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={qc}>
      <ThemeProvider>
        <MemoryRouter>
          <AppHeader title="Test page" />
        </MemoryRouter>
      </ThemeProvider>
    </QueryClientProvider>,
  )
}

afterEach(() => vi.clearAllMocks())

describe("AppHeader", () => {
  it("renders the title and opens the menu with nav entries", async () => {
    renderHeader()
    expect(screen.getByText("Test page")).toBeInTheDocument()
    const main = within(screen.getByRole("navigation", { name: "Main" }))
    for (const page of ["Activities", "Insights", "Journal", "Family"]) {
      expect(main.getByRole("link", { name: page })).toHaveAttribute("href", `/${page.toLowerCase()}`)
    }
    await userEvent.click(screen.getByRole("button", { name: /menu/i }))
    for (const entry of [
      "Dashboard",
      "Coach",
      "Athlete profile",
      "Saved dashboards",
      "Training plans",
      "Browse data",
      "Settings",
      "Sync now",
      "Sign out",
    ]) {
      expect(await screen.findByText(entry)).toBeInTheDocument()
    }
  })

  it("hides Coach when unconfigured", async () => {
    vi.mocked(fetchCoachSettings).mockResolvedValue({
      provider: null,
      api_url: null,
      model: null,
      configured: false, locked: false,
    })
    renderHeader()
    await userEvent.click(screen.getByRole("button", { name: /menu/i }))
    expect(await screen.findByText("Dashboard")).toBeInTheDocument()
    expect(screen.queryByText("Coach")).toBeNull()
    expect(screen.queryByText("Athlete profile")).toBeNull()
  })

  it("hides Coach and shows other entries when fetchCoachSettings rejects", async () => {
    vi.mocked(fetchCoachSettings).mockRejectedValue(new Error("network error"))
    renderHeader()
    await userEvent.click(screen.getByRole("button", { name: /menu/i }))
    expect(await screen.findByText("Settings")).toBeInTheDocument()
    expect(screen.queryByText("Coach")).toBeNull()
  })
})
