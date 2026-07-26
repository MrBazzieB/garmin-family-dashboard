import { render, screen } from "@testing-library/react"
import { describe, expect, it } from "vitest"
import { RacePredictions } from "./RacePredictions"

describe("RacePredictions", () => {
  it("formats predicted seconds as h:mm:ss so a half marathon is readable", () => {
    // 7252s = 2:00:52. Showing raw seconds would make the whole card useless,
    // and this is the number behind the user's "train for a 21km" goal.
    render(
      <RacePredictions
        predictions={{ time5K: 1464, time10K: 3115, timeHalfMarathon: 7252, timeMarathon: 16982 }}
      />,
    )
    expect(screen.getByText("24:24")).toBeInTheDocument()
    expect(screen.getByText("51:55")).toBeInTheDocument()
    expect(screen.getByText("2:00:52")).toBeInTheDocument()
    expect(screen.getByText("4:43:02")).toBeInTheDocument()
    // Label↔time pairing: a label-swap bug renders the right times but under
    // the wrong distances. Assert the wrapper div contains both.
    expect(screen.getByText("Half marathon").closest("div")!).toHaveTextContent("2:00:52")
    expect(screen.getByText("Marathon").closest("div")!).toHaveTextContent("4:43:02")
  })

  it("renders nothing when Garmin has no predictions", () => {
    const { container } = render(<RacePredictions predictions={null} />)
    expect(container).toBeEmptyDOMElement()
  })

  it("omits a distance Garmin did not predict rather than showing 0:00", () => {
    render(<RacePredictions predictions={{ time5K: 1464 }} />)
    expect(screen.getByText("24:24")).toBeInTheDocument()
    expect(screen.queryByText("Marathon")).not.toBeInTheDocument()
  })
})
