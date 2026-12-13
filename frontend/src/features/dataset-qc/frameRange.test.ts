import { describe, expect, it } from "vitest";
import { seriesRange } from "./FrameReview";

describe("seriesRange", () => {
  it("finds bounds without spreading a long episode into function arguments", () => {
    const frames = 60_000;
    const series = Array.from({ length: frames }, (_, i) => [i / frames, -i / frames]);
    expect(() => seriesRange([series, series, series], 0)).not.toThrow();
    const positive = seriesRange([series, series, series], 0);
    expect(positive[0]).toBeCloseTo(0, 10);
    expect(positive[1]).toBeCloseTo((frames - 1) / frames, 10);
    const negative = seriesRange([series, series, series], 1);
    expect(negative[0]).toBeCloseTo(-(frames - 1) / frames, 10);
    expect(negative[1]).toBeCloseTo(0, 10);
  });
});
