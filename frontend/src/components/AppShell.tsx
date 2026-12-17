import { useEffect, useState } from "react";
import { Link, Outlet, useMatch } from "react-router-dom";
import { api, ApiError } from "../api/client";
import type { BuildInfo, SystemStopResult } from "../api/types";
import { useAuth } from "./AuthGate";
import { useDeviceCatalog } from "../devices/DeviceCatalog";
import { DeviceStatusChip } from "../devices/ui";
import { formatAge, formatClock, highestFaultLevel, maxFeedbackAge } from "../format";
import { connectionLabel, modeLabel, severityLabel } from "../labels";
import { usePreferences, useRobotStore } from "../store/robotStore";
import { getSessionId } from "../session";
import { Button, SourceBadge, StatusChip } from "./ui";
import { WorkbenchSidebar, workbenchHref } from "./WorkbenchSidebar";
import { captureKey, capturePath, targetForDevice } from "../workbenchNavigation";
import { DeviceSidebar } from "../pages/devices/DeviceSidebar";

function connectionTone(state: string | undefined): "ok" | "warning" | "fault" | "neutral" {
  if (!state) return "neutral";
  if (state === "Ready" || state === "Simulation" || state === "ReadOnly") return "ok";
  if (state === "Executing" || state === "Connecting" || state === "Degraded") return "warning";
  return "fault";
}

export function AppShell() {
  const robot = useRobotStore((store) => store.state);
  const diagnostics = useRobotStore((store) => store.diagnostics);
  const events = useRobotStore((store) => store.events);
  const lease = useRobotStore((store) => store.lease);
  const wsConnected = useRobotStore((store) => store.wsConnected);
  const replayActive = useRobotStore((store) => store.replayActive);
  const error = useRobotStore((store) => store.error);
  const setLease = useRobotStore((store) => store.setLease);
  const preferences = usePreferences();
  const { catalog, consoles, contextError, dismissContextError } = useDeviceCatalog();
  const auth = useAuth();
  const [stopResult, setStopResult] = useState<SystemStopResult | null>(null);
  const [stopBusy, setStopBusy] = useState(false);
  const [stopError, setStopError] = useState<string | null>(null);
  const [buildInfo, setBuildInfo] = useState<BuildInfo | null>(null);
  const sessionId = getSessionId();
  const activeConsole = consoles?.consoles.find((item) => item.active) ?? null;
  // Only a console registered with a system gateway has a known stop target.
  // The legacy ArmPi stop path is retired; the button must not pretend a
  // local adapter stop exists.
  const stopConfigured = Boolean(
    activeConsole && (activeConsole.gateway_v1 || activeConsole.piper_replay),
  );

  useEffect(() => {
    let cancelled = false;
    api
      .buildInfo()
      .then((payload) => {
        if (!cancelled) setBuildInfo(payload);
      })
      .catch(() => {
        // Build identity is diagnostic; a missing endpoint must not block the
        // console. The footer then shows the UI version only.
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const versionMismatch =
    buildInfo != null && buildInfo.product_version !== __STUDIO_UI_VERSION__;

  const surfaceMatch = useMatch("/devices/:deviceId/*");
  const exactMatch = useMatch("/devices/:deviceId");
  const currentDeviceId = surfaceMatch?.params.deviceId ?? exactMatch?.params.deviceId;
  const captureTarget = targetForDevice(currentDeviceId);
  useEffect(() => {
    if (captureTarget) sessionStorage.setItem(captureKey, captureTarget);
  }, [captureTarget]);
  const currentDevice = currentDeviceId
    ? catalog?.devices.find((device) => device.id === currentDeviceId) ?? null
    : null;
  const thor = currentDeviceId === "agilex.piper-x-thor";
  const vla = surfaceMatch?.params["*"] === "vla" && (thor || currentDeviceId === "agilex.piper-x");
  const orinVla = vla && !thor;
  const independentWorkspace = thor || orinVla || currentDevice?.binding.kind === "local_workstation";
  const activeDevice =
    catalog?.devices.find((device) => device.id === catalog.active_device_id) ??
    null;
  // The local live-state pipeline is still the ArmPi adapter. When the
  // backend is bound to another device, do not present ArmPi mock state as if
  // it belonged to that device.
  const armPiActive = catalog?.active_device_id === "hiwonder.armpi-ultra";

  useEffect(() => {
    if (!lease) {
      return;
    }
    const timer = window.setInterval(() => {
      void api
        .heartbeat(lease.lease_id, sessionId)
        .catch(() => setLease(null));
    }, 20000);
    return () => window.clearInterval(timer);
  }, [lease, sessionId, setLease]);

  const handleStop = async () => {
    setStopBusy(true);
    setStopError(null);
    try {
      const result = await api.systemStop({
        operatorId: auth.actor?.name || "jcheng-studio",
        reason: "operator stop from the console",
        deviceId: catalog?.active_device_id,
      });
      setStopResult(result);
    } catch (caught) {
      setStopError(
        caught instanceof ApiError ? `${caught.code}: ${caught.message}` : String(caught),
      );
    } finally {
      setStopBusy(false);
    }
  };

  const feedbackAge = robot ? maxFeedbackAge(robot.joints) : null;
  const faultLevel = robot ? highestFaultLevel(robot.faults) : null;
  const lastEvent = events[0] ?? null;
  const mode = robot?.mode ?? diagnostics?.mode ?? "mock";
  const liveSourceLabel = robot?.source_label ?? (mode === "mock" ? "SIMULATION" : "LIVE");
  const sourceLabel = replayActive ? "REPLAY" : liveSourceLabel;
  const ready = diagnostics?.safety.ready ?? false;

  const sharedWorkbench = document.documentElement.hasAttribute("data-studio-shared-review");
  const hasNotices =
    versionMismatch ||
    Boolean(contextError) ||
    (!independentWorkspace &&
      (!wsConnected || Boolean(error) || Boolean(stopError) || Boolean(stopResult)));
  return (
    <div className={`app-shell density-${preferences.density}`}>
      <a className="skip-link" href="#studio-main" onClick={(event) => {
        event.preventDefault();
        document.getElementById("studio-main")?.focus();
      }}>跳到主要内容</a>
      {sharedWorkbench ? <WorkbenchSidebar page="devices" href={page => workbenchHref(page, undefined, captureTarget)}
        deviceItems={currentDevice ? <div className="qc-lan-device-links"><DeviceSidebar device={currentDevice} /></div> : undefined} /> :
      <aside className="studio-rail">
        <Link to="/" className="brand">
          <span className="brand-mark">JCS</span>
          <div>
            <strong>JCHENG Studio</strong>
            <span className="brand-sub">设备优先控制台 · 只转发意图</span>
          </div>
        </Link>

        <nav className="studio-workspaces" aria-label="数据工作台">
          <Link to="/" className={currentDeviceId ? "nav-link" : "nav-link nav-link-active"} aria-current={currentDeviceId ? undefined : "page"}>
            设备选择
          </Link>
          <Link to="/data-review" className="nav-link">数据审查工作台</Link>
          <Link to={capturePath(captureTarget)} className="nav-link">数据采集工作台</Link>
        </nav>

        {currentDevice && <DeviceSidebar device={currentDevice} />}
      </aside>}

      <div className="studio-content">
        <header className="topbar">
          <Link to="/" className="device-switcher" title="返回设备选择">
            <span className="topbar-label">当前设备</span>
            <span className="device-switcher-value">
              <strong>{currentDevice?.display_name ?? "设备选择"}</strong>
              {currentDevice && !vla && (
                <DeviceStatusChip
                  status={currentDevice.binding.status}
                  detail={currentDevice.binding.detail}
                />
              )}
            </span>
            <span className="device-switcher-hint">切换</span>
          </Link>

          <div className="topbar-status">
            {independentWorkspace ? (
              <StatusChip tone="info" label={thor ? "Thor · ums-piper" : orinVla ? "Orin · ti5robot" : "实时状态与停止见工作站"} />
            ) : armPiActive ? (
              <>
                <div className="topbar-field">
                  <span className="topbar-label">后端机器人</span>
                  <strong>{robot?.robot_id ?? "—"}</strong>
                </div>
                <div className="topbar-field">
                  <span className="topbar-label">来源</span>
                  <SourceBadge source={sourceLabel} />
                </div>
                <div className="topbar-field">
                  <span className="topbar-label">连接</span>
                  <StatusChip
                    tone={connectionTone(robot?.connection_state)}
                    label={
                      robot?.connection_state
                        ? connectionLabel(robot.connection_state)
                        : "未连接"
                    }
                    detail={robot?.connection_state}
                  />
                </div>
                <div className="topbar-field">
                  <span className="topbar-label">控制权</span>
                  <strong className="mono">
                    {lease
                      ? lease.session_id.slice(0, 8)
                      : robot?.control_owner
                        ? robot.control_owner.slice(0, 8)
                        : "无"}
                  </strong>
                </div>
                <div className="topbar-field">
                  <span className="topbar-label">反馈时延</span>
                  <StatusChip
                    tone={
                      feedbackAge === null
                        ? "neutral"
                        : feedbackAge > 500
                          ? "fault"
                          : "ok"
                    }
                    label={formatAge(feedbackAge)}
                  />
                </div>
                <div className="topbar-field">
                  <span className="topbar-label">故障</span>
                  <StatusChip
                    tone={
                      faultLevel === "critical"
                        ? "critical"
                        : faultLevel === "fault"
                          ? "fault"
                          : faultLevel === "warning"
                            ? "warning"
                            : "ok"
                    }
                    label={
                      faultLevel
                        ? `${severityLabel(faultLevel)} (${robot?.faults.length ?? 0})`
                        : "无"
                    }
                    detail={faultLevel ?? undefined}
                  />
                </div>
                <div className="topbar-field">
                  <span className="topbar-label">安全门禁</span>
                  <StatusChip
                    tone={ready ? "ok" : "warning"}
                    label={ready ? "就绪" : "已阻止"}
                    detail={diagnostics?.safety.blockers.join(", ")}
                  />
                </div>
              </>
            ) : (
              <>
                <div className="topbar-field">
                  <span className="topbar-label">后端设备</span>
                  <strong>
                    {activeDevice?.display_name ??
                      catalog?.active_device_id ??
                      "—"}
                  </strong>
                </div>
                <div className="topbar-field">
                  <span className="topbar-label">绑定</span>
                  {activeDevice ? (
                    <DeviceStatusChip
                      status={activeDevice.binding.status}
                      detail={activeDevice.binding.detail}
                    />
                  ) : (
                    <StatusChip tone="neutral" label="未知" />
                  )}
                </div>
                <div className="topbar-field">
                  <span className="topbar-label">本地适配器</span>
                  <strong className="mono">ArmPi（未绑定）</strong>
                </div>
                <div className="topbar-field">
                  <span className="topbar-label">运动权威</span>
                  <StatusChip
                    tone="warning"
                    label="无"
                    detail="当前绑定设备没有运动路径；本地 ArmPi 适配器不是该设备的权威"
                  />
                </div>
                <div className="topbar-field">
                  <span className="topbar-label">设备访问</span>
                  <strong className="mono">none</strong>
                </div>
              </>
            )}
            {!independentWorkspace && <Button
              variant="danger"
              onClick={() => void handleStop()}
              disabled={stopBusy || !stopConfigured}
              title={
                stopConfigured
                  ? "向当前设备的 System 请求停止/锁存；HTTP 成功不等于物理停止确认。Studio 不是硬件急停，不承诺位置保持。"
                  : "该设备没有已登记的系统停止通道；legacy 停止已退役。请按现场规程处置。"
              }
            >
              {stopBusy ? "停止请求中…" : "系统软件停止"}
            </Button>}
            {auth.required && (
              <Button variant="ghost" onClick={() => void auth.logout()}>
                退出登录
              </Button>
            )}
          </div>
        </header>

        {hasNotices && (
          <section className="shell-notices" aria-label="系统通知">
            {!independentWorkspace && !wsConnected && (
              <div className="ws-banner">
                状态 WebSocket 未连接；页面会使用 HTTP 轮询回退。请检查后端是否运行。
              </div>
            )}
            {versionMismatch && (
              <div className="ws-banner">
                前后端构建版本不一致：界面 {__STUDIO_UI_VERSION__}，后端{" "}
                {buildInfo?.product_version}。请确认部署的是同一构建。
              </div>
            )}
            {!independentWorkspace && error && <div className="global-error">{error}</div>}
            {contextError && (
              <div className="error-banner">
                <span>{contextError}</span>
                <button type="button" className="link-button" onClick={dismissContextError}>
                  关闭
                </button>
              </div>
            )}
            {!independentWorkspace && stopError && (
              <div className="error-banner">
                <span>停止请求失败：{stopError}</span>
                <button type="button" className="link-button" onClick={() => setStopError(null)}>
                  关闭
                </button>
              </div>
            )}
            {!independentWorkspace && stopResult && (
              <div className="stop-banner">
                <StatusChip
                  tone={stopResult.accepted ? "warning" : "fault"}
                  label={
                    stopResult.accepted
                      ? "STOP_REQUESTED · 网关已接受"
                      : "STOP_REQUESTED · 网关未接受"
                  }
                  detail={stopResult.device_id}
                />
                <span>
                  目标 {stopResult.device_id ?? catalog?.active_device_id ?? "—"}；
                  物理停止未确认（{stopResult.physical_confirmation ?? "unverified"}）。
                  HTTP 成功不等于物理停止；Studio 不是硬件急停。
                </span>
                <button type="button" className="link-button" onClick={() => setStopResult(null)}>
                  关闭
                </button>
              </div>
            )}
          </section>
        )}

        <div className="layout device-layout">
          <main className="page-content" id="studio-main" tabIndex={-1}>
            <Outlet />
          </main>
        </div>

        <footer className="statusbar">
          <span>当前设备：{currentDevice?.display_name ?? "未选择"}</span>
          {independentWorkspace ? (
            <span>{thor ? "Thor 主从双臂 · ums-piper" : orinVla ? "Orin 单臂 · ti5robot" : "权限与实机状态见工作站"}</span>
          ) : <>
          <span>后端设备：{catalog?.active_device_id ?? "—"}</span>
          {armPiActive ? (
            <>
              <span>模式：{modeLabel(mode)}</span>
              <span>映射：{robot?.mapping_version ?? "—"}</span>
              <span>限位：{robot?.limit_version ?? "—"}</span>
            </>
          ) : (
            <span>本地适配器：ArmPi（未绑定为当前设备）</span>
          )}
          <span>
            最近事件：
            {lastEvent
              ? formatClock(lastEvent.wall_time, preferences.timeMode)
              : "—"}
          </span>
          </>}
          <span>
            产品：{buildInfo?.product_version ?? "—"} · 前端：{__STUDIO_UI_VERSION__}
            {" · "}API：{buildInfo?.api_version ?? "—"}
          </span>
          <span>源码：{buildInfo?.studio_commit?.slice(0, 12) ?? "unknown"}</span>
          <span>时钟：{preferences.timeMode === "utc" ? "UTC" : "本地"}</span>
        </footer>
      </div>
    </div>
  );
}
