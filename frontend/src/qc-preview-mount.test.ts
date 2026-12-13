import { describe, expect, it } from "vitest";
import { isSharedMount } from "./qc-preview-mount";

describe("isSharedMount", () => {
  it("recognises the shared bundle and the LAN landing URL", () => {
    expect(isSharedMount("/review-workbench/shared.html")).toBe(true);
    expect(isSharedMount("/review-workbench/")).toBe(true);
    expect(isSharedMount("/review-workbench")).toBe(true);
    expect(isSharedMount("/shared.html")).toBe(true);
  });

  it("leaves the standalone preview pages alone", () => {
    expect(isSharedMount("/review-workbench/index.html")).toBe(false);
    expect(isSharedMount("/review-workbench/capture-preview.html")).toBe(false);
    expect(isSharedMount("/")).toBe(false);
  });
});
