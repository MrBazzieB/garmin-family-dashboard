import { describe, expect, it } from "vitest"
import { toSpeech } from "@/lib/speech"

describe("toSpeech", () => {
  it("drops emphasis markers", () => {
    expect(toSpeech("Run **easy** and *slow* today, ~~not~~ fast.")).toEqual([
      "Run easy and slow today, not fast.",
    ])
  })

  it("keeps underscores inside words and strips them around emphasis", () => {
    expect(toSpeech("Use my_var_name and _this_ one.")).toEqual(["Use my_var_name and this one."])
  })

  it("speaks a heading as its own chunk", () => {
    expect(toSpeech("## This week ##\nRest **well**.")).toEqual(["This week", "Rest well."])
  })

  it("keeps link text and drops the url and images", () => {
    expect(toSpeech("See [the guide](https://x.io/a) now ![chart](c.png)")).toEqual([
      "See the guide now",
    ])
  })

  it("splits paragraphs on blank lines and joins wrapped lines", () => {
    expect(toSpeech("One.\nstill one.\n\nTwo.")).toEqual(["One. still one.", "Two."])
  })

  it("speaks each bullet and numbered item as its own chunk", () => {
    expect(toSpeech("Plan:\n- **Easy** run\n* Strength\n+ Rest\n\n1. Warm up\n2) Run\n   hard")).toEqual([
      "Plan:",
      "Easy run",
      "Strength",
      "Rest",
      "Warm up",
      "Run hard",
    ])
  })

  it("reads table rows as comma-separated cells and drops the separator row", () => {
    expect(toSpeech("| Day | Plan |\n| --- | :---: |\n| Mon | **5 km** |")).toEqual([
      "Day, Plan",
      "Mon, 5 km",
    ])
  })

  it("drops blockquote markers and horizontal rules", () => {
    expect(toSpeech("> Listen to your body\n\n---\n\nThen go.")).toEqual([
      "Listen to your body",
      "Then go.",
    ])
  })

  it("drops code fences and backticks but keeps the code", () => {
    expect(toSpeech("Try `5 km` first.\n\n```sh\nwarm_up()\n# cool\n```")).toEqual([
      "Try 5 km first.",
      "warm_up()",
      "# cool",
    ])
  })

  it("returns nothing for text with nothing to say", () => {
    expect(toSpeech("")).toEqual([])
    expect(toSpeech("---\n\n![chart](c.png)")).toEqual([])
  })
})
