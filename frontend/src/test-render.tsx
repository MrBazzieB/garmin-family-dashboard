import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { render } from "@testing-library/react"
import type { ReactNode } from "react"
import { MemoryRouter, useLocation } from "react-router"
import { ThemeProvider } from "@/lib/theme"

function Where() {
  const { pathname, search } = useLocation()
  return <div data-testid="location">{pathname + search}</div>
}

// What every page needs around it, plus the current URL for tests to read.
export function renderPage(page: ReactNode, url = "/") {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const view = render(
    <QueryClientProvider client={client}>
      <ThemeProvider>
        <MemoryRouter initialEntries={[url]}>
          {page}
          <Where />
        </MemoryRouter>
      </ThemeProvider>
    </QueryClientProvider>,
  )
  return { ...view, client }
}
