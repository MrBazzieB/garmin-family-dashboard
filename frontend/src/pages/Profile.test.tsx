import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { render, screen, waitFor } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { MemoryRouter, Route, Routes } from "react-router"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import {
  ApiError,
  deleteMemory,
  fetchProfile,
  generateProfile,
  saveProfile,
  type Profile as ProfileData,
} from "@/lib/api"
import { ThemeProvider } from "@/lib/theme"
import Profile, { PROFILE_POLL_MS } from "@/pages/Profile"

vi.mock("@/lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api")>()
  return {
    ...actual,
    fetchProfile: vi.fn(),
    generateProfile: vi.fn(),
    saveProfile: vi.fn(),
    deleteMemory: vi.fn(async () => ({ ok: true })),
    fetchCoachSettings: vi.fn(async () => ({
      provider: "local",
      api_url: "http://x/v1",
      model: "m",
      configured: true,
    })),
    runSync: vi.fn(async () => ({ days: 0, activities: 0, error: null })),
    logout: vi.fn(async () => ({ ok: true })),
  }
})

const EMPTY: ProfileData = {
  ai_text: null,
  ai_generated_at: null,
  ai_model: null,
  user_notes: null,
  memories: [],
  has_data: true,  generating: false,  generate_error: null,
}

const FILLED: ProfileData = {
  ai_text: "## Training pattern\nRuns **three** times a week.",
  ai_generated_at: "2026-09-03 08:15:00",
  ai_model: "local/gemma",
  user_notes: "Marathon in April.",
  memories: [
    { id: 4, content: "Left knee sore since Sunday.", created_at: "2026-09-02 07:00:00" },
  ],
  has_data: true,  generating: false,  generate_error: null,
}

function renderPage() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={qc}>
      <ThemeProvider>
        <MemoryRouter initialEntries={["/profile"]}>
          <Routes>
            <Route path="/profile" element={<Profile />} />
            <Route path="/login" element={<p>login page</p>} />
          </Routes>
        </MemoryRouter>
      </ThemeProvider>
    </QueryClientProvider>,
  )
}

beforeEach(() => {
  vi.mocked(fetchProfile).mockResolvedValue(EMPTY)
  vi.mocked(saveProfile).mockImplementation(async (body) => ({ ...FILLED, ...body }))
})

afterEach(() => vi.clearAllMocks())

describe("Profile", () => {
  it("builds in the background and shows the profile once the poll sees it", async () => {
    // A build can outlast the CDN's request timeout, so the request only starts
    // it; the page polls the profile until generating clears.
    vi.useFakeTimers({ shouldAdvanceTime: true })
    try {
      vi.mocked(generateProfile).mockResolvedValue({ ...EMPTY, generating: true })
      vi.mocked(fetchProfile).mockResolvedValueOnce(EMPTY).mockResolvedValue(FILLED)
      renderPage()
      const button = await screen.findByRole("button", { name: /build my profile/i })
      expect(button).toBeEnabled()
      await userEvent.click(button)
      await waitFor(() => expect(generateProfile).toHaveBeenCalledTimes(1))
      expect(
        await screen.findByText(/building your profile… this can take a minute/i),
      ).toBeInTheDocument()
      expect(screen.getByRole("button", { name: /building your profile/i })).toBeDisabled()
      await vi.advanceTimersByTimeAsync(PROFILE_POLL_MS)
      // the polled profile renders as Markdown (bold → <strong>)
      expect(await screen.findByText("three", { selector: "strong" })).toBeInTheDocument()
      expect(screen.queryByText(/this can take a minute/i)).toBeNull()
    } finally {
      vi.useRealTimers()
    }
  })

  it("shows a build still running when the page is opened mid-build", async () => {
    // the user may leave and come back; the server, not the page, knows
    vi.mocked(fetchProfile).mockResolvedValue({ ...EMPTY, generating: true })
    renderPage()
    expect(
      await screen.findByText(/building your profile… this can take a minute/i),
    ).toBeInTheDocument()
    expect(screen.getByRole("button", { name: /building your profile/i })).toBeDisabled()
  })

  it("shows the pending copy while the build request is in flight", async () => {
    // regression: the pending copy used to require an existing ai_text, so it
    // never appeared during the very first build
    let resolveGenerate!: (value: ProfileData) => void
    vi.mocked(generateProfile).mockReturnValueOnce(
      new Promise((resolve) => {
        resolveGenerate = resolve
      }),
    )
    renderPage()
    await userEvent.click(await screen.findByRole("button", { name: /build my profile/i }))
    expect(
      await screen.findByText(/building your profile… this can take a minute/i),
    ).toBeInTheDocument()
    resolveGenerate({ ...EMPTY, generating: true })
  })

  it("disables the build button until data is synced", async () => {
    // no synced data → the API would 409 anyway, so the button should never be clickable
    vi.mocked(fetchProfile).mockResolvedValue({ ...EMPTY, has_data: false })
    renderPage()
    expect(await screen.findByRole("button", { name: /build my profile/i })).toBeDisabled()
    expect(screen.getByText(/sync some garmin data first/i)).toBeInTheDocument()
  })

  it("renders the filled profile with its stamp, notes, and memories", async () => {
    vi.mocked(fetchProfile).mockResolvedValue(FILLED)
    renderPage()
    expect(await screen.findByText("three", { selector: "strong" })).toBeInTheDocument()
    expect(screen.getByText(/generated 2026-09-03 by local\/gemma/i)).toBeInTheDocument()
    expect(screen.getByLabelText(/your notes/i)).toHaveValue("Marathon in April.")
    expect(screen.getByText("Left knee sore since Sunday.")).toBeInTheDocument()
    expect(screen.getByText("2026-09-02")).toBeInTheDocument()
  })

  it("regenerate asks for confirmation and says notes and memories are kept", async () => {
    vi.mocked(fetchProfile).mockResolvedValue(FILLED)
    vi.mocked(generateProfile).mockResolvedValue({ ...FILLED, generating: true })
    renderPage()
    await userEvent.click(await screen.findByRole("button", { name: /regenerate/i }))
    expect(generateProfile).not.toHaveBeenCalled()
    expect(screen.getByText(/your notes and memories are kept/i)).toBeInTheDocument()
    await userEvent.click(screen.getByRole("button", { name: /^confirm$/i }))
    await waitFor(() => expect(generateProfile).toHaveBeenCalledTimes(1))
  })

  it("shows why the last build stored nothing", async () => {
    // a refusal or truncation must surface an honest message, never a silently
    // wrong profile; the server reports it on the profile once the build ends
    vi.mocked(fetchProfile).mockResolvedValue({
      ...EMPTY,
      generate_error: "The model declined to write a profile.",
    })
    renderPage()
    expect(await screen.findByText(/the model declined to write a profile/i)).toBeInTheDocument()
    expect(screen.getByRole("button", { name: /build my profile/i })).toBeEnabled()
  })

  it("hides the last error while a new build runs", async () => {
    vi.mocked(fetchProfile).mockResolvedValue({
      ...EMPTY,
      generating: true,
      generate_error: "The model declined to write a profile.",
    })
    renderPage()
    expect(await screen.findByText(/this can take a minute/i)).toBeInTheDocument()
    expect(screen.queryByText(/the model declined/i)).toBeNull()
  })

  it("links to Settings when generation answers 503", async () => {
    // 503 → Settings link (coach unconfigured; user needs to go configure a provider)
    vi.mocked(generateProfile).mockRejectedValue(new ApiError(503, "coach not configured"))
    renderPage()
    await userEvent.click(await screen.findByRole("button", { name: /build my profile/i }))
    const link = await screen.findByRole("link", { name: /settings/i })
    expect(link).toHaveAttribute("href", "/settings")
  })

  it("renders other errors starting a build inline", async () => {
    vi.mocked(generateProfile).mockRejectedValue(new ApiError(409, "no synced data yet"))
    renderPage()
    await userEvent.click(await screen.findByRole("button", { name: /build my profile/i }))
    expect(await screen.findByText(/no synced data yet/i)).toBeInTheDocument()
  })

  it("edits the AI text and saves only ai_text", async () => {
    // the AI section must never write the user's notes
    vi.mocked(fetchProfile).mockResolvedValue(FILLED)
    renderPage()
    await userEvent.click(await screen.findByRole("button", { name: /^edit$/i }))
    const area = screen.getByLabelText(/ai-written profile/i)
    expect(area).toHaveValue(FILLED.ai_text)
    await userEvent.clear(area)
    await userEvent.type(area, "## Corrected")
    await userEvent.click(screen.getByRole("button", { name: /save profile/i }))
    await waitFor(() => expect(saveProfile).toHaveBeenCalledWith({ ai_text: "## Corrected" }))
  })

  it("disables the notes textarea until the profile has loaded", async () => {
    // typing while fetchProfile is still pending would get clobbered by the
    // one-shot prefill once it resolves — the field must stay disabled until then
    let resolveProfile!: (value: ProfileData) => void
    vi.mocked(fetchProfile).mockReturnValueOnce(
      new Promise((resolve) => {
        resolveProfile = resolve
      }),
    )
    renderPage()
    const notes = await screen.findByLabelText(/your notes/i)
    expect(notes).toBeDisabled()
    resolveProfile(FILLED)
    await waitFor(() => expect(notes).toBeEnabled())
    expect(notes).toHaveValue("Marathon in April.")
  })

  it("saves notes only via user_notes", async () => {
    vi.mocked(fetchProfile).mockResolvedValue(FILLED)
    renderPage()
    const notes = await screen.findByLabelText(/your notes/i)
    // wait for the async-loaded value to settle before editing it, or clear()
    // races the render-time prefill and the interaction loses
    await waitFor(() => expect(notes).toHaveValue("Marathon in April."))
    await userEvent.clear(notes)
    await userEvent.type(notes, "Trains Tue/Thu/Sat.")
    await userEvent.click(screen.getByRole("button", { name: /save notes/i }))
    await waitFor(() =>
      expect(saveProfile).toHaveBeenCalledWith({ user_notes: "Trains Tue/Thu/Sat." }),
    )
  })

  it("deletes a memory", async () => {
    vi.mocked(fetchProfile).mockResolvedValue(FILLED)
    renderPage()
    await screen.findByText("Left knee sore since Sunday.")
    const button = screen.getByRole("button", { name: /delete memory/i })
    // with several memories, an identical aria-label on every delete button
    // would leave the accessible name ambiguous about which one gets removed
    expect(button.getAttribute("aria-label")).toContain("Left knee sore since Sunday.")
    await userEvent.click(button)
    await waitFor(() => expect(deleteMemory).toHaveBeenCalledWith(4))
  })

  it("explains where memories come from when there are none", async () => {
    renderPage()
    expect(
      await screen.findByText(/when you tell the coach something worth keeping/i),
    ).toBeInTheDocument()
  })

  it("redirects to /login on 401", async () => {
    vi.mocked(fetchProfile).mockRejectedValue(new ApiError(401, "unauthorized"))
    renderPage()
    expect(await screen.findByText("login page")).toBeInTheDocument()
  })
})
