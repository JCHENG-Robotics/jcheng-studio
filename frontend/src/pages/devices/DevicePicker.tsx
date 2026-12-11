import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { ApiError } from "../../api/client";
import type { DeviceEntry } from "../../api/types";
import { EmptyState, ErrorBanner, StatusChip } from "../../components/ui";
import { useDeviceCatalog } from "../../devices/DeviceCatalog";
import {
  DataStatusChip,
  DeviceStatusChip,
  FunctionSummary,
  PlatformStatusChip,
} from "../../devices/ui";

export function DevicePicker() {
  const navigate = useNavigate();
  const { catalog, consoles, loading, error, switching, activate, reload } =
    useDeviceCatalog();
  const [actionError, setActionError] = useState<string | null>(null);

  if (loading && !catalog) {
    return <EmptyState title="正在读取设备目录…">需要后端 /api/devices。</EmptyState>;
  }
  if (error && !catalog) {
    return (
      <div className="page">
        <EmptyState title="设备目录不可用">
          {error}
          <button type="button" className="link-button" onClick={reload}>
            重试
          </button>
        </EmptyState>
      </div>
    );
  }
  if (!catalog) {
    return <EmptyState title="设备目录为空" />;
  }

  const active = catalog.devices.find(
    (device) => device.id === catalog.active_device_id,
  );
  const switchingConsole = Boolean(switching);

  const select = async (device: DeviceEntry) => {
    setActionError(null);
    if (device.active || device.binding.kind === "local_workstation") {
      navigate(`/devices/${device.id}`);
      return;
    }
    if (!consoles) {
      navigate(`/devices/${device.id}`);
      return;
    }
    const entry = consoles.consoles.find((item) => item.device_id === device.id);
    const detail =
      entry?.mode === "hardware"
        ? "该控制台是 hardware 模式；切换前请确认没有在飞运动或租约。"
        : "切换只改控制台视图，不重启进程、不获取租约。";
    if (
      !window.confirm(
        `切换到 ${device.display_name} 的控制台？\n${detail}\n` +
          "运动、租约、停止锁存期间切换会被拒绝。",
      )
    ) {
      return;
    }
    try {
      await activate(device.id);
      navigate(`/devices/${device.id}`);
    } catch (caught) {
      setActionError(
        caught instanceof ApiError
          ? `${caught.code}: ${caught.message}`
          : String(caught),
      );
    }
  };

  return (
    <div className="page device-picker">
      <header className="page-header">
        <div>
          <h1 className="page-title">选择设备</h1>
          <p className="page-subtitle">
            先选设备，再进入它自己的能力工作区。每个工作区只显示该设备特性启用的功能；
            未接入或未实现的功能保留入口并说明原因，不隐藏。
          </p>
        </div>
        <div className="page-actions">
          <StatusChip
            tone="neutral"
            label={`目录 ${catalog.catalog_version}`}
            detail={`catalog_hash=${catalog.catalog_hash}`}
          />
          <StatusChip
            tone="info"
            label={`${catalog.devices.length} 台设备`}
            detail={catalog.devices.map((device) => device.id).join(", ")}
          />
          {consoles && (
            <StatusChip
              tone="ok"
              label={`控制台 ${consoles.consoles.length}`}
              detail={`config=${consoles.config_hash.slice(0, 19)}…`}
            />
          )}
        </div>
      </header>

      {actionError && (
        <ErrorBanner message={actionError} onDismiss={() => setActionError(null)} />
      )}

      <div className="banner banner-warning">
        <strong>运行绑定：{active?.display_name ?? catalog.active_device_id}</strong>
        <span>
          {active
            ? `（${active.binding.detail}）`
            : "（目录中没有该设备）"}
        </span>
        <span className="muted">
          {consoles
            ? "选择设备会切换控制台逻辑后端；每个设备有独立的适配器、状态和 DB，运动/租约/停止锁存期间拒绝切换。"
            : "本页只切换查看；真正的运行时绑定是后端启动参数 ARMPI_DEVICE，切换后需重启后端。"}
        </span>
      </div>

      <div className="device-grid">
        {catalog.devices.map((device) => (
          <div
            key={device.id}
            role="button"
            tabIndex={0}
            aria-disabled={switchingConsole}
            className={`device-card${device.active ? " device-card-active" : ""}${
              switching === device.id ? " device-card-busy" : ""
            }`}
            onClick={() => {
              if (!switchingConsole) void select(device);
            }}
            onKeyDown={(event) => {
              if (event.key === "Enter" || event.key === " ") {
                event.preventDefault();
                if (!switchingConsole) void select(device);
              }
            }}
          >
            <header className="device-card-header">
              <div>
                <span className="device-vendor">{device.vendor}</span>
                <h2 className="device-name">{device.display_name}</h2>
                <span className="device-id mono">{device.id}</span>
              </div>
              <PlatformStatusChip device={device} />
            </header>

            <p className="device-summary">{device.summary}</p>

            <div className="device-card-status">
              <DeviceStatusChip
                status={device.binding.status}
                detail={device.binding.detail}
              />
              {device.active && (
                <StatusChip tone="ok" label="当前控制台" detail="active console" />
              )}
              {consoles && !device.active && (
                <StatusChip
                  tone="info"
                  label="可切换"
                  detail="console router"
                />
              )}
              <DataStatusChip status={device.data_status} />
            </div>

            <div className="device-capabilities" aria-label="设备能力">
              {device.capability_details.map((capability) => (
                <span key={capability.id} className="device-capability-tag">
                  {capability.title}
                </span>
              ))}
            </div>

            <dl className="device-facts-compact">
              {device.facts.slice(0, 4).map((fact) => (
                <div key={fact.label}>
                  <dt>{fact.label}</dt>
                  <dd>{fact.value}</dd>
                </div>
              ))}
            </dl>

            <footer className="device-card-footer">
              <FunctionSummary device={device} />
              <span className="device-enter">
                {switching === device.id
                  ? "切换中…"
                  : device.active
                    ? "进入工作区 →"
                    : consoles
                      ? "切换并进入 →"
                      : "进入工作区 →"}
              </span>
            </footer>
          </div>
        ))}
      </div>

      <p className="footnote">
        设备身份、能力与事实来自 jcheng-devices 的只读快照（2026-11-28）。本目录是
        Studio 的展示投影，不是设备事实源、不是安全包络，也不替代 jcheng-system 的
        robot-profile 运行时权威。Studio 不打开任何设备。
      </p>
    </div>
  );
}
