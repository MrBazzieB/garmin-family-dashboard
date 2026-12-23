import { screen, waitFor } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { afterEach, describe, expect, it, vi } from "vitest"
import {
  cheerWorkout,
  createChallenge,
  createInvite,
  fetchFamily,
  refreshFamily,
  leaveFamily,
  setFamilySharing,
  type Family as FamilyData,
} from "@/lib/api"
import { renderPage } from "@/test-render"
import Family from "./Family"

vi.mock("@/lib/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api")>()),
  refreshFamily: vi.fn(),
  fetchFamily: vi.fn(),
  setFamilySharing: vi.fn(),
  createInvite: vi.fn(),
  leaveFamily: vi.fn(),
  cheerWorkout: vi.fn(),
  createChallenge: vi.fn(),
  fetchMe: vi.fn(async () => ({ id: 1, username: "ann" })),
  fetchCoachSettings: vi.fn(async () => ({ configured: false })),
  syncIfStale: vi.fn(async () => ({ running: false })),
}))

const alone: FamilyData = {
  in_family: false,
  refreshing: false,
  sharing: [],
  members: [],
  challenges: [],
  feed: [],
  challenge_metrics: [{ name: "steps", label: "Steps", unit: "steps" }],
}

const pair: FamilyData = {
  ...alone,
  in_family: true,
  sharing: ["movement"],
  members: [
    {
      user_id: 1,
      name: "Ann",
      is_me: true,
      movement: { steps_today: 4200, step_goal: 10000, steps_this_week: 24200, streak: 3, days: [] },
      workouts: null,
      sleep: null,
      recovery: null,
    },
    { user_id: 2, name: "Ben", is_me: false, movement: null, workouts: null, sleep: null, recovery: null },
  ],
  feed: [
    {
      owner_id: 2,
      owner_name: "Ben",
      activity_id: "b1",
      is_mine: false,
      name: "Sunday ride",
      sport: "ride",
      date: "2026-12-20",
      start_time_local: null,
      duration_seconds: 7200,
      distance_m: 50000,
      cheers: [],
      cheered_by_me: false,
    },
  ],
}

afterEach(() => vi.clearAllMocks())

describe("Family", () => {
  it("explains itself before there is a family", async () => {
    vi.mocked(refreshFamily).mockResolvedValue(alone)
    renderPage(<Family />, "/family")
    expect(await screen.findByRole("button", { name: /Invite to your family/ })).toBeInTheDocument()
    expect(screen.queryByText("What you share")).toBeNull()
  })

  it("puts the invite code in the link's fragment, which browsers never send", async () => {
    vi.mocked(refreshFamily).mockResolvedValue(alone)
    vi.mocked(createInvite).mockResolvedValue({ code: "c0de" })
    renderPage(<Family />, "/family")
    await userEvent.click(await screen.findByRole("button", { name: /Invite to your family/ }))
    expect(await screen.findByLabelText("Invite link")).toHaveValue(`${location.origin}/join#c0de`)
    expect(createInvite).toHaveBeenCalledWith(true)
  })

  it("shows what a member shares, and says so when that is nothing", async () => {
    vi.mocked(refreshFamily).mockResolvedValue(pair)
    renderPage(<Family />, "/family")
    expect(await screen.findByText("4,200")).toBeInTheDocument()
    expect(screen.getByText("Not sharing anything yet.")).toBeInTheDocument()
  })

  it("follows along while someone's data is being fetched", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    vi.mocked(refreshFamily).mockResolvedValue({ ...pair, refreshing: true })
    const [ann, ben] = pair.members
    const walked = { ...ann, movement: { ...ann.movement!, steps_today: 5100 } }
    vi.mocked(fetchFamily).mockResolvedValue({ ...pair, members: [walked, ben] })
    renderPage(<Family />, "/family")
    await screen.findByText("4,200")
    await vi.advanceTimersByTimeAsync(3100)
    expect(await screen.findByText("5,100")).toBeInTheDocument()
    await vi.advanceTimersByTimeAsync(20_000)
    expect(fetchFamily).toHaveBeenCalledTimes(1)
    expect(refreshFamily).toHaveBeenCalledTimes(1)
    vi.useRealTimers()
  })

  it("switches one category without touching the others", async () => {
    vi.mocked(refreshFamily).mockResolvedValue(pair)
    vi.mocked(setFamilySharing).mockResolvedValue({ ...pair, sharing: ["movement", "sleep"] })
    renderPage(<Family />, "/family")
    const sleep = await screen.findByRole("button", { name: "Sleep" })
    expect(sleep).toHaveAttribute("aria-pressed", "false")
    await userEvent.click(sleep)
    expect(vi.mocked(setFamilySharing).mock.calls[0][0]).toEqual(["movement", "sleep"])
    await waitFor(() => expect(sleep).toHaveAttribute("aria-pressed", "true"))
  })

  it("cheers a workout, and doesn't link to someone else's activity", async () => {
    vi.mocked(refreshFamily).mockResolvedValue(pair)
    vi.mocked(cheerWorkout).mockResolvedValue({
      ...pair,
      feed: [{ ...pair.feed[0], cheers: ["Ann"], cheered_by_me: true }],
    })
    renderPage(<Family />, "/family")
    await screen.findByText(/Sunday ride/)
    expect(screen.queryByRole("link", { name: /Sunday ride/ })).toBeNull()
    await userEvent.click(screen.getByRole("button", { name: "Cheer" }))
    expect(cheerWorkout).toHaveBeenCalledWith(2, "b1", true)
    expect(await screen.findByText("Cheered by Ann")).toBeInTheDocument()
  })

  it("starts a shared challenge with its target", async () => {
    vi.mocked(refreshFamily).mockResolvedValue(pair)
    vi.mocked(createChallenge).mockResolvedValue(pair)
    renderPage(<Family />, "/family")
    await userEvent.click(await screen.findByRole("button", { name: "New challenge" }))
    await userEvent.type(screen.getByLabelText("Name"), "Holiday steps")
    await userEvent.selectOptions(screen.getByLabelText("How it works"), "together")
    await userEvent.type(screen.getByLabelText("Target (steps)"), "200000")
    await userEvent.click(screen.getByRole("button", { name: "Start challenge" }))
    expect(vi.mocked(createChallenge).mock.calls[0][0]).toMatchObject({
      name: "Holiday steps",
      metric: "steps",
      mode: "together",
      target: 200000,
    })
    await waitFor(() => expect(screen.queryByLabelText("Name")).toBeNull())
  })

  it("calls a tie a tie", async () => {
    const entrant = { user_id: 1, name: "Ann", is_me: true, total: 20 }
    vi.mocked(refreshFamily).mockResolvedValue({
      ...pair,
      challenges: [
        {
          id: 1,
          name: "Stairs",
          metric: "floors_climbed",
          label: "Floors climbed",
          unit: "floors",
          mode: "race",
          target: null,
          start_date: "2026-12-14",
          end_date: "2026-12-20",
          status: "finished",
          days_left: 0,
          entrants: [entrant, { ...entrant, user_id: 2, name: "Ben", is_me: false }],
          total: 40,
          joined: true,
          mine: true,
        },
      ],
    })
    renderPage(<Family />, "/family")
    expect(await screen.findByText("A tie: You and Ben")).toBeInTheDocument()
    expect(screen.queryByText(/won/)).toBeNull()
  })

  it("asks before leaving", async () => {
    vi.mocked(refreshFamily).mockResolvedValue(pair)
    vi.mocked(leaveFamily).mockResolvedValue(alone)
    renderPage(<Family />, "/family")
    await userEvent.click(await screen.findByRole("button", { name: "Leave family" }))
    expect(leaveFamily).not.toHaveBeenCalled()
    await userEvent.click(screen.getByRole("button", { name: "Leave" }))
    expect(await screen.findByRole("button", { name: /Invite to your family/ })).toBeInTheDocument()
  })

  it("shows only the board on a wall display", async () => {
    vi.mocked(refreshFamily).mockResolvedValue(pair)
    renderPage(<Family />, "/family?wall=1")
    expect(await screen.findByText("4,200")).toBeInTheDocument()
    for (const gone of ["What you share", "Menu", "Cheer", "New challenge"]) {
      expect(screen.queryByText(gone)).toBeNull()
    }
    await userEvent.click(screen.getByRole("button", { name: "Leave wall display" }))
    expect(await screen.findByText("What you share")).toBeInTheDocument()
  })
})
