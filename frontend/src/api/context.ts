/**
 * Active device-console context.
 *
 * Every write carries the device id and the restart-safe context token issued
 * by the router. A late response from an old context is ignored by the pages;
 * aborting a read never cancels a robot action.
 */

export interface DeviceContextValue {
  deviceId: string;
  context: string;
}

let current: DeviceContextValue | null = null;
let readController = new AbortController();

export function setDeviceContext(value: DeviceContextValue | null): void {
  const hadContext = current !== null;
  const changed =
    value?.deviceId !== current?.deviceId || value?.context !== current?.context;
  current = value;
  // Abort in-flight reads only on an actual transition between two contexts.
  // The very first context arrives while the initial catalog/state fetches
  // are still in flight; aborting them would leave the console empty.
  if (changed && hadContext) {
    readController.abort();
    readController = new AbortController();
    if (typeof window !== "undefined") {
      window.dispatchEvent(
        new CustomEvent("studio:device-context-changed", {
          detail: value,
        }),
      );
    }
  }
}

export function getDeviceContext(): DeviceContextValue | null {
  return current;
}

export function contextHeaders(): Record<string, string> {
  if (!current) {
    return {};
  }
  return {
    "X-Studio-Device": current.deviceId,
    "X-Studio-Context": current.context,
  };
}

export function readSignal(): AbortSignal {
  return readController.signal;
}

export function isAbortError(error: unknown): boolean {
  return (
    error instanceof DOMException
      ? error.name === "AbortError"
      : error instanceof Error && error.name === "AbortError"
  );
}

export function contextQuery(): string {
  if (!current) {
    return "";
  }
  return `context=${encodeURIComponent(current.context)}`;
}
