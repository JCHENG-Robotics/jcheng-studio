import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useState,
  type ReactNode,
} from "react";
import { api, ApiError } from "../api/client";
import { isAbortError, setDeviceContext } from "../api/context";
import type {
  ConsoleCatalogPayload,
  DeviceCatalogPayload,
  DeviceEntry,
} from "../api/types";

interface DeviceCatalogContextValue {
  catalog: DeviceCatalogPayload | null;
  consoles: ConsoleCatalogPayload | null;
  loading: boolean;
  error: string | null;
  contextError: string | null;
  dismissContextError: () => void;
  switching: string | null;
  reload: () => void;
  activate: (deviceId: string) => Promise<void>;
}

const DeviceCatalogContext = createContext<DeviceCatalogContextValue | null>(null);

// Older backends can still advertise the retired PiPER teaching page.
function visibleDeviceCatalog(payload: DeviceCatalogPayload): DeviceCatalogPayload {
  return {
    ...payload,
    devices: payload.devices.map((device) => {
      const retired = device.id === "agilex.piper-x" ? "teach"
        : device.id === "rokae.ar5" ? "capture" : null;
      return retired ? { ...device, functions: device.functions.filter((item) => item.id !== retired) } : device;
    }),
  };
}

export function DeviceCatalogProvider({ children }: { children: ReactNode }) {
  const [catalog, setCatalog] = useState<DeviceCatalogPayload | null>(null);
  const [consoles, setConsoles] = useState<ConsoleCatalogPayload | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [contextError, setContextError] = useState<string | null>(null);
  const [switching, setSwitching] = useState<string | null>(null);
  const [generation, setGeneration] = useState(0);

  const reload = useCallback(() => setGeneration((value) => value + 1), []);

  const applyConsoles = useCallback((payload: ConsoleCatalogPayload | null) => {
    setConsoles(payload);
    setDeviceContext(
      payload
        ? { deviceId: payload.active_device_id, context: payload.context }
        : null,
    );
  }, []);

  const activate = useCallback(async (deviceId: string) => {
    setSwitching(deviceId);
    setError(null);
    try {
      const result = await api.activateDevice(deviceId, true);
      setDeviceContext({
        deviceId: result.active_device_id,
        context: result.context,
      });
      setContextError(null);
      const [devicePayload, consolePayload] = await Promise.all([
        api.devices(),
        api.consoles(),
      ]);
      setCatalog(visibleDeviceCatalog(devicePayload));
      applyConsoles(consolePayload);
    } catch (caught) {
      setError(
        caught instanceof ApiError
          ? `${caught.code}: ${caught.message}`
          : String(caught),
      );
      throw caught;
    } finally {
      setSwitching(null);
    }
  }, [applyConsoles]);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    // Load the console context first, then the catalog. The context is a
    // prerequisite for a write, and sequencing avoids aborting this same
    // initial catalog fetch when the first context arrives.
    api
      .consoles()
      .then((payload) => {
        if (!cancelled) {
          applyConsoles(payload);
        }
        return api.devices();
      })
      .then((payload) => {
        if (!cancelled) {
          setCatalog(visibleDeviceCatalog(payload));
        }
      })
      .catch((caught: unknown) => {
        if (!cancelled && !isAbortError(caught)) {
          setError(
            caught instanceof ApiError
              ? `${caught.code}: ${caught.message}`
              : String(caught),
          );
        }
      })
      .finally(() => {
        if (!cancelled) {
          setLoading(false);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [generation, applyConsoles]);

  useEffect(() => {
    const rejected = () => {
      setContextError(
        "设备控制台上下文已变化；这次写请求未被转发，请刷新当前设备页后重试。",
      );
      setGeneration((value) => value + 1);
    };
    window.addEventListener("studio:device-context-rejected", rejected);
    return () =>
      window.removeEventListener("studio:device-context-rejected", rejected);
  }, []);

  // Another tab may switch the active console. Refresh the read-only catalog
  // periodically so this tab stops presenting a stale "current console"; a
  // write from the stale tab is rejected by the backend context check.
  useEffect(() => {
    const timer = window.setInterval(() => setGeneration((value) => value + 1), 10_000);
    return () => window.clearInterval(timer);
  }, []);

  return (
    <DeviceCatalogContext.Provider
      value={{
        catalog,
        consoles,
        loading,
        error,
        contextError,
        dismissContextError: () => setContextError(null),
        switching,
        reload,
        activate,
      }}
    >
      {children}
    </DeviceCatalogContext.Provider>
  );
}

export function useDeviceCatalog(): DeviceCatalogContextValue {
  const value = useContext(DeviceCatalogContext);
  if (value === null) {
    throw new Error("useDeviceCatalog must be used inside DeviceCatalogProvider");
  }
  return value;
}

export function useDevice(deviceId: string | undefined): DeviceEntry | null {
  const { catalog } = useDeviceCatalog();
  if (!deviceId || !catalog) {
    return null;
  }
  return catalog.devices.find((device) => device.id === deviceId) ?? null;
}

export function useActiveDevice(): DeviceEntry | null {
  const { catalog } = useDeviceCatalog();
  if (!catalog) {
    return null;
  }
  return (
    catalog.devices.find((device) => device.id === catalog.active_device_id) ??
    null
  );
}
