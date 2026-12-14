import { useState } from "react";
import { Link, Outlet, useMatch, useParams } from "react-router-dom";
import { ApiError } from "../../api/client";
import { Button, ErrorBanner, StatusChip } from "../../components/ui";
import { ErrorBoundary } from "../../components/ErrorBoundary";
import { useDeviceCatalog, useDevice } from "../../devices/DeviceCatalog";
import {
  DataStatusChip,
  DeviceStatusChip,
  PlatformStatusChip,
} from "../../devices/ui";

export function DeviceWorkspace() {
  const vlaRoute = useMatch("/devices/:deviceId/vla");
  const { deviceId } = useParams<{ deviceId: string }>();
  const { catalog, consoles, loading, error, switching, activate } =
    useDeviceCatalog();
  const device = useDevice(deviceId);
  const [actionError, setActionError] = useState<string | null>(null);

  if (loading && !catalog) {
    return <p className="page-loading">正在读取设备目录…</p>;
  }
  if (!device || !catalog) {
    return (
      <div className="page">
        <div className="empty-state">
          <strong>设备不存在：{deviceId ?? "—"}</strong>
          <p>{error ?? "目录中没有这个设备。请从设备选择页进入。"}</p>
          <Link className="link-button" to="/">
            返回设备选择
          </Link>
        </div>
      </div>
    );
  }

  const thor = device.binding.kind === "thor_monitor";
  const vla = vlaRoute && (thor || device.id === "agilex.piper-x");
  const orinVla = vla && !thor;
  const localWorkstation = device.binding.kind === "local_workstation";
  const activeDevice = catalog.devices.find(
    (item) => item.id === catalog.active_device_id,
  );

  return (
    <div className="device-workspace">
      <header className="device-header">
        <div>
          <div className="device-breadcrumb">
            <Link to="/">设备</Link>
            <span>/</span>
            <span>{device.display_name}</span>
            {thor || orinVla ? (
              <StatusChip tone="info" label={thor ? "Thor · ums-piper" : "Orin · ti5robot"} />
            ) : localWorkstation ? (
              <StatusChip tone="info" label="本机工作站" />
            ) : device.active ? (
              <StatusChip tone="ok" label="当前控制台" detail="active console" />
            ) : (
              <StatusChip
                tone="warning"
                label={`未绑定 · 当前控制台为 ${activeDevice?.display_name ?? catalog.active_device_id}`}
                detail={device.binding.detail}
              />
            )}
          </div>
          <h1 className="page-title">{device.display_name}</h1>
          <p className="page-subtitle">{vla ? "在当前主机上选择权重并试推理。实机执行需要单独授权。" : device.summary}</p>
        </div>
        <div className="device-header-chips">
          <PlatformStatusChip device={device} />
          <DataStatusChip status={device.data_status} />
          {!vla && <DeviceStatusChip
            status={device.binding.status}
            detail={device.binding.detail}
          />}
        </div>
      </header>

      {actionError && (
        <ErrorBanner message={actionError} onDismiss={() => setActionError(null)} />
      )}
      {!device.active && !localWorkstation && !thor && !vla && (
        <div className="banner banner-warning">
          <strong>{device.binding.kind === "agx_nrp" ? "当前未切换到钛虎 AGX 控制台。" : "此工作区当前是档案视图。"}</strong>
          <span>
            当前控制台是 {activeDevice?.display_name ?? catalog.active_device_id}。
            {device.binding.kind === "agx_nrp"
              ? " NRP 状态和数据采集可以独立使用。"
              : device.platform_status === "planned"
              ? " 该设备仍处于 Planned / 身份门禁，切换控制台也不会启用运行面。"
              : consoles
                ? " 切换控制台会为该设备使用独立的适配器、状态和 DB；运动/租约/停止锁存期间会被拒绝。"
                : ` 读取、执行与实时状态都需要把 ARMPI_DEVICE 切到 ${device.id} 并重启后端，并完成该设备的运行面接入。`}
          </span>
          {consoles && (
            <Button
              variant="secondary"
              disabled={Boolean(switching)}
              onClick={() => {
                if (
                  !window.confirm(
                    `切换到 ${device.display_name} 的控制台？\n` +
                      "运动、租约、停止锁存期间切换会被拒绝。",
                  )
                ) {
                  return;
                }
                void activate(device.id).catch((caught: unknown) => {
                  setActionError(
                    caught instanceof ApiError
                      ? `${caught.code}: ${caught.message}`
                      : String(caught),
                  );
                });
              }}
            >
              {switching === device.id ? "切换中…" : "切换到此设备"}
            </Button>
          )}
        </div>
      )}
      {!vla && (device.active || thor) && device.binding.status === "not_configured" && (
        <div className="banner banner-warning">
          <strong>运行面未接入。</strong>
          <span>{device.binding.detail}</span>
        </div>
      )}

      {/* Remount the surface when the device console context changes: old
          forms, previews and subscriptions must not survive a switch. */}
      <ErrorBoundary key={`${device.id}:${consoles?.context ?? "direct"}`}>
        <Outlet />
      </ErrorBoundary>
    </div>
  );
}
