import type { components } from "@/lib/api.gen"

export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
    this.name = "ApiError"
  }
}

function messageFrom(body: unknown): string {
  if (body && typeof body === "object" && "detail" in body) {
    const detail = (body as { detail: unknown }).detail
    if (typeof detail === "string") return detail
    if (Array.isArray(detail)) {
      return detail.map((d) => (d as { msg?: string }).msg ?? "Invalid input").join("; ")
    }
  }
  return "Request failed"
}

// Endpoints whose 401 is an answer rather than an expired session: a wrong
// password, and the "who is signed in" probe the app gate turns into /login
// or /setup itself.
const AUTH_PROBES = ["/api/auth/login", "/api/auth/me"]
const unauthorizedListeners = new Set<() => void>()

// Every request crosses request(), so this hears every 401 (bar AUTH_PROBES),
// whether it came from a query, a mutation, or a plain await. Returns the
// unsubscribe.
export function onUnauthorized(listener: () => void): () => void {
  unauthorizedListeners.add(listener)
  return () => {
    unauthorizedListeners.delete(listener)
  }
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const response = await fetch(path, { credentials: "include", ...init })
  const body = await response.json().catch(() => null)
  if (!response.ok) {
    if (response.status === 401 && !AUTH_PROBES.includes(path.split("?")[0])) {
      unauthorizedListeners.forEach((listener) => listener())
    }
    throw new ApiError(response.status, messageFrom(body))
  }
  return body as T
}

export function apiGet<T>(path: string): Promise<T> {
  return request<T>(path)
}

export function apiPost<T>(path: string, body?: unknown): Promise<T> {
  return request<T>(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  })
}

export function apiPatch<T>(path: string, body: unknown): Promise<T> {
  return request<T>(path, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  })
}

export function apiPut<T>(path: string, body: unknown): Promise<T> {
  return request<T>(path, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  })
}

export function apiDelete<T>(path: string): Promise<T> {
  return request<T>(path, { method: "DELETE" })
}

// Response and request types come from the generated OpenAPI schema
// (`npm run gen:api`). Narrow overrides only a field the backend passes through
// untyped (Garmin's raw JSON); each override must stay assignable to the
// schema's field, so a backend change still breaks the type-check.
type Schema = components["schemas"]
type Narrow<T, N extends { [K in keyof N]: K extends keyof T ? T[K] : never }> = Omit<T, keyof N> & N

export type User = Schema["UserResponse"]

export type SeriesPoint = Schema["SeriesPoint"]
export type Series = Schema["Series"]
export type MetricInfo = Schema["MetricInfo"]
export type ChartSpec = Schema["ChartSpec"]
export type Summary = Schema["SummaryResponse"]
export type Activity = Schema["ActivityItem"]

export const fetchMe = () => apiGet<User>("/api/auth/me")
export const fetchSummary = () => apiGet<Summary>("/api/metrics/summary")
export const fetchSeries = (spec: ChartSpec) =>
  apiPost<Schema["SeriesResponse"]>("/api/metrics/series", spec)
export const fetchActivities = (limit = 20) =>
  apiGet<Schema["ActivitiesResponse"]>(`/api/metrics/activities?limit=${limit}`)
export const fetchSetupStatus = () => apiGet<Schema["SetupStatus"]>("/api/setup/status")
export const login = (username: string, password: string) =>
  apiPost<User>("/api/auth/login", { username, password } satisfies Schema["LoginRequest"])
export const logout = () => apiPost<{ ok: boolean }>("/api/auth/logout")
export const runSync = () => apiPost<SyncStatus>("/api/sync")

export type GearItem = Schema["GearItem"]

export const fetchGear = () => apiGet<Schema["GearResponse"]>("/api/gear")

export type RaceEvent = Schema["RaceEvent"]

export const fetchRaces = () => apiGet<Schema["RacesResponse"]>("/api/races")

export type SplitRow = Schema["SplitRow"]
export type ZoneRow = Schema["ZoneRow"]
export type ActivityWeather = Schema["Weather"]
export type GearRef = Schema["GearRef"]

// Garmin's raw exercise-set JSON, passed through untyped by the backend.
export type ExerciseSet = {
  exercises: { category: string | null; name: string | null; probability: number | null }[]
  duration: number | null
  repetitionCount: number | null
  weight: number | null
  setType: string | null
}

export type ActivityFull = Schema["ActivitySummary"]
export type ActivityDetail = Narrow<
  Schema["ActivityDetailResponse"],
  { exercise_sets: ExerciseSet[] | null }
>

export const fetchActivityDetail = (id: string) =>
  apiGet<ActivityDetail>(`/api/activities/${encodeURIComponent(id)}`)

export type IntradayPoint = Schema["IntradayPoint"]
export type IntradaySeries = Schema["IntradaySeries"]
export type DayAggregates = Schema["DayAggregates"]
export type DayActivity = Schema["DayActivity"]
export type DayResponse = Schema["DayResponse"]

export const fetchDay = (date: string) =>
  apiPost<DayResponse>("/api/intraday/day", { date } satisfies Schema["IntradaySpec"])
// No UI consumer yet — the /day/:date calendar picker planned for a later milestone will use this.
export const fetchIntradayAvailable = (start: string, end: string) =>
  apiGet<Schema["AvailableResponse"]>(
    `/api/intraday/available?start=${encodeURIComponent(start)}&end=${encodeURIComponent(end)}`,
  )

export type GoalComparison = Schema["GoalSpec"]["comparison"]
export type GoalPeriod = NonNullable<Schema["GoalSpec"]["period"]>
export type GoalPayload = Schema["GoalSpec"]

export type Goal = Schema["GoalOut"]

export const fetchGoals = () => apiGet<{ goals: Goal[] }>("/api/goals")
export const createGoal = (payload: GoalPayload) => apiPost<Goal>("/api/goals", payload)
export const updateGoal = (id: number, patch: Schema["GoalPatch"]) =>
  apiPatch<Goal>(`/api/goals/${id}`, patch)
export const archiveGoal = (id: number) => apiDelete<{ ok: boolean }>(`/api/goals/${id}`)
export const fetchCatalog = () => apiGet<Schema["CatalogResponse"]>("/api/metrics/catalog")

export type CoachSettings = Schema["CoachSettingsOut"]
// The form sends whichever provider is selected (possibly none); the server
// rejects anything outside its enum with a readable 422.
type CoachSettingsBody = Omit<Schema["CoachSettingsIn"], "provider"> & { provider: string }
export const fetchCoachSettings = () => apiGet<CoachSettings>("/api/coach/settings")
export const saveCoachSettings = (body: CoachSettingsBody) =>
  apiPut<CoachSettings>("/api/coach/settings", body)
export const testCoachConnection = (body: CoachSettingsBody) =>
  apiPost<Schema["TestResult"]>("/api/coach/settings/test", body)
export type ChatMessage = Schema["ChatHistoryItem"]
export const fetchCoachChat = () => apiGet<Schema["ChatHistory"]>("/api/coach/chat")
export const sendCoachChat = (message: string, pageContext?: string) =>
  apiPost<Schema["ChatOut"]>("/api/coach/chat", {
    message,
    ...(pageContext ? { page_context: pageContext } : {}),
  } satisfies Schema["ChatIn"])
export const clearCoachChat = () => apiDelete<{ ok: boolean }>("/api/coach/chat")
export const explainChart = (spec: ChartSpec) =>
  apiPost<Schema["ExplainOut"]>("/api/coach/explain", spec)

export type Memory = Schema["MemoryOut"]
export type Profile = Schema["ProfileOut"]
export const fetchProfile = () => apiGet<Profile>("/api/coach/profile")
// Starts a background build: answers 202 with the profile, generating: true.
export const generateProfile = () => apiPost<Profile>("/api/coach/profile/generate")
export const saveProfile = (body: Schema["ProfileIn"]) =>
  apiPut<Profile>("/api/coach/profile", body)
export const deleteMemory = (id: number) =>
  apiDelete<{ ok: boolean }>(`/api/coach/profile/memories/${id}`)

export type DashboardChart = Schema["DashboardChart"]
export type DashboardListItem = Schema["DashboardListItem"]
export type Dashboard = Schema["DashboardOut"]

export const fetchDashboards = () => apiGet<Schema["DashboardsResponse"]>("/api/dashboards")
export const createDashboard = (name: string) =>
  apiPost<Dashboard>("/api/dashboards", { name, charts: [] } satisfies Schema["DashboardIn"])
export const fetchDashboard = (id: string) =>
  apiGet<Dashboard>(`/api/dashboards/${encodeURIComponent(id)}`)
export const updateDashboard = (id: number, body: Required<Schema["DashboardIn"]>) =>
  apiPut<Dashboard>(`/api/dashboards/${id}`, body)
export const deleteDashboard = (id: number) =>
  apiDelete<{ ok: boolean }>(`/api/dashboards/${id}`)

export type BuildChartResult = Schema["BuildChartOut"]

export const buildChart = (prompt: string) =>
  apiPost<BuildChartResult>("/api/coach/build-chart", { prompt } satisfies Schema["BuildChartIn"])

export type LayoutCard = Schema["BuiltinCard"] | Schema["CustomCard"]

export const fetchLayout = () => apiGet<Schema["Layout"]>("/api/dashboard-layout")
export const saveLayout = (cards: LayoutCard[]) =>
  apiPut<Schema["Layout"]>("/api/dashboard-layout", { cards } satisfies Schema["Layout"])

export type PlanState = Schema["PlanOut"]["state"]

export type PlanGoal = Schema["GoalSummary"]
export type PlanTarget = Schema["TargetOut"]
export type PlanWeek = Schema["WeekOut"]
export type PlanListItem = Schema["PlanListItem"]
export type Plan = Schema["PlanOut"]

export const fetchPlans = () => apiGet<{ plans: PlanListItem[] }>("/api/plans")
export const fetchPlan = (id: string) =>
  apiGet<Plan>(`/api/plans/${encodeURIComponent(id)}`)
export const acceptPlan = (id: number) => apiPost<Plan>(`/api/plans/${id}/accept`)
export const setPlanState = (id: number, state: Schema["StateIn"]["state"]) =>
  apiPost<Plan>(`/api/plans/${id}/state`, { state } satisfies Schema["StateIn"])
export const deletePlan = (id: number) => apiDelete<{ ok: boolean }>(`/api/plans/${id}`)
export const suggestWorkouts = (id: number, week: number) =>
  apiPost<Schema["SuggestOut"]>(`/api/plans/${id}/suggest-workouts?week=${week}`)

export type SyncStatus = Schema["SyncStatus"]
export const fetchSyncStatus = () => apiGet<SyncStatus>("/api/sync")
// Starts a sync only if the last one is old; answers with the status either way.
export const syncIfStale = () => apiPost<SyncStatus>("/api/sync?only_if_stale=true")

export type Sport = Schema["LoggedActivity"]["sport"]
export type LoggedActivity = Schema["LoggedActivity"]
export type ActivityTotals = Schema["Totals"]
export type Track = Schema["Track"]
export type ActivitySort = "newest" | "longest" | "farthest" | "hardest"
export type ActivityFilters = { sport?: Sport; q?: string; start?: string; end?: string; sort?: ActivitySort }

export const fetchActivityLog = (filters: ActivityFilters, offset: number, limit = 50) => {
  const params = new URLSearchParams({ limit: String(limit), offset: String(offset) })
  for (const [key, value] of Object.entries(filters)) {
    if (value) params.set(key, value)
  }
  return apiGet<Schema["ActivityLogResponse"]>(`/api/activities?${params}`)
}

export type Today = Schema["Today"]
export type Signal = Schema["Signal"]
export type Fitness = Schema["Fitness"]
export type PersonalRecord = Schema["Record"]
export type Records = Schema["RecordsResponse"]
export type Relation = Schema["Relation"]
export type Year = Schema["Year"]

export const fetchToday = () => apiGet<Today>("/api/insights/today")
export const fetchFitness = (days: number) => apiGet<Fitness>(`/api/insights/fitness?days=${days}`)
export const fetchRecords = () => apiGet<Records>("/api/insights/records")
export const fetchRelation = (spec: Schema["RelateSpec"]) =>
  apiPost<Relation>("/api/insights/relate", spec)
export const fetchYear = (year: number) => apiGet<Year>(`/api/insights/year/${year}`)

export type JournalEntry = Schema["Entry"]
export type Journal = Schema["JournalResponse"]
export type TagImpact = Schema["TagImpact"]

export const fetchJournal = (days = 30) => apiGet<Journal>(`/api/journal?days=${days}`)
export const fetchJournalImpact = () => apiGet<Schema["ImpactResponse"]>("/api/journal/impact")
// Changes only the fields given; the rest of the day's entry stays.
export type JournalChanges = Schema["EntryIn"]
export const saveJournalEntry = (day: string, changes: JournalChanges) =>
  apiPatch<JournalEntry>(`/api/journal/${day}`, changes)

export type Family = Schema["FamilyResponse"]
export type FamilyMember = Schema["Member"]
export type FamilyChallenge = Schema["Challenge"]
export type FamilyFeedItem = Schema["FeedItem"]
export type SharingCategory = Family["sharing"][number]
export type ChallengeSpec = Schema["ChallengeSpec"]

export const fetchFamily = () => apiGet<Family>("/api/family")
// Brings every member whose data is old up to date; answers right away.
export const refreshFamily = () => apiPost<Family>("/api/family/refresh")
export const setFamilySharing = (categories: SharingCategory[]) =>
  apiPut<Family>("/api/family/sharing", { categories } satisfies Schema["SharingIn"])
export const createInvite = (toFamily: boolean) =>
  apiPost<Schema["InviteOut"]>("/api/family/invite", { to_family: toFamily } satisfies Schema["InviteIn"])
export const lookUpInvite = (code: string) =>
  apiPost<Schema["InviteInfo"]>("/api/family/invite/lookup", { code } satisfies Schema["CodeIn"])
export const joinFamily = (code: string) =>
  apiPost<Family>("/api/family/join", { code } satisfies Schema["CodeIn"])
export const leaveFamily = () => apiPost<Family>("/api/family/leave")
export const cheerWorkout = (ownerId: number, activityId: string, on: boolean) =>
  apiPut<Family>(`/api/family/cheers/${ownerId}/${encodeURIComponent(activityId)}`, { on })
export const createChallenge = (spec: ChallengeSpec) => apiPost<Family>("/api/family/challenges", spec)
export const enterChallenge = (id: number, on: boolean) =>
  apiPut<Family>(`/api/family/challenges/${id}/entry`, { on })
export const deleteChallenge = (id: number) => apiDelete<Family>(`/api/family/challenges/${id}`)

export const changePassword = (current: string, next: string) =>
  apiPost<{ ok: boolean }>("/api/account/password", {
    current_password: current,
    new_password: next,
  } satisfies Schema["PasswordIn"])
export const signOutOthers = () => apiPost<Schema["SessionsEnded"]>("/api/account/sign-out-others")
export const deleteAccount = (password: string) =>
  apiPost<{ ok: boolean }>("/api/account/delete", { password } satisfies Schema["ConfirmIn"])
export const EXPORT_URL = "/api/account/export"
