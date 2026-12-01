import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { render, screen, waitFor } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { MemoryRouter } from "react-router"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import {
  fetchCoachSettings,
  fetchProfile,
  saveCoachSettings,
  testCoachConnection,
} from "@/lib/api"
import { ThemeProvider } from "@/lib/theme"
import Settings from "@/pages/Settings"

vi.mock("@/lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api")>()
  return {
    ...actual,
    fetchCoachSettings: vi.fn(async () => ({
      provider: null,
      api_url: null,
      model: null,
      configured: false,
      locked: false,
    })),
    saveCoachSettings: vi.fn(async () => ({
      provider: null,
      api_url: null,
      model: null,
      configured: false,
      locked: false,
    })),
    testCoachConnection: vi.fn(async () => ({ ok: true, error: null })),
    fetchProfile: vi.fn(async () => ({
      ai_text: null,
      ai_generated_at: null,
      ai_model: null,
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
          <Settings />
        </MemoryRouter>
      </ThemeProvider>
    </QueryClientProvider>,
  )
}

beforeEach(() => {
  vi.mocked(fetchCoachSettings).mockResolvedValue({
    provider: null,
    api_url: null,
    model: null,
    configured: false,
      locked: false,
  })
})

afterEach(() => vi.clearAllMocks())

describe("Settings", () => {
  it("prefills url and model when provider changes", async () => {
    renderPage()
    const select = await screen.findByLabelText(/provider/i)
    await userEvent.selectOptions(select, "anthropic")
    expect(screen.getByLabelText(/api url/i)).toHaveValue("https://api.anthropic.com")
    expect(screen.getByLabelText(/^model$/i)).toHaveValue("claude-opus-5")
  })

  it("shows the real error from test connection", async () => {
    vi.mocked(testCoachConnection).mockResolvedValue({
      ok: false,
      error: "401: bad key",
    })
    renderPage()
    await userEvent.selectOptions(await screen.findByLabelText(/provider/i), "local")
    await userEvent.type(screen.getByLabelText(/^model$/i), "gemma")
    await userEvent.click(screen.getByRole("button", { name: /test connection/i }))
    expect(await screen.findByText(/401: bad key/)).toBeInTheDocument()
  })

  it("shows key placeholder unchanged when configured", async () => {
    vi.mocked(fetchCoachSettings).mockResolvedValue({
      provider: "anthropic",
      api_url: "https://a",
      model: "m",
      configured: true,
      locked: false,
    })
    renderPage()
    await waitFor(() =>
      expect(screen.getByLabelText(/api key/i)).toHaveAttribute(
        "placeholder",
        expect.stringMatching(/unchanged/i),
      ),
    )
  })

  it("saves settings", async () => {
    vi.mocked(saveCoachSettings).mockResolvedValue({
      provider: "local",
      api_url: "http://x",
      model: "m",
      configured: true,
      locked: false,
    })
    renderPage()
    await userEvent.selectOptions(await screen.findByLabelText(/provider/i), "local")
    await userEvent.type(screen.getByLabelText(/^model$/i), "gemma")
    await userEvent.click(screen.getByRole("button", { name: /save/i }))
    await waitFor(() => expect(saveCoachSettings).toHaveBeenCalled())
    expect(vi.mocked(saveCoachSettings).mock.calls[0][0].provider).toBe("local")
  })

  it("shows the thinking checkbox for openai_compatible and local, not anthropic", async () => {
    // DeepSeek-style thinking toggle only makes sense on openai_compatible/local
    // endpoints — anthropic must never see this option or send the field.
    renderPage()
    const select = await screen.findByLabelText(/provider/i)
    await userEvent.selectOptions(select, "openai_compatible")
    expect(screen.getByLabelText(/disable model thinking/i)).toBeInTheDocument()
    await userEvent.selectOptions(select, "local")
    expect(screen.getByLabelText(/disable model thinking/i)).toBeInTheDocument()
    await userEvent.selectOptions(select, "anthropic")
    expect(screen.queryByLabelText(/disable model thinking/i)).toBeNull()
  })

  it("saves thinking:disabled when the checkbox is ticked", async () => {
    vi.mocked(saveCoachSettings).mockResolvedValue({
      provider: "openai_compatible",
      api_url: "http://x",
      model: "m",
      configured: true,
      locked: false,
      thinking: "disabled",
    })
    renderPage()
    await userEvent.selectOptions(await screen.findByLabelText(/provider/i), "openai_compatible")
    await userEvent.type(screen.getByLabelText(/^model$/i), "deepseek-v4-flash")
    await userEvent.click(screen.getByLabelText(/disable model thinking/i))
    await userEvent.click(screen.getByRole("button", { name: /save/i }))
    await waitFor(() => expect(saveCoachSettings).toHaveBeenCalled())
    expect(vi.mocked(saveCoachSettings).mock.calls[0][0].thinking).toBe("disabled")
  })

  it("omits thinking from the save body when the checkbox is unticked", async () => {
    renderPage()
    await userEvent.selectOptions(await screen.findByLabelText(/provider/i), "openai_compatible")
    await userEvent.type(screen.getByLabelText(/^model$/i), "gpt-4o")
    await userEvent.click(screen.getByRole("button", { name: /save/i }))
    await waitFor(() => expect(saveCoachSettings).toHaveBeenCalled())
    expect(vi.mocked(saveCoachSettings).mock.calls[0][0]).not.toHaveProperty("thinking")
  })

  it("prefills the thinking checkbox checked when stored as disabled", async () => {
    vi.mocked(fetchCoachSettings).mockResolvedValue({
      provider: "openai_compatible",
      api_url: "https://x",
      model: "m",
      configured: true,
      locked: false,
      thinking: "disabled",
    })
    renderPage()
    await waitFor(() =>
      expect(screen.getByLabelText(/disable model thinking/i)).toBeChecked(),
    )
  })

  it("save button is disabled when model is empty", async () => {
    renderPage()
    const select = await screen.findByLabelText(/provider/i)
    // Select openai_compatible — prefills url but leaves model blank
    await userEvent.selectOptions(select, "openai_compatible")
    const saveBtn = screen.getByRole("button", { name: /save/i })
    expect(saveBtn).toBeDisabled()
  })

  it("save button enables once model is filled", async () => {
    renderPage()
    const select = await screen.findByLabelText(/provider/i)
    await userEvent.selectOptions(select, "openai_compatible")
    const modelInput = screen.getByLabelText(/^model$/i)
    const saveBtn = screen.getByRole("button", { name: /save/i })
    expect(saveBtn).toBeDisabled()
    await userEvent.type(modelInput, "gpt-4o")
    expect(saveBtn).not.toBeDisabled()
  })

  it("is read-only when the admin manages the coach", async () => {
    vi.mocked(fetchCoachSettings).mockResolvedValue({
      provider: "openai_compatible",
      api_url: "https://api.deepseek.com",
      model: "deepseek-flash",
      configured: true,
      locked: true,
    })
    renderPage()
    expect(await screen.findByText(/set up by the admin/i)).toBeInTheDocument()
    expect(screen.getByLabelText(/provider/i)).toBeDisabled()
    expect(screen.getByLabelText(/^model$/i)).toHaveValue("deepseek-flash")
    expect(screen.getByLabelText(/api key/i)).toBeDisabled()
    expect(screen.queryByRole("button", { name: /save/i })).not.toBeInTheDocument()
    expect(screen.queryByRole("button", { name: /test connection/i })).not.toBeInTheDocument()
  })

  it("points to the profile page after saving when no profile exists yet", async () => {
    vi.mocked(saveCoachSettings).mockResolvedValue({
      provider: "local",
      api_url: "http://x",
      model: "m",
      configured: true,
      locked: false,
    })
    renderPage()
    await userEvent.selectOptions(await screen.findByLabelText(/provider/i), "local")
    await userEvent.type(screen.getByLabelText(/^model$/i), "gemma")
    await userEvent.click(screen.getByRole("button", { name: /save/i }))
    const link = await screen.findByRole("link", { name: /build your athlete profile/i })
    expect(link).toHaveAttribute("href", "/profile")
  })

  it("does not nag about the profile when one already exists", async () => {
    // Uses the mutation's returned settings (not the settings query) so the
    // link can't flash on-screen while ["coachSettings"] refetches.
    vi.mocked(fetchProfile).mockResolvedValue({
      ai_text: "## Training pattern",
      ai_generated_at: "2026-09-03 08:00:00",
      ai_model: "local/m",
      user_notes: null,
      memories: [],
      has_data: true,      generating: false,      generate_error: null,
    })
    vi.mocked(saveCoachSettings).mockResolvedValue({
      provider: "local",
      api_url: "http://x",
      model: "m",
      configured: true,
      locked: false,
    })
    renderPage()
    await userEvent.selectOptions(await screen.findByLabelText(/provider/i), "local")
    await userEvent.type(screen.getByLabelText(/^model$/i), "gemma")
    await userEvent.click(screen.getByRole("button", { name: /save/i }))
    expect(await screen.findByText("Saved")).toBeInTheDocument()
    expect(screen.queryByRole("link", { name: /build your athlete profile/i })).toBeNull()
  })
})
