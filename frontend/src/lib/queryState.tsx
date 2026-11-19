import { useQueryClient } from "@tanstack/react-query"
import { useEffect, useRef, type ReactNode } from "react"
import { useLocation, useNavigate } from "react-router"
import { ApiError } from "@/lib/api"

export function isApiStatus(error: unknown, status: number): boolean {
  return error instanceof ApiError && error.status === status
}

// Pages where a 401 is the expected answer rather than an expired session.
const PUBLIC_PATHS = ["/login", "/setup"]

// The one place a 401 is handled: any query or mutation that fails with it
// sends the user to /login. Mount once inside the router.
export function RedirectOnUnauthorized() {
  const client = useQueryClient()
  const navigate = useNavigate()
  const { pathname } = useLocation()
  const pathnameRef = useRef(pathname)
  pathnameRef.current = pathname

  useEffect(() => {
    function onError(error: unknown) {
      if (!isApiStatus(error, 401) || PUBLIC_PATHS.includes(pathnameRef.current)) return
      navigate("/login", { replace: true })
    }
    const unsubscribeQueries = client.getQueryCache().subscribe((event) => {
      if (event.type === "updated" && event.action.type === "error") onError(event.action.error)
    })
    const unsubscribeMutations = client.getMutationCache().subscribe((event) => {
      if (event.type === "updated" && event.action.type === "error") onError(event.action.error)
    })
    return () => {
      unsubscribeQueries()
      unsubscribeMutations()
    }
  }, [client, navigate])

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
