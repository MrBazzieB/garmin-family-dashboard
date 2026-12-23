import { useEffect, useRef, type ReactNode } from "react"
import { useLocation, useNavigate } from "react-router"
import { ApiError, onUnauthorized } from "@/lib/api"

export function isApiStatus(error: unknown, status: number): boolean {
  return error instanceof ApiError && error.status === status
}

// Pages where a 401 is the expected answer rather than an expired session.
// They also render the always-mounted coach popup, whose 401s must not
// bounce /login back onto itself.
const PUBLIC_PATHS = ["/login", "/setup", "/join"]

// The one place a 401 is handled: any API request that fails with it sends
// the user to /login. Mount once inside the router.
export function RedirectOnUnauthorized() {
  const navigate = useNavigate()
  const { pathname } = useLocation()
  const pathnameRef = useRef(pathname)
  pathnameRef.current = pathname

  useEffect(
    () =>
      onUnauthorized(() => {
        if (!PUBLIC_PATHS.includes(pathnameRef.current)) navigate("/login", { replace: true })
      }),
    [navigate],
  )

  return null
}

// Renders one query's loading / not-found / error state, or its data. A 401
// renders nothing: RedirectOnUnauthorized is already navigating away.
export function QueryState<T>({
  query,
  loading = null,
  notFound,
  error,
  children,
}: {
  query: { data: T | undefined; error: unknown }
  loading?: ReactNode
  notFound?: ReactNode
  error: ReactNode
  children: (data: T) => ReactNode
}) {
  if (query.error) {
    if (isApiStatus(query.error, 401)) return null
    if (notFound !== undefined && isApiStatus(query.error, 404)) return notFound
    return error
  }
  if (query.data === undefined) return loading
  return children(query.data)
}
