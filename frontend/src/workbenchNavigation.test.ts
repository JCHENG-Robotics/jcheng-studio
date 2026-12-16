import { describe, expect, it } from "vitest";
import { capturePath, reviewView, targetForDevice } from "./workbenchNavigation";

describe("Studio workbench links", () => {
  it.each([
    ["agilex.piper-x-thor", "thor"], ["agilex.piper-x", "orin-ti5robot"],
    ["agilex.piper-x-dexhand021s", "orin-ckw"], ["rokae.ar5", "titan-agx"],
  ])("binds %s to the corresponding recorder", (device, host) => {
    expect(capturePath(targetForDevice(device))).toBe("/capture-workbench?target=" + host);
  });
  it("does not infer a device from an unknown ID", () => {
    expect(targetForDevice("unknown")).toBeUndefined();
  });
  it.each([["tab=database", "catalog"], ["view=database", "catalog"], ["view=pool&tab=database", "pool"],
    ["", "mine"], ["view=home", "home"]])("resolves %s", (query, expected) => {
    expect(reviewView(new URLSearchParams(query))).toBe(expected);
  });
});
