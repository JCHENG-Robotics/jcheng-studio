import { useEffect } from "react";
import { api, ApiError } from "../api/client";
import { isAbortError } from "../api/context";
import { singleFlight } from "../api/singleFlight";
import { useRobotStore } from "../store/robotStore";

function errorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    return `${error.code}: ${error.message}`;
  }
  if (error instanceof Error) {
    return error.message;
  }
  return String(error);
}

/**
 * Live state/event subscription with single-flight polling and bounded
 * reconnect backoff. A late or aborted read never overwrites a newer state;
 * a disconnected socket falls back to polling without re-sending any action.
 */
export function useRobotStream(): void {
  useEffect(() => {
    let disposed = false;
    let stateWs: WebSocket | null = null;
    let eventWs: WebSocket | null = null;
    let stateRetry: number | undefined;
    let eventRetry: number | undefined;
    let pollTimer: number | undefined;
    let diagnosticsTimer: number | undefined;
    let stateAttempt = 0;
    let eventAttempt = 0;
    // A half-open WebSocket stays OPEN forever; without a watchdog the UI
    // would show stale state and never fall back to HTTP polling.
    let lastStateAt = 0;
    const STATE_SILENCE_MS = 15_000;

    const store = useRobotStore.getState();

    const refreshDiagnostics = singleFlight(async () => {
      try {
        const diagnostics = await api.diagnostics();
        if (!disposed) {
          store.setDiagnostics(diagnostics);
        }
      } catch (error) {
        if (!disposed && !isAbortError(error)) {
          store.setError(errorMessage(error));
        }
      }
    });

    const refresh = singleFlight(async () => {
      try {
        const [state, diagnostics, events] = await Promise.all([
          api.state(),
          api.diagnostics(),
          api.events({ limit: 200 }),
        ]);
        if (disposed) {
          return;
        }
        store.setState(state);
        store.setDiagnostics(diagnostics);
        store.setEvents(events.items);
        store.setError(null);
        store.setLoading(false);
      } catch (error) {
        if (!disposed && !isAbortError(error)) {
          store.setError(errorMessage(error));
          store.setLoading(false);
        }
      }
    });

    const connectState = () => {
      if (disposed) return;
      stateWs = new WebSocket(api.wsUrl("/api/ws/state"));
      stateWs.onopen = () => {
        stateAttempt = 0;
        lastStateAt = Date.now();
        store.setWsConnected(true);
      };
      stateWs.onmessage = (message) => {
        try {
          store.setState(api.parseState(JSON.parse(String(message.data))));
          lastStateAt = Date.now();
          store.setError(null);
        } catch (error) {
          store.setError(errorMessage(error));
        }
      };
      stateWs.onerror = () => {
        stateWs?.close();
      };
      stateWs.onclose = () => {
        lastStateAt = 0;
        store.setWsConnected(false);
        if (disposed) return;
        const delay = Math.min(15_000, 1_500 * 2 ** Math.min(stateAttempt, 4));
        stateAttempt += 1;
        stateRetry = window.setTimeout(connectState, delay);
      };
    };

    const connectEvents = () => {
      if (disposed) return;
      eventWs = new WebSocket(api.wsUrl("/api/ws/events"));
      eventWs.onopen = () => {
        eventAttempt = 0;
      };
      eventWs.onmessage = (message) => {
        try {
          store.addEvents([api.parseEvent(JSON.parse(String(message.data)))]);
        } catch (error) {
          store.setError(errorMessage(error));
        }
      };
      eventWs.onerror = () => {
        eventWs?.close();
      };
      eventWs.onclose = () => {
        if (disposed) return;
        const delay = Math.min(15_000, 1_500 * 2 ** Math.min(eventAttempt, 4));
        eventAttempt += 1;
        eventRetry = window.setTimeout(connectEvents, delay);
      };
    };

    const schedulePoll = () => {
      pollTimer = window.setTimeout(async () => {
        const open = Boolean(stateWs && stateWs.readyState === WebSocket.OPEN);
        const silent = open && Date.now() - lastStateAt > STATE_SILENCE_MS;
        if (!open) {
          await refresh();
        } else if (silent) {
          // A silent socket is treated as half-open: poll now, then reconnect.
          await refresh();
          if (!disposed) stateWs?.close();
        }
        if (!disposed) {
          schedulePoll();
        }
      }, 3000);
    };

    void refresh();
    connectState();
    connectEvents();
    schedulePoll();
    diagnosticsTimer = window.setInterval(() => {
      void refreshDiagnostics();
    }, 10000);

    return () => {
      disposed = true;
      store.setWsConnected(false);
      if (stateRetry !== undefined) window.clearTimeout(stateRetry);
      if (eventRetry !== undefined) window.clearTimeout(eventRetry);
      if (pollTimer !== undefined) window.clearTimeout(pollTimer);
      if (diagnosticsTimer !== undefined) window.clearInterval(diagnosticsTimer);
      stateWs?.close();
      eventWs?.close();
    };
  }, []);
}
