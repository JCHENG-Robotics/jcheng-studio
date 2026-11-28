import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useState,
  type ReactNode,
} from "react";
import { api, ApiError } from "../api/client";
import type { DeviceCatalogPayload, DeviceEntry } from "../api/types";

interface DeviceCatalogContextValue {
  catalog: DeviceCatalogPayload | null;
  loading: boolean;
  error: string | null;
  reload: () => void;
}

const DeviceCatalogContext = createContext<DeviceCatalogContextValue | null>(null);

export function DeviceCatalogProvider({ children }: { children: ReactNode }) {
  const [catalog, setCatalog] = useState<DeviceCatalogPayload | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [generation, setGeneration] = useState(0);

  const reload = useCallback(() => setGeneration((value) => value + 1), []);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    api
      .devices()
      .then((payload) => {
        if (!cancelled) {
          setCatalog(payload);
        }
      })
      .catch((caught: unknown) => {
        if (!cancelled) {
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
  }, [generation]);

  return (
    <DeviceCatalogContext.Provider value={{ catalog, loading, error, reload }}>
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
