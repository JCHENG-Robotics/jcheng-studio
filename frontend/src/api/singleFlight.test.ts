import { describe, expect, it, vi } from "vitest";
import { singleFlight } from "./singleFlight";

describe("singleFlight", () => {
  it("does not start a second run while one is in flight", async () => {
    let resolveFirst: (() => void) | undefined;
    const task = vi.fn(
      () =>
        new Promise<void>((resolve) => {
          resolveFirst = resolve;
        }),
    );
    const run = singleFlight(task);
    const first = run();
    const second = run();
    expect(task).toHaveBeenCalledTimes(1);
    expect(await second).toBeUndefined();
    resolveFirst?.();
    await first;
    const third = run();
    expect(task).toHaveBeenCalledTimes(2);
    resolveFirst?.();
    await third;
  });

  it("allows a new run after a failure", async () => {
    let attempts = 0;
    const run = singleFlight(async () => {
      attempts += 1;
      if (attempts === 1) {
        throw new Error("temporary");
      }
      return "ok";
    });
    await expect(run()).rejects.toThrow("temporary");
    await expect(run()).resolves.toBe("ok");
    expect(attempts).toBe(2);
  });
});
