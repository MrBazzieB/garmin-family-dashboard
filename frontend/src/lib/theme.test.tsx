/**
 * Theme invariant: ThemeProvider must apply BOTH data-theme="dark" on <html> AND
 * the .dark class on <html> together, or leave both unset. They are not redundant:
 * shadcn component tokens (button, card, input) key off the .dark class, while the
 * project's own palette tokens (--color-surface, --color-ink, etc.) key off
 * data-theme. Updating only one leaves the UI half-themed — shadcn components
 * stay light while the page background goes dark, or vice versa.
 */
import { render, screen } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { afterEach, describe, expect, it } from "vitest"
import { ThemeProvider, useTheme } from "./theme"

function ThemeProbe() {
  const { theme, toggle } = useTheme()
  return (
    <>
      <span data-testid="current-theme">{theme}</span>
      <button onClick={toggle}>toggle</button>
    </>
  )
}

function cleanup() {
  delete document.documentElement.dataset.theme
  document.documentElement.classList.remove("dark")
  localStorage.removeItem("theme")
}

afterEach(cleanup)

describe("ThemeProvider", () => {
  it("starts light and applies both mechanisms together on toggle", async () => {
    const user = userEvent.setup()
    render(
      <ThemeProvider>
        <ThemeProbe />
      </ThemeProvider>,
    )

    // Initial light state
    expect(document.documentElement.dataset.theme).toBe("light")
    expect(document.documentElement.classList.contains("dark")).toBe(false)
    expect(screen.getByTestId("current-theme").textContent).toBe("light")

    // Toggle to dark — both mechanisms must move
    await user.click(screen.getByRole("button", { name: "toggle" }))
    expect(document.documentElement.dataset.theme).toBe("dark")
    expect(document.documentElement.classList.contains("dark")).toBe(true)
    expect(localStorage.getItem("theme")).toBe("dark")

    // Toggle back to light — both mechanisms must reset
    await user.click(screen.getByRole("button", { name: "toggle" }))
    expect(document.documentElement.dataset.theme).toBe("light")
    expect(document.documentElement.classList.contains("dark")).toBe(false)
    expect(localStorage.getItem("theme")).toBe("light")
  })

  it("applies both data-theme and .dark class on first render when localStorage is dark", () => {
    localStorage.setItem("theme", "dark")
    render(
      <ThemeProvider>
        <ThemeProbe />
      </ThemeProvider>,
    )
    // Returning visitor: both mechanisms must be active without a toggle
    expect(document.documentElement.dataset.theme).toBe("dark")
    expect(document.documentElement.classList.contains("dark")).toBe(true)
    expect(screen.getByTestId("current-theme").textContent).toBe("dark")
  })

  it("treats a junk localStorage value as light to avoid a broken half-themed palette", () => {
    localStorage.setItem("theme", "blah")
    render(
      <ThemeProvider>
        <ThemeProbe />
      </ThemeProvider>,
    )
    expect(document.documentElement.dataset.theme).toBe("light")
    expect(document.documentElement.classList.contains("dark")).toBe(false)
    expect(screen.getByTestId("current-theme").textContent).toBe("light")
  })
})
