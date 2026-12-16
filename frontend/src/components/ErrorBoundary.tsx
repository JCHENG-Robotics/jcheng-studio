import { Component, Fragment, type ErrorInfo, type ReactNode } from "react";

interface Props {
  children: ReactNode;
  title?: string;
}

interface State {
  error: Error | null;
  attempt: number;
}

/**
 * Isolate a device surface failure so the shell (device identity, current
 * console and the explicit stop entry) stays visible. A non-critical card
 * must never take down the whole workspace.
 */
export class ErrorBoundary extends Component<Props, State> {
  state: State = { error: null, attempt: 0 };

  static getDerivedStateFromError(error: Error): Partial<State> {
    return { error };
  }

  componentDidCatch(error: Error, info: ErrorInfo): void {
    // Keep the full error in the console for diagnosis; the UI shows the
    // message and a retry, never a silent blank page.
    console.error("device surface failed", error, info.componentStack);
  }

  render() {
    if (this.state.error) {
      return (
        <div className="page">
          <div className="empty-state" role="alert">
            <strong>{this.props.title ?? "此功能渲染失败"}</strong>
            <p>{this.state.error.message}</p>
            <p className="muted">
              设备身份、当前控制台和系统停止入口仍可用。可重试本页，或切回总览。
            </p>
            <button
              type="button"
              className="button button-secondary"
              onClick={() =>
                this.setState((state) => ({ error: null, attempt: state.attempt + 1 }))
              }
            >
              重试
            </button>
          </div>
        </div>
      );
    }
    return <Fragment key={this.state.attempt}>{this.props.children}</Fragment>;
  }
}
