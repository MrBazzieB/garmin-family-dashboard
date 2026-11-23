import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { render, screen, waitFor } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { MemoryRouter } from "react-router"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import Setup from "./Setup"

const apiPost = vi.fn()
const fetchMe = vi.fn()
vi.mock("@/lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api")>()
  return {
    ...actual,
    apiPost: (...args: unknown[]) => apiPost(...args),
    fetchMe: () => fetchMe(),
  }
})

beforeEach(async () => {
  const { ApiError } = await import("@/lib/api")
  fetchMe.mockRejectedValue(new ApiError(401, "Not authenticated"))
})

function renderSetup() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <Setup />
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

afterEach(() => vi.clearAllMocks())

describe("Setup wizard", () => {
  it("creates the account then asks for Garmin credentials", async () => {
    apiPost.mockResolvedValueOnce({ id: 1, username: "alice" })
    renderSetup()
    await userEvent.type(await screen.findByLabelText(/^username/i), "alice")
    await userEvent.type(screen.getByLabelText(/^password/i), "pw123456")
    await userEvent.click(screen.getByRole("button", { name: /continue/i }))

    await waitFor(() =>
      expect(apiPost).toHaveBeenCalledWith(
        "/api/setup/account",
        expect.objectContaining({ username: "alice" }),
      ),
    )
    expect(await screen.findByLabelText(/garmin email/i)).toBeInTheDocument()
  })

  it("shows the MFA step only when Garmin asks for a code", async () => {
    apiPost
      .mockResolvedValueOnce({ id: 1, username: "alice" })
      .mockResolvedValueOnce({ status: "mfa_required" })
    renderSetup()
    await userEvent.type(await screen.findByLabelText(/^username/i), "alice")
    await userEvent.type(screen.getByLabelText(/^password/i), "pw123456")
    await userEvent.click(screen.getByRole("button", { name: /continue/i }))

    await userEvent.type(await screen.findByLabelText(/garmin email/i), "a@b.com")
    await userEvent.type(screen.getByLabelText(/garmin password/i), "garmin-pw")
    await userEvent.click(screen.getByRole("button", { name: /link/i }))

    expect(await screen.findByLabelText(/verification code/i)).toBeInTheDocument()
  })

  it("shows the API error message when linking fails", async () => {
    const { ApiError } = await import("@/lib/api")
    apiPost
      .mockResolvedValueOnce({ id: 1, username: "alice" })
      .mockRejectedValueOnce(new ApiError(400, "Invalid Garmin credentials"))
    renderSetup()
    await userEvent.type(await screen.findByLabelText(/^username/i), "alice")
    await userEvent.type(screen.getByLabelText(/^password/i), "pw123456")
    await userEvent.click(screen.getByRole("button", { name: /continue/i }))
    await userEvent.type(await screen.findByLabelText(/garmin email/i), "a@b.com")
    await userEvent.type(screen.getByLabelText(/garmin password/i), "wrong")
    await userEvent.click(screen.getByRole("button", { name: /link/i }))

    expect(await screen.findByRole("alert")).toHaveTextContent("Invalid Garmin credentials")
  })

  it("skips account creation for a signed-in user reconnecting Garmin", async () => {
    fetchMe.mockResolvedValueOnce({ id: 1, username: "alice", garmin_linked: false })
    apiPost.mockResolvedValueOnce({ status: "linked" })
    renderSetup()

    await userEvent.type(await screen.findByLabelText(/garmin email/i), "a@b.com")
    expect(screen.queryByLabelText(/^username/i)).not.toBeInTheDocument()
    await userEvent.type(screen.getByLabelText(/garmin password/i), "garmin-pw")
    await userEvent.click(screen.getByRole("button", { name: /link/i }))

    await waitFor(() =>
      expect(apiPost).toHaveBeenCalledWith("/api/setup/garmin", {
        email: "a@b.com",
        password: "garmin-pw",
      }),
    )
    expect(apiPost).not.toHaveBeenCalledWith("/api/setup/account", expect.anything())
  })
})
