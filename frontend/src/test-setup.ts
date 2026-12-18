import "@testing-library/jest-dom"

// jsdom gives every element a 0x0 layout, so Recharts' ResponsiveContainer
// renders an empty chart at width="100%". Report a real size instead.
const WIDTH = 800
const HEIGHT = 400
const RECT = {
  width: WIDTH, height: HEIGHT, top: 0, left: 0,
  bottom: HEIGHT, right: WIDTH, x: 0, y: 0,
}

class ResizeObserverStub implements ResizeObserver {
  callback: ResizeObserverCallback
  constructor(callback: ResizeObserverCallback) {
    this.callback = callback
  }
  observe(target: Element) {
    this.callback(
      [{ target, contentRect: RECT as DOMRectReadOnly } as ResizeObserverEntry],
      this,
    )
  }
  unobserve() {}
  disconnect() {}
}

globalThis.ResizeObserver = ResizeObserverStub
Element.prototype.getBoundingClientRect = () => ({ ...RECT, toJSON: () => RECT })
Element.prototype.scrollIntoView = () => {}

// Node 25+ defines its own localStorage/sessionStorage globals (undefined
// unless --localstorage-file is given). Vitest won't overwrite a global that
// already exists, so they shadow jsdom's. Point them back at jsdom's.
const dom = (globalThis as { jsdom?: { window: Window } }).jsdom
if (dom) {
  for (const key of ["localStorage", "sessionStorage"] as const) {
    Object.defineProperty(globalThis, key, {
      value: dom.window[key], configurable: true, writable: true,
    })
  }
}
