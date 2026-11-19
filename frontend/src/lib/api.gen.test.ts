import openapiTS, { astToString } from "openapi-typescript"
import { describe, expect, it } from "vitest"
import generated from "@/lib/api.gen.ts?raw"
import snapshot from "../../openapi.json?raw"

describe("api.gen.ts", () => {
  it("is generated from the committed openapi.json", async () => {
    // Options must match the gen:api script in package.json.
    const ast = await openapiTS(JSON.parse(snapshot), { defaultNonNullable: false })
    expect(
      generated.endsWith(astToString(ast)),
      "src/lib/api.gen.ts is stale; run `npm run gen:api` in frontend/",
    ).toBe(true)
  })
})
