// Builds the short "what the user is looking at" string sent with popup
// messages. Prompt context only — the backend never persists it. Returns
// null on pages with nothing useful to say.
export function pageContext(pathname: string, search: string): string | null {
  const params = new URLSearchParams(search)
  const activity = pathname.match(/^\/activity\/([^/]+)$/)
  if (activity) return clip(`Viewing activity ${activity[1]}`)
  const day = pathname.match(/^\/day\/(\d{4}-\d{2}-\d{2})$/)
  if (day) return clip(`Viewing the day view for ${day[1]}`)
  const saved = pathname.match(/^\/dashboards\/(\d+)$/)
  if (saved) return clip(`Viewing saved dashboard ${saved[1]}`)
  const detail = params.get("detail")
  if (pathname === "/" && detail) {
    const range = params.get("range") ?? "30d"
    return clip(`Viewing a ${detail} chart, range ${range}`)
  }
  return null
}

function clip(value: string): string {
  return value.slice(0, 500)
}
