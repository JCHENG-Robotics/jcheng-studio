import { describe, expect, it } from "vitest";
import {
  contextHeaders,
  getDeviceContext,
  readSignal,
  setDeviceContext,
} from "./context";

describe("device context", () => {
  it("starts without headers and exposes the active context", () => {
    setDeviceContext(null);
    expect(getDeviceContext()).toBeNull();
    expect(contextHeaders()).toEqual({});
    setDeviceContext({ deviceId: "agilex.piper-x", context: "epoch:1" });
    expect(contextHeaders()).toEqual({
      "X-Studio-Device": "agilex.piper-x",
      "X-Studio-Context": "epoch:1",
    });
  });

  it("keeps the first context from aborting the initial reads", () => {
    setDeviceContext(null);
    const initial = readSignal();
    setDeviceContext({ deviceId: "hiwonder.armpi-ultra", context: "epoch:0" });
    expect(initial.aborted).toBe(false);
  });

  it("aborts in-flight reads on a real context change", () => {
    setDeviceContext({ deviceId: "hiwonder.armpi-ultra", context: "epoch:0" });
    const signal = readSignal();
    setDeviceContext({ deviceId: "agilex.piper-x", context: "epoch:1" });
    expect(signal.aborted).toBe(true);
    expect(contextHeaders()["X-Studio-Device"]).toBe("agilex.piper-x");
  });
});
