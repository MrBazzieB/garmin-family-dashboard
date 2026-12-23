import { screen } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { ApiError, fetchMe, joinFamily, lookUpInvite, type Family, type User } from "@/lib/api"
import { pendingInvite } from "@/lib/invite"
import { renderPage } from "@/test-render"
import Join from "./Join"

vi.mock("@/lib/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api")>()),
  fetchMe: vi.fn(),
  lookUpInvite: vi.fn(),
  joinFamily: vi.fn(),
}))

beforeEach(() => {
  sessionStorage.clear()
  location.hash = "#c0de"
})
afterEach(() => vi.clearAllMocks())

describe("Join", () => {
  it("lets a signed-in person join", async () => {
    vi.mocked(lookUpInvite).mockResolvedValue({ invited_by: "Ann", to_family: true })
    vi.mocked(fetchMe).mockResolvedValue({ id: 2, username: "ben", display_name: "Ben" } as User)
    vi.mocked(joinFamily).mockResolvedValue({ in_family: true } as Family)
    renderPage(<Join />, "/join")
    expect(await screen.findByText("Ann invited you to their family")).toBeInTheDocument()
    // Out of the address bar, so it isn't left in history or a screenshot.
    expect(location.hash).toBe("")
    await userEvent.click(screen.getByRole("button", { name: "Join as Ben" }))
    expect(joinFamily).toHaveBeenCalledWith("c0de")
    expect(await screen.findByText("/family")).toBeInTheDocument()
    expect(pendingInvite()).toBeNull()
  })

  it("keeps the code for someone who has to sign up or sign in first", async () => {
    vi.mocked(lookUpInvite).mockResolvedValue({ invited_by: "Ann", to_family: true })
    vi.mocked(fetchMe).mockRejectedValue(new ApiError(401, "Not authenticated"))
    renderPage(<Join />, "/join")
    expect(await screen.findByRole("link", { name: "Create an account" })).toHaveAttribute("href", "/setup")
    expect(screen.getByRole("link", { name: "I already have one" })).toHaveAttribute("href", "/login")
    expect(pendingInvite()).toBe("c0de")
  })

  it("offers a friend an account, not the family", async () => {
    vi.mocked(lookUpInvite).mockResolvedValue({ invited_by: "Ann", to_family: false })
    vi.mocked(fetchMe).mockRejectedValue(new ApiError(401, "Not authenticated"))
    renderPage(<Join />, "/join")
    expect(await screen.findByText("Ann invited you to use this dashboard")).toBeInTheDocument()
    expect(screen.getByText(/Nobody else can see it/)).toBeInTheDocument()
    expect(screen.getByRole("link", { name: "Create an account" })).toBeInTheDocument()
    expect(screen.queryByText(/family/)).toBeNull()
  })

  it("doesn't offer someone with an account a link they can't use", async () => {
    vi.mocked(lookUpInvite).mockResolvedValue({ invited_by: "Ann", to_family: false })
    vi.mocked(fetchMe).mockResolvedValue({ id: 2, username: "ben", display_name: "Ben" } as User)
    renderPage(<Join />, "/join")
    expect(await screen.findByText(/already signed in as Ben/)).toBeInTheDocument()
    expect(screen.queryByRole("button", { name: /Join/ })).toBeNull()
  })

  it("says so when the link is spent", async () => {
    vi.mocked(lookUpInvite).mockRejectedValue(new ApiError(404, "expired"))
    vi.mocked(fetchMe).mockRejectedValue(new ApiError(401, "Not authenticated"))
    renderPage(<Join />, "/join")
    expect(await screen.findByText("This invite doesn't work")).toBeInTheDocument()
    expect(screen.queryByRole("link", { name: "Create an account" })).toBeNull()
    // Kept, it would sink an ordinary sign-up later in this tab.
    expect(pendingInvite()).toBeNull()
  })
})
