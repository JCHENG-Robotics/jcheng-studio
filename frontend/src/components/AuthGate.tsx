import "./StudioLogin.css";
import {
  createContext,
  useContext,
  useEffect,
  useState,
  type ReactNode,
} from "react";
import { api, ApiError } from "../api/client";
import type { StudioActor } from "../api/types";
import { integrated } from "../workbenchNavigation";
import { Button, Card } from "./ui";

interface AuthValue {
  actor?: StudioActor;
  required: boolean;
  authenticated: boolean;
  logout: () => Promise<void>;
}

const AuthContext = createContext<AuthValue>({
  required: false,
  authenticated: true,
  logout: async () => undefined,
});

export function useAuth(): AuthValue {
  return useContext(AuthContext);
}

function errorText(error: unknown): string {
  return error instanceof ApiError ? `${error.code}: ${error.message}` : String(error);
}

/**
 * Authentication shell for a remote deployment.
 *
 * The shared token is exchanged once for an HttpOnly session cookie; it is
 * never stored in localStorage, a URL or the built bundle. The default
 * loopback deployment has no token and passes straight through.
 */
export function AuthGate({ children }: { children: ReactNode }) {
  const [actor, setActor] = useState<StudioActor>();
  const [unified, setUnified] = useState(false);
  const [checking, setChecking] = useState(true);
  const [required, setRequired] = useState(false);
  const [authenticated, setAuthenticated] = useState(true);
  const [token, setToken] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    let cancelled = false;
    api
      .authStatus()
      .then((status) => {
        if (cancelled) return;
        setUnified(status.unified === true);
        setActor(status.actor ?? undefined);
        setRequired(status.required);
        setAuthenticated(!status.required || status.authenticated);
      })
      .catch((caught) => {
        if (!cancelled) {
          if (integrated()) {
            setRequired(true);
            setAuthenticated(false);
            setUnified(true);
          }
          setError(errorText(caught));
        }
      })
      .finally(() => {
        if (!cancelled) setChecking(false);
      });
    const onRequired = () => setAuthenticated(false);
    window.addEventListener("studio:auth-required", onRequired);
    return () => {
      cancelled = true;
      window.removeEventListener("studio:auth-required", onRequired);
    };
  }, []);

  useEffect(() => {
    if (!unified || !authenticated || !actor) return;
    let active = true;
    const check = () => {
      if (document.visibilityState !== "visible") return;
      void api.authStatus().then(value => {
        if (!active) return;
        if (!value.authenticated) setAuthenticated(false);
        else if (value.actor?.name !== actor.name || value.actor?.role !== actor.role) window.location.reload();
      }).catch(() => { /* Keep the current view during a temporary network failure. */ });
    };
    const timer = window.setInterval(check, 15000);
    document.addEventListener("visibilitychange", check);
    const channel = typeof BroadcastChannel === "function" ? new BroadcastChannel("studio-account") : null;
    if (channel) channel.onmessage = check;
    return () => {
      active = false;
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", check);
      channel?.close();
    };
  }, [actor, unified, authenticated]);

  const notifyTabs = () => {
    if (!unified || typeof BroadcastChannel !== "function") return;
    const channel = new BroadcastChannel("studio-account");
    channel.postMessage("refresh");
    channel.close();
  };

  const login = async () => {
    setSubmitting(true);
    setError(null);
    try {
      await api.login(token);
      setToken("");
      notifyTabs();
      // Reload so every hook and image request starts from the authenticated
      // session; no token is kept in component state afterwards.
      window.location.reload();
    } catch (caught) {
      setError(errorText(caught));
      setSubmitting(false);
    }
  };

  const logout = async () => {
    try {
      await api.logout();
      notifyTabs();
      if (unified) {
        sessionStorage.removeItem("studio-shared-dataset");
        sessionStorage.removeItem("studio.capture-target");
      }
    } finally {
      window.location.reload();
    }
  };

  if (checking) {
    return <p className="page-loading">正在检查认证状态…</p>;
  }

  if (required && !authenticated) {
    return (
      <div className="auth-shell">
        <Card title="JCHENG Studio 登录" subtitle={unified ? "登录后，可用的工作区由你的账号权限决定。" : "请使用远程部署访问令牌。"}>
          <form
            className="auth-form"
            onSubmit={(event) => {
              event.preventDefault();
              void login();
            }}
          >
            <label className="field">
              <span>{unified ? "访问密钥" : "访问令牌"}</span>
              <input
                type="password"
                autoComplete="current-password"
                value={token}
                onChange={(event) => setToken(event.target.value)}
                required
              />
            </label>
            {error && <p className="error-text">{error}</p>}
            <Button type="submit" variant="primary" disabled={submitting || !token}>
              {submitting ? "登录中…" : "登录"}
            </Button>
          </form>
          <p className="hint">
            {unified ? "会话有效期为 8 小时。请在离开共享电脑前退出账号。" : "浏览器只保存会话 Cookie。"}
            如需紧急停止设备，请按现场规程使用硬件急停。
          </p>
        </Card>
      </div>
    );
  }

  return (
    <AuthContext.Provider value={{ actor, required, authenticated, logout }}>
      {children}
    </AuthContext.Provider>
  );
}
