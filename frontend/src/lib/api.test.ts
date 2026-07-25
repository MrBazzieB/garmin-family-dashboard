import { afterEach, describe, expect, it, vi } from "vitest"
import { ApiError, apiGet, apiPost } from "./api"

afterEach(() => vi.unstubAllGlobals())

function stubFetch(response: Partial<Response>) {
  const fetchMock = vi.fn().mockResolvedValue(response as Response)
  vi.stubGlobal("fetch", fetchMock)
  return fetchMock
}

describe("api client", () => {
  it("sends cookies so the session is included", async () => {
    const fetchMock = stubFetch({ ok: true, json: async () => ({ id: 1 }) })
    await apiGet("/api/auth/me")
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/auth/me",
      expect.objectContaining({ credentials: "include" }),
    )
  })

  it("throws ApiError carrying the status so callers can branch on 401", async () => {
    stubFetch({ ok: false, status: 401, json: async () => ({ detail: "Not authenticated" }) })
    await expect(apiGet("/api/auth/me")).rejects.toMatchObject({
      status: 401,
      message: "Not authenticated",
    })
  })

  it("posts JSON bodies with the right content type", async () => {
    const fetchMock = stubFetch({ ok: true, json: async () => ({}) })
    await apiPost("/api/auth/login", { username: "a", password: "b" })
    const [, init] = fetchMock.mock.calls[0]
    expect(init.method).toBe("POST")
    expect(init.headers["Content-Type"]).toBe("application/json")
    expect(JSON.parse(init.body)).toEqual({ username: "a", password: "b" })
  })

  it("surfaces FastAPI validation errors as readable messages", async () => {
    stubFetch({
      ok: false,
      status: 422,
      json: async () => ({ detail: [{ loc: ["body", "metric"], msg: "Unknown metric" }] }),
    })
    const err = await apiPost("/api/metrics/series", {}).catch((e: unknown) => e)
    expect(err).toBeInstanceOf(ApiError)
    expect((err as ApiError).message).toBe("Unknown metric")
  })
})
