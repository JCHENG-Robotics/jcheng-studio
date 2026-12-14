import { useId, useState } from "react";
import { useNavigate } from "react-router-dom";
import { ApiError } from "../../api/client";
import type { DeviceEntry } from "../../api/types";
import { EmptyState, ErrorBanner, StatusChip } from "../../components/ui";
import { Icon } from "../../features/dataset-qc/Icons";
import { deviceFamilies, type DeviceFamily } from "../../devices/deviceFamilies";
import { useDeviceCatalog } from "../../devices/DeviceCatalog";
import {
  DataStatusChip,
  DeviceStatusChip,
  FunctionSummary,
  PlatformStatusChip,
} from "../../devices/ui";

function DeviceDetails({ device }: { device: DeviceEntry }) {
  return (
    <div className="device-details">
      <div className="device-header-chips">
        <strong>{device.display_name}</strong>
        <PlatformStatusChip device={device} />
        <DataStatusChip status={device.data_status} />
      </div>
      <span className="device-id mono">{device.vendor} · {device.id}</span>
      <p>{device.summary}</p>
      <div className="device-header-chips" aria-label="设备能力">
        {device.capability_details.map((item) => (
          <span className="device-capability-tag" key={item.id}>{item.title}</span>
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
      <FunctionSummary device={device} />
    </div>
  );
}

function DeviceRow({ family, switching, hasConsoles, onSelect }: {
  family: DeviceFamily;
  switching: string | null;
  hasConsoles: boolean;
  onSelect: (device: DeviceEntry) => void;
}) {
  const [expanded, setExpanded] = useState(false);
  const detailsId = useId();
  return (
    <section className="device-row" aria-label={family.name}>
      <header className="device-identity">
        {family.image && (
          <div className="device-photo">
            <img src={family.image} alt={family.name + (family.illustration ? " 示意图" : " 产品图")} />
            {family.illustration && <span>示意图</span>}
          </div>
        )}
        <div>
          <h2>{family.name}</h2>
          <button
            type="button"
            className="device-details-toggle"
            aria-expanded={expanded}
            aria-controls={detailsId}
            onClick={() => setExpanded(!expanded)}
          >
            {expanded ? "收起详情" : "设备详情"} <Icon name="down" size={15} />
          </button>
        </div>
      </header>

      <div className="device-variants">
        {family.variants.map(({ device, label, description }) => {
          const local = device?.binding.kind === "local_workstation";
          const busy = switching === device?.id;
          const action = busy ? "切换中…" : local ? "进入工作站"
            : hasConsoles && !device?.active && device?.binding.kind !== "thor_monitor" ? "切换并进入" : "进入工作区";
          return (
            <button
              key={device?.id ?? label}
              type="button"
              className={device ? "device-variant" : "device-variant device-variant-preview"}
              disabled={!device || !!switching}
              aria-current={device?.active || undefined}
              aria-busy={busy || undefined}
              onClick={() => device && onSelect(device)}
            >
              <span className="variant-info">
                <span className="variant-heading">
                  <strong>{label}</strong>
                  {device && <DeviceStatusChip status={device.binding.status} detail={device.binding.detail} />}
                </span>
                <span className="variant-description">{description}</span>
              </span>
              {family.variants.length === 1 && device && device.capability_details.length > 0 && (
                <span className="variant-capabilities">
                  <span>设备能力</span>
                  <span>{device.capability_details.map((item) => item.title).join("、")}</span>
                </span>
              )}
              <span className="variant-footer">
                {device?.active && <span className="variant-current"><Icon name="check" size={16} />当前控制台</span>}
                {device ? (
                  <span className="device-enter">{action}<Icon name="chevron" size={16} /></span>
                ) : (
                  <span className="variant-unavailable">
                    <svg width="15" height="15" viewBox="0 0 24 24" fill="none"
                      stroke="currentColor" strokeWidth="1.8" aria-hidden="true">
                      <rect x="5" y="10" width="14" height="11" rx="2" />
                      <path d="M8 10V7a4 4 0 0 1 8 0v3M12 14v3" />
                    </svg>
                    暂未开放
                  </span>
                )}
              </span>
            </button>
          );
        })}
      </div>

      <div className="device-details-panel" id={detailsId} hidden={!expanded}>
        {expanded && family.variants.map(({ device }) =>
          device && <DeviceDetails key={device.id} device={device} />
        )}
      </div>
    </section>
  );
}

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
  if (!catalog?.devices.length) {
    return <EmptyState title="设备目录为空" />;
  }

  const active = catalog.devices.find(
    (device) => device.id === catalog.active_device_id,
  );
  const families = deviceFamilies(catalog.devices);

  const select = async (device: DeviceEntry) => {
    setActionError(null);
    if (device.active || ["local_workstation", "thor_monitor"].includes(device.binding.kind) || !consoles) {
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
            选择配置进入工作区。入口状态仅反映接入情况，实机状态请在工作区查看。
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
            label={`${families.length} 款设备 · ${catalog.devices.length} 个已登记配置`}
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
        <strong>当前绑定 {active?.display_name ?? catalog.active_device_id}</strong>
        <span>{active?.binding.detail ?? "目录中没有该设备"}</span>
        <span className="muted">
          {consoles
            ? "运动中、租约生效或停止锁存时无法切换控制台。"
            : "本页仅切换视图。更改运行绑定需设置 ARMPI_DEVICE 并重启后端。"}
        </span>
      </div>

      <div className="device-list">
        {families.map((family) => (
          <DeviceRow
            key={family.id}
            family={family}
            switching={switching}
            hasConsoles={!!consoles}
            onSelect={select}
          />
        ))}
      </div>

      <p className="footnote">
        设备资料来自 jcheng-devices 只读快照和现场工作站配置。运行状态以设备网关和采集服务的报告为准。
      </p>
    </div>
  );
}
