import { act, renderHook } from "@testing-library/react"
import type { ReactElement, ReactNode } from "react"
import { MemoryRouter, useLocation } from "react-router"
import { describe, expect, it } from "vitest"
import type { RangePatch } from "@/components/DetailDialog"
import type { ChartSpec } from "@/lib/api"
import { readRange, useDrillDown, useOpenDrillDown, type DrillDownCard } from "@/lib/drillDown"

const CARDS: DrillDownCard[] = [
  { key: "steps", title: "Steps", spec: { metric: "steps", range: "30d", chart: "bar" } },
  { key: "custom-0", title: "My weight", spec: { metric: "weight_kg", range: "90d" } },
]

type DialogProps = { title: string; spec: ChartSpec; onRangeChange: (p: RangePatch) => void; onClose: () => void }

function setup(url: string, cards: DrillDownCard[] = CARDS) {
  const wrapper = ({ children }: { children: ReactNode }) => (
    <MemoryRouter initialEntries={[url]}>{children}</MemoryRouter>
  )
  const hook = renderHook(
    () => ({ drill: useDrillDown(cards), search: useLocation().search, open: useOpenDrillDown() }),
    { wrapper },
  )
  const dialog = () => hook.result.current.drill.dialog as ReactElement<DialogProps> | null
  const params = () => new URLSearchParams(hook.result.current.search)
  return { hook, dialog, params }
}

describe("readRange", () => {
  const fallback: ChartSpec = { metric: "steps", range: "90d" }
  const read = (search: string) => readRange(new URLSearchParams(search), fallback)

  it("accepts presets and well-formed custom ranges", () => {
    expect(read("range=7d")).toEqual({ range: "7d" })
    expect(read("range=custom&start=2026-07-01&end=2026-07-09")).toEqual({
      range: "custom",
      start: "2026-07-01",
      end: "2026-07-09",
    })
  })

  it("degrades invalid values to the card default", () => {
    expect(read("")).toEqual({ range: "90d" })
    expect(read("range=banana")).toEqual({ range: "90d" })
    expect(read("range=custom&start=banana")).toEqual({ range: "90d" })
    expect(read("range=custom&start=2026-07-09&end=2026-07-01")).toEqual({ range: "90d" })
    expect(read("range=custom&start=2026-02-31&end=2026-03-01")).toEqual({ range: "90d" })
  })
})

describe("useDrillDown", () => {
  it("opens nothing without a matching detail key", () => {
    expect(setup("/").dialog()).toBeNull()
    expect(setup("/?detail=custom-5").dialog()).toBeNull()
  })

  it("degrades an invalid URL range to the card's default", () => {
    const { dialog } = setup("/?detail=custom-0&range=banana")
    expect(dialog()?.props.title).toBe("My weight")
    expect(dialog()?.props.spec).toEqual({ metric: "weight_kg", range: "90d" })
  })

  it("applies a valid custom range and rejects an inverted one", () => {
    expect(setup("/?detail=steps&range=custom&start=2026-07-01&end=2026-07-09").dialog()?.props.spec)
      .toEqual({ metric: "steps", chart: "bar", range: "custom", start: "2026-07-01", end: "2026-07-09" })
    expect(setup("/?detail=steps&range=custom&start=2026-07-09&end=2026-07-01").dialog()?.props.spec)
      .toEqual({ metric: "steps", chart: "bar", range: "30d" })
  })

  it("open sets the key and the card's own range, dropping stale bounds", () => {
    const { hook, params } = setup("/?start=2026-07-01&end=2026-07-09&keep=1")
    act(() => hook.result.current.drill.open("custom-0"))
    expect(params().get("detail")).toBe("custom-0")
    expect(params().get("range")).toBe("90d")
    expect(params().has("start")).toBe(false)
    expect(params().has("end")).toBe(false)
    expect(params().get("keep")).toBe("1")
  })

  it("range changes write the URL; presets drop custom bounds", () => {
    const { dialog, params } = setup("/?detail=steps&range=30d")
    act(() => dialog()!.props.onRangeChange({ range: "custom", start: "2026-07-01", end: "2026-07-09" }))
    expect(params().get("range")).toBe("custom")
    expect(params().get("start")).toBe("2026-07-01")
    act(() => dialog()!.props.onRangeChange({ range: "7d" }))
    expect(params().get("range")).toBe("7d")
    expect(params().has("start")).toBe(false)
    expect(params().has("end")).toBe(false)
  })

  it("close removes every drill-down param", () => {
    const { dialog, params, hook } = setup("/?detail=steps&range=custom&start=2026-07-01&end=2026-07-09&keep=1")
    act(() => dialog()!.props.onClose())
    expect(hook.result.current.search).toBe("?keep=1")
    expect(params().has("detail")).toBe(false)
  })

  it("publishes the open chart with its effective range, and clears it on unmount", () => {
    const { hook } = setup("/?detail=custom-0&range=7d")
    expect(hook.result.current.open).toEqual({
      title: "My weight",
      spec: { metric: "weight_kg", range: "7d" },
    })
    act(() => hook.result.current.drill.open("steps"))
    expect(hook.result.current.open?.title).toBe("Steps")
    hook.unmount()
    const after = setup("/").hook
    expect(after.result.current.open).toBeNull()
  })
})
