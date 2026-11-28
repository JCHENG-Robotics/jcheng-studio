import { Link } from "react-router-dom";
import { EmptyState, StatusChip } from "../../components/ui";
import { useDeviceCatalog } from "../../devices/DeviceCatalog";
import {
  DataStatusChip,
  DeviceStatusChip,
  FunctionSummary,
  PlatformStatusChip,
} from "../../devices/ui";

export function DevicePicker() {
  const { catalog, loading, error, reload } = useDeviceCatalog();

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
        </div>
      </header>

      <div className="banner banner-warning">
        <strong>运行绑定：{active?.display_name ?? catalog.active_device_id}</strong>
        <span>
          {active
            ? `（${active.binding.detail}）`
            : "（目录中没有该设备）"}
        </span>
        <span className="muted">
          本页只切换查看；真正的运行时绑定是后端启动参数 ARMPI_DEVICE，切换后需重启后端。
          进入非绑定设备时，工作区会明确标注“未接入”。
        </span>
      </div>

      <div className="device-grid">
        {catalog.devices.map((device) => (
          <Link
            key={device.id}
            to={`/devices/${device.id}`}
            className={`device-card${device.active ? " device-card-active" : ""}`}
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
                <StatusChip tone="ok" label="本后端已绑定" detail="ARMPI_DEVICE" />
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
              <span className="device-enter">进入工作区 →</span>
            </footer>
          </Link>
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
