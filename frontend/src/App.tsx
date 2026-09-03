import { QueryClient, QueryClientProvider, useQuery } from "@tanstack/react-query"
import { BrowserRouter, Navigate, Route, Routes } from "react-router"
import ActivityDetail from "@/pages/ActivityDetail"
import Coach from "@/pages/Coach"
import DataExplorer from "@/pages/DataExplorer"
import DayDetail from "@/pages/DayDetail"
import Dashboard from "@/pages/Dashboard"
import Dashboards from "@/pages/Dashboards"
import PlanDetail from "@/pages/PlanDetail"
import Plans from "@/pages/Plans"
import Profile from "@/pages/Profile"
import SavedDashboard from "@/pages/SavedDashboard"
import Login from "@/pages/Login"
import Settings from "@/pages/Settings"
import Setup from "@/pages/Setup"
import { BottomNav } from "@/components/BottomNav"
import { CoachPopup } from "@/components/CoachPopup"
import { fetchMe, fetchSetupStatus } from "@/lib/api"
import { ThemeProvider } from "@/lib/theme"

const queryClient = new QueryClient({
  defaultOptions: { queries: { retry: false, staleTime: 60_000 } },
})

function Gate() {
  const setup = useQuery({ queryKey: ["setup"], queryFn: fetchSetupStatus })
  const me = useQuery({ queryKey: ["me"], queryFn: fetchMe, retry: false })

  if (setup.isLoading || me.isLoading) return null
  if (setup.data?.needs_setup) return <Navigate to="/setup" replace />
  if (me.isError) return <Navigate to="/login" replace />
  return <Dashboard user={me.data!} />
}

export default function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <ThemeProvider>
        <BrowserRouter>
          <Routes>
            <Route path="/login" element={<Login />} />
            <Route path="/setup" element={<Setup />} />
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
          <CoachPopup />
          <BottomNav />
        </BrowserRouter>
      </ThemeProvider>
    </QueryClientProvider>
  )
}
