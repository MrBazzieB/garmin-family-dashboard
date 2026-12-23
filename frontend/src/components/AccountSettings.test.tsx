import { screen } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { afterEach, describe, expect, it, vi } from "vitest"
import { ApiError, changePassword, createInvite, deleteAccount } from "@/lib/api"
import { renderPage } from "@/test-render"
import { AccountSettings } from "./AccountSettings"

vi.mock("@/lib/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api")>()),
  fetchMe: vi.fn(async () => ({ id: 1, username: "ann" })),
  changePassword: vi.fn(),
  deleteAccount: vi.fn(),
  createInvite: vi.fn(),
}))

afterEach(() => vi.clearAllMocks())

describe("AccountSettings", () => {
  it("changes the password and clears the fields", async () => {
    vi.mocked(changePassword).mockResolvedValue({ ok: true })
    renderPage(<AccountSettings />)
    await userEvent.type(screen.getByLabelText("Current password"), "old-one-1")
    await userEvent.type(screen.getByLabelText("New password"), "new-one-22")
    await userEvent.click(screen.getByRole("button", { name: "Change password" }))
    expect(changePassword).toHaveBeenCalledWith("old-one-1", "new-one-22")
    expect(await screen.findByText(/other devices are signed out/)).toBeInTheDocument()
    expect(screen.getByLabelText("New password")).toHaveValue("")
  })

  it("makes a link that lets someone in without adding them to the family", async () => {
    vi.mocked(createInvite).mockResolvedValue({ code: "c0de" })
    renderPage(<AccountSettings />)
    await userEvent.click(screen.getByRole("button", { name: "Make an invite link" }))
    expect(await screen.findByLabelText("Invite link")).toHaveValue(`${location.origin}/join#c0de`)
    expect(createInvite).toHaveBeenCalledWith(false)
  })

  it("deletes only after a second step with the password", async () => {
    vi.mocked(deleteAccount).mockRejectedValue(new ApiError(403, "That's not your current password"))
    renderPage(<AccountSettings />)
    await userEvent.click(screen.getByRole("button", { name: "Delete my account" }))
    expect(deleteAccount).not.toHaveBeenCalled()
    await userEvent.type(screen.getByLabelText(/to confirm/), "guess")
    await userEvent.click(screen.getByRole("button", { name: "Delete everything" }))
    expect(deleteAccount).toHaveBeenCalledWith("guess")
    expect(await screen.findByRole("alert")).toHaveTextContent("not your current password")
  })
})
