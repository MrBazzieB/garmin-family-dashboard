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

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const response = await fetch(path, { credentials: "include", ...init })
  const body = await response.json().catch(() => null)
  if (!response.ok) throw new ApiError(response.status, messageFrom(body))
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

export type User = {
  id: number
  username: string
  display_name: string | null
  garmin_linked: boolean
  last_sync_at: string | null
  last_sync_error: string | null
}

export type SeriesPoint = { date: string; value: number | null }
export type Series = { metric: string; label: string; unit: string; points: SeriesPoint[] }
export type MetricInfo = {
  name: string
  label: string
  unit: string
  table: string
  description: string
  category: string
}

export type ChartSpec = {
  metric: string
  compare_to?: string | null
  range?: "7d" | "30d" | "90d" | "1y" | "custom"
  start?: string
  end?: string
  granularity?: "day" | "week"
  chart?: "line" | "bar" | "area" | "stacked_bar"
}

export type Summary = {
  date: string | null
  steps: number | null
  step_goal: number | null
  sleep_hours: number | null
  resting_hr: number | null
  body_battery: number | null
  body_battery_sparkline: SeriesPoint[]
  steps_delta_pct: number | null
  readiness_score: number | null
  readiness_level: string | null
  readiness_feedback: string | null
  vo2_max: number | null
  vo2_max_measured_on: string | null
  hrv_status: string | null
  race_predictions: Record<string, number> | null
}

export type Activity = {
  activity_id: string
  date: string
  start_time_local: string | null
  activity_type: string | null
  name: string | null
  duration_seconds: number | null
  distance_m: number | null
  calories: number | null
  avg_hr: number | null
}

export const fetchMe = () => apiGet<User>("/api/auth/me")
export const fetchSummary = () => apiGet<Summary>("/api/metrics/summary")
export const fetchSeries = (spec: ChartSpec) =>
  apiPost<{ series: Series[] }>("/api/metrics/series", spec)
export const fetchActivities = (limit = 20) =>
  apiGet<{ activities: Activity[] }>(`/api/metrics/activities?limit=${limit}`)
export const fetchSetupStatus = () =>
  apiGet<{ needs_setup: boolean; allow_registration: boolean }>("/api/setup/status")
export const login = (username: string, password: string) =>
  apiPost<User>("/api/auth/login", { username, password })
export const logout = () => apiPost<{ ok: boolean }>("/api/auth/logout")
export const runSync = () =>
  apiPost<{ days: number; activities: number; error: string | null }>("/api/sync")

export type GearItem = {
  gear_uuid: string
  display_name: string | null
  gear_type: string | null
  status: string | null
  date_begin: string | null
  date_end: string | null
  total_distance: number | null
  total_activities: number | null
  maximum_meters: number | null
  needs_replacement: boolean
}

export const fetchGear = () => apiGet<{ gear: GearItem[] }>("/api/gear")

export type RaceEvent = {
  event_id: number
  name: string
  date: string
  location: string | null
  event_type: string | null
  target_value: number | null
  target_unit: string | null
}

export const fetchRaces = () => apiGet<{ races: RaceEvent[] }>("/api/races")

export type SplitRow = {
  split_index: number
  distance_m: number | null
  duration_seconds: number | null
  moving_duration_seconds: number | null
  elevation_gain_m: number | null
  elevation_loss_m: number | null
  avg_speed_mps: number | null
  max_speed_mps: number | null
  avg_hr: number | null
  max_hr: number | null
  avg_power: number | null
  calories: number | null
}

export type ZoneRow = {
  zone_number: number
  secs_in_zone: number | null
  zone_low_boundary: number | null
}

export type ActivityWeather = {
  temp_f: number | null
  apparent_temp_f: number | null
  humidity_pct: number | null
  wind_mph: number | null
  description: string | null
}

export type GearRef = { uuid: string | null; name: string | null }

export type ExerciseSet = {
  exercises: { category: string | null; name: string | null; probability: number | null }[]
  duration: number | null
  repetitionCount: number | null
  weight: number | null
  setType: string | null
}

export type ActivityFull = Activity & {
  max_hr: number | null
  avg_speed_mps: number | null
  elevation_gain_m: number | null
  training_load: number | null
}

export type ActivityDetail = {
  activity: ActivityFull
  splits: SplitRow[]
  hr_zones: ZoneRow[]
  power_zones: ZoneRow[]
  weather: ActivityWeather | null
  exercise_sets: ExerciseSet[] | null
  gear: GearRef[]
}

export const fetchActivityDetail = (id: string) =>
  apiGet<ActivityDetail>(`/api/activities/${encodeURIComponent(id)}`)

export type IntradayPoint = { offset_seconds: number; value: number | null }

export type IntradaySeries = {
  series: string
  label: string
  unit: string
  points: IntradayPoint[]
}

export type DayAggregates = {
  steps: number | null
  resting_hr: number | null
  avg_stress: number | null
  body_battery_high: number | null
  body_battery_low: number | null
  sleep_hours: number | null
  sleep_score: number | null
  readiness_score: number | null
}

export type DayActivity = {
  activity_id: string
  name: string | null
  activity_type: string | null
  start_time_local: string | null
  duration_seconds: number | null
}

export type DayResponse = {
  date: string
  retention_days: number
  aged_out: boolean
  has_intraday: boolean
  series: IntradaySeries[]
  aggregates: DayAggregates
  activities: DayActivity[]
}

export const fetchDay = (date: string) =>
  apiPost<DayResponse>("/api/intraday/day", { date })
// No UI consumer yet — the /day/:date calendar picker planned for a later milestone will use this.
export const fetchIntradayAvailable = (start: string, end: string) =>
  apiGet<{ dates: string[] }>(
    `/api/intraday/available?start=${encodeURIComponent(start)}&end=${encodeURIComponent(end)}`,
  )

export type GoalComparison = "at_least" | "at_most"
export type GoalPeriod = "day" | "week" | "month" | "custom"

export type GoalPayload = {
  metric: string
  target: number
  comparison: GoalComparison
  period: GoalPeriod
  start_date?: string
  end_date?: string
}

export type Goal = {
  id: number
  metric: string
  label: string
  unit: string
  target: number
  comparison: GoalComparison
  period: GoalPeriod
  start_date: string | null
  end_date: string | null
  source: "user" | "coach"
  state: "proposed" | "active"
  created_at: string
  window_start: string | null
  window_end: string | null
  current_value: number | null
  progress_pct: number | null
  achieved: boolean
}

export const fetchGoals = () => apiGet<{ goals: Goal[] }>("/api/goals")
export const createGoal = (payload: GoalPayload) => apiPost<Goal>("/api/goals", payload)
export const updateGoal = (id: number, patch: Partial<GoalPayload> & { state?: "active" }) =>
  apiPatch<Goal>(`/api/goals/${id}`, patch)
export const archiveGoal = (id: number) => apiDelete<{ ok: boolean }>(`/api/goals/${id}`)
export const fetchCatalog = () => apiGet<{ metrics: MetricInfo[] }>("/api/metrics/catalog")

export type CoachSettings = {
  provider: "anthropic" | "openai_compatible" | "local" | null
  api_url: string | null
  model: string | null
  configured: boolean
  thinking?: "disabled" | null
}
export const fetchCoachSettings = () => apiGet<CoachSettings>("/api/coach/settings")
export const saveCoachSettings = (body: {
  provider: string
  api_url: string
  model: string
  api_key?: string
  thinking?: "disabled"
}) => apiPut<CoachSettings>("/api/coach/settings", body)
export const testCoachConnection = (body: {
  provider: string
  api_url: string
  model: string
  api_key?: string
  thinking?: "disabled"
}) => apiPost<{ ok: boolean; error: string | null }>("/api/coach/settings/test", body)
export type ChatMessage = { role: string; content: string; created_at: string }
export const fetchCoachChat = () => apiGet<{ messages: ChatMessage[] }>("/api/coach/chat")
export const sendCoachChat = (message: string, pageContext?: string) =>
  apiPost<{
    reply: string
    proposed_goal_id: number | null
    proposed_plan_id: number | null
    remembered: number
  }>("/api/coach/chat", {
    message,
    ...(pageContext ? { page_context: pageContext } : {}),
  })
export const clearCoachChat = () => apiDelete<{ ok: boolean }>("/api/coach/chat")
export const explainChart = (spec: ChartSpec) =>
  apiPost<{ explanation: string }>("/api/coach/explain", spec)

export type Memory = { id: number; content: string; created_at: string }
export type Profile = {
  ai_text: string | null
  ai_generated_at: string | null
  ai_model: string | null
  user_notes: string | null
  memories: Memory[]
  has_data: boolean
}
export const fetchProfile = () => apiGet<Profile>("/api/coach/profile")
export const generateProfile = () =>
  apiPost<{ ok: boolean; profile: Profile | null; message: string | null }>(
    "/api/coach/profile/generate",
  )
export const saveProfile = (body: { ai_text?: string; user_notes?: string }) =>
  apiPut<Profile>("/api/coach/profile", body)
export const deleteMemory = (id: number) =>
  apiDelete<{ ok: boolean }>(`/api/coach/profile/memories/${id}`)

export type DashboardChart = { title: string; spec: ChartSpec }

export type DashboardListItem = {
  id: number
  name: string
  chart_count: number
  created_at: string
  updated_at: string
}

export type Dashboard = {
  id: number
  name: string
  charts: DashboardChart[]
  created_at: string
  updated_at: string
}

export const fetchDashboards = () =>
  apiGet<{ dashboards: DashboardListItem[] }>("/api/dashboards")
export const createDashboard = (name: string) =>
  apiPost<Dashboard>("/api/dashboards", { name, charts: [] })
export const fetchDashboard = (id: string) =>
  apiGet<Dashboard>(`/api/dashboards/${encodeURIComponent(id)}`)
export const updateDashboard = (id: number, body: { name: string; charts: DashboardChart[] }) =>
  apiPut<Dashboard>(`/api/dashboards/${id}`, body)
export const deleteDashboard = (id: number) =>
  apiDelete<{ ok: boolean }>(`/api/dashboards/${id}`)

export type BuildChartResult = {
  ok: boolean
  title: string | null
  spec: ChartSpec | null
  series: Series[] | null
  message: string | null
}

export const buildChart = (prompt: string) =>
  apiPost<BuildChartResult>("/api/coach/build-chart", { prompt })

export type LayoutCard =
  | { kind: "builtin"; id: string }
  | { kind: "custom"; title: string; spec: ChartSpec }

export const fetchLayout = () =>
  apiGet<{ cards: LayoutCard[] | null }>("/api/dashboard-layout")
export const saveLayout = (cards: LayoutCard[]) =>
  apiPut<{ cards: LayoutCard[] | null }>("/api/dashboard-layout", { cards })

export type PlanState = "proposed" | "active" | "completed" | "abandoned"

export type PlanGoal = {
  id: number
  metric: string
  label: string
  unit: string
  target: number
  comparison: GoalComparison
  period: GoalPeriod
  state: string
}

export type PlanTarget = {
  metric: string
  label: string
  unit: string
  comparison: GoalComparison
  target: number
  actual: number | null
  progress_pct: number | null
  met: boolean | null
}

export type PlanWeek = {
  week: number
  start: string
  end: string
  current: boolean
  targets: PlanTarget[]
}

export type PlanListItem = {
  id: number
  goal_id: number
  name: string
  state: PlanState
  start_date: string
  end_date: string
  weeks: number
  current_week: number | null
  goal: PlanGoal
}

export type Plan = {
  id: number
  goal_id: number
  name: string
  rationale: string | null
  state: PlanState
  start_date: string
  end_date: string
  created_at: string
  current_week: number | null
  goal: PlanGoal
  weeks: PlanWeek[]
}

export const fetchPlans = () => apiGet<{ plans: PlanListItem[] }>("/api/plans")
export const fetchPlan = (id: string) =>
  apiGet<Plan>(`/api/plans/${encodeURIComponent(id)}`)
export const acceptPlan = (id: number) => apiPost<Plan>(`/api/plans/${id}/accept`)
export const setPlanState = (id: number, state: "completed" | "abandoned") =>
  apiPost<Plan>(`/api/plans/${id}/state`, { state })
export const deletePlan = (id: number) => apiDelete<{ ok: boolean }>(`/api/plans/${id}`)
export const suggestWorkouts = (id: number, week: number) =>
  apiPost<{ suggestion: string }>(`/api/plans/${id}/suggest-workouts?week=${week}`)
