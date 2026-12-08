import {
  createContext,
  useContext,
  useEffect,
  useState,
  type ReactNode,
} from "react";
import { api, ApiError } from "../api/client";
import { Button, Card } from "./ui";

interface AuthValue {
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
        setRequired(status.required);
        setAuthenticated(!status.required || status.authenticated);
      })
      .catch((caught) => {
        if (!cancelled) {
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

  const login = async () => {
    setSubmitting(true);
    setError(null);
    try {
      await api.login(token);
      setToken("");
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
        <Card title="JCHENG Studio 登录" subtitle="远程部署需要共享令牌；令牌不会进入浏览器存储或 URL。">
          <form
            className="auth-form"
            onSubmit={(event) => {
              event.preventDefault();
              void login();
            }}
          >
            <label className="field">
              <span>访问令牌</span>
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
            登录成功后只保存一个 HttpOnly、SameSite=Strict 的会话 Cookie。
            Studio 不是硬件急停；无法登录时按现场规程处置设备。
          </p>
        </Card>
      </div>
    );
  }

  return (
    <AuthContext.Provider value={{ required, authenticated, logout }}>
      {children}
    </AuthContext.Provider>
  );
}
