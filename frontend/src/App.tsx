import { QueryClient, QueryClientProvider, useQuery } from "@tanstack/react-query"
import { lazy, Suspense } from "react"
import { BrowserRouter, Navigate, Route, Routes } from "react-router"
import Dashboard from "@/pages/Dashboard"
import Login from "@/pages/Login"
import { BottomNav } from "@/components/BottomNav"
import { Button } from "@/components/ui/button"
import { CoachPopup } from "@/components/CoachPopup"
import { fetchMe, fetchSetupStatus } from "@/lib/api"
import { isApiStatus, RedirectOnUnauthorized } from "@/lib/queryState"
import { SyncWatcher } from "@/lib/sync"
import { ThemeProvider } from "@/lib/theme"

// Only what the first screen needs loads up front; the rest arrives when it is
// first opened.
const Activities = lazy(() => import("@/pages/Activities"))
const ActivityDetail = lazy(() => import("@/pages/ActivityDetail"))
const Coach = lazy(() => import("@/pages/Coach"))
const DataExplorer = lazy(() => import("@/pages/DataExplorer"))
const DayDetail = lazy(() => import("@/pages/DayDetail"))
const Dashboards = lazy(() => import("@/pages/Dashboards"))
const Family = lazy(() => import("@/pages/Family"))
const Insights = lazy(() => import("@/pages/Insights"))
const Join = lazy(() => import("@/pages/Join"))
const Journal = lazy(() => import("@/pages/Journal"))
const PlanDetail = lazy(() => import("@/pages/PlanDetail"))
const Plans = lazy(() => import("@/pages/Plans"))
const Profile = lazy(() => import("@/pages/Profile"))
const SavedDashboard = lazy(() => import("@/pages/SavedDashboard"))
const Settings = lazy(() => import("@/pages/Settings"))
const Setup = lazy(() => import("@/pages/Setup"))
const YearReview = lazy(() => import("@/pages/YearReview"))

const queryClient = new QueryClient({
  defaultOptions: { queries: { retry: false, staleTime: 60_000 } },
})

function Gate() {
  const setup = useQuery({ queryKey: ["setup"], queryFn: fetchSetupStatus })
  const me = useQuery({ queryKey: ["me"], queryFn: fetchMe, retry: false })

  if (setup.isLoading || me.isLoading) return null
  if (setup.data?.needs_setup) return <Navigate to="/setup" replace />
  // Only a 401 means signed out. Any other failure keeps a known identity on
  // the dashboard; with none to show, offer a retry rather than /login, which
  // would see the live session and send the user straight back here.
  if (isApiStatus(me.error, 401) || (!me.data && !me.isError)) {
    return <Navigate to="/login" replace />
  }
  if (me.data) return <Dashboard user={me.data} />
  return (
    <div className="flex min-h-screen flex-col items-center justify-center gap-3 p-4">
      <p role="alert" className="text-sm text-[var(--color-danger)]">
        Couldn't check your sign-in.
      </p>
      <Button variant="outline" onClick={() => me.refetch()} disabled={me.isFetching}>
        Try again
      </Button>
    </div>
  )
}

// The whole route tree, router-agnostic so tests can mount it in a
// MemoryRouter.
export function AppRoutes() {
  return (
    <>
      <RedirectOnUnauthorized />
      <SyncWatcher />
      <Suspense fallback={<div className="min-h-screen" />}>
        <Routes>
          <Route path="/login" element={<Login />} />
          <Route path="/setup" element={<Setup />} />
          <Route path="/join" element={<Join />} />
          <Route path="/activities" element={<Activities />} />
          <Route path="/insights" element={<Insights />} />
          <Route path="/year/:year" element={<YearReview />} />
          <Route path="/journal" element={<Journal />} />
          <Route path="/family" element={<Family />} />
          <Route path="/activity/:id" element={<ActivityDetail />} />
          <Route path="/day/:date" element={<DayDetail />} />
          <Route path="/settings" element={<Settings />} />
          <Route path="/coach" element={<Coach />} />
          <Route path="/profile" element={<Profile />} />
          <Route path="/dashboards" element={<Dashboards />} />
          <Route path="/dashboards/:id" element={<SavedDashboard />} />
          <Route path="/plans" element={<Plans />} />
          <Route path="/plans/:id" element={<PlanDetail />} />
          <Route path="/data" element={<DataExplorer />} />
          <Route path="/" element={<Gate />} />
        </Routes>
      </Suspense>
      <CoachPopup />
      <BottomNav />
    </>
  )
}

export default function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <ThemeProvider>
        <BrowserRouter>
          <AppRoutes />
        </BrowserRouter>
      </ThemeProvider>
    </QueryClientProvider>
  )
}
