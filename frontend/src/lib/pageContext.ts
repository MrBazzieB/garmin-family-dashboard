import type { DashboardChart } from "@/lib/api"

// Builds the short "what the user is looking at" string sent with popup
// messages. Prompt context only — the backend never persists it. Returns
// null on pages with nothing useful to say. `openChart` is the chart open in
// the drill-down dialog, if any (see useOpenDrillDown).
export function pageContext(
  pathname: string,
  search: string,
  openChart: DashboardChart | null = null,
): string | null {
  const params = new URLSearchParams(search)
  const detail = params.get("detail")
  const chart = detail !== null ? openChart : null
  const activity = pathname.match(/^\/activity\/([^/]+)$/)
  if (activity) return clip(`Viewing activity ${activity[1]}`)
  const day = pathname.match(/^\/day\/(\d{4}-\d{2}-\d{2})$/)
  if (day) return clip(`Viewing the day view for ${day[1]}`)
  if (pathname === "/insights") {
    return "Viewing the insights page: today's briefing, fitness and form, personal bests"
  }
  const year = pathname.match(/^\/year\/(\d{4})$/)
  if (year) return `Viewing the ${year[1]} year in review`
  const saved = pathname.match(/^\/dashboards\/(\d+)$/)
  if (saved) {
    const base = `Viewing saved dashboard ${saved[1]}`
    return clip(chart ? `${base}, ${describeChart(chart)}` : base)
  }
  if (pathname === "/" && chart) return clip(`Viewing ${describeChart(chart)}`)
  // Without the open chart, only a builtin card's metric key is meaningful.
  if (pathname === "/" && detail && !/^custom-\d+$/.test(detail)) {
    const range = params.get("range") ?? "30d"
    return clip(`Viewing a ${detail} chart, range ${range}`)
  }
  return null
}

function describeChart({ title, spec }: DashboardChart): string {
  const metrics = spec.compare_to ? `${spec.metric} vs ${spec.compare_to}` : spec.metric
  const range = spec.range === "custom" ? `${spec.start} to ${spec.end}` : (spec.range ?? "30d")
  return `the "${title}" chart (${metrics}, range ${range})`
}

function clip(value: string): string {
  return value.slice(0, 500)
}
