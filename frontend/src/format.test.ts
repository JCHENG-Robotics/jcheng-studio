import { describe, expect, it } from "vitest";
import {
  faultRank,
  formatAge,
  formatAngle,
  formatNumber,
  highestFaultLevel,
  isFaultStage,
  isWarningStage,
  maxFeedbackAge,
} from "./format";

describe("formatNumber", () => {
  it("keeps a real zero", () => {
    expect(formatNumber(0)).toBe("0.000");
    expect(formatNumber(1.5, 1)).toBe("1.5");
  });

  it("renders missing and non-finite values as unknown, never zero", () => {
    expect(formatNumber(null)).toBe("—");
    expect(formatNumber(undefined)).toBe("—");
    expect(formatNumber(Number.NaN)).toBe("—");
    expect(formatNumber(Number.POSITIVE_INFINITY)).toBe("—");
    expect(formatNumber(Number.NEGATIVE_INFINITY)).toBe("—");
  });
});

describe("formatAngle", () => {
  it("converts radians to degrees", () => {
    expect(formatAngle(Math.PI, "deg")).toBe("180.000 deg");
    expect(formatAngle(0, "rad")).toBe("0.000 rad");
  });

  it("does not fabricate a zero angle", () => {
    expect(formatAngle(null, "rad")).toBe("不可用");
    expect(formatAngle(Number.POSITIVE_INFINITY, "rad")).toBe("不可用");
  });
});

describe("formatAge", () => {
  it("renders milliseconds and seconds", () => {
    expect(formatAge(900)).toBe("900 ms");
    expect(formatAge(1500)).toBe("1.5 s");
  });

  it("renders missing and non-finite ages as unavailable", () => {
    expect(formatAge(null)).toBe("不可用");
    expect(formatAge(Number.NaN)).toBe("不可用");
  });
});

describe("fault aggregation", () => {
  it("ranks faults and picks the highest level", () => {
    expect(faultRank("critical")).toBeGreaterThan(faultRank("warning"));
    expect(faultRank("unknown")).toBe(0);
    const fault = (level: string, code: string) => ({
      fault_id: code,
      level,
      code,
      message: "",
      source: "test",
      first_seen: "",
      last_seen: "",
      remediation: "",
      details: {},
    });
    expect(
      highestFaultLevel([
        fault("info", "a"),
        fault("critical", "b"),
        fault("warning", "c"),
      ]),
    ).toBe("critical");
    expect(highestFaultLevel([])).toBeNull();
  });
});

describe("stage classification", () => {
  it("separates fault/warning stages from ordinary ones", () => {
    expect(isFaultStage("Unknown")).toBe(true);
    expect(isFaultStage("Completed")).toBe(false);
    expect(isWarningStage("StopRequested")).toBe(true);
    expect(isWarningStage("Completed")).toBe(false);
  });
});

describe("maxFeedbackAge", () => {
  it("ignores unknown ages and returns the maximum known age", () => {
    expect(
      maxFeedbackAge([
        { sample_age_ms: 12 },
        { sample_age_ms: null },
        { sample_age_ms: 40 },
      ]),
    ).toBe(40);
    expect(maxFeedbackAge([{ sample_age_ms: null }])).toBeNull();
  });
});
