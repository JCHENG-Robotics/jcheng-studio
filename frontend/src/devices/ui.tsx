import type { DeviceEntry, DeviceFunction, DeviceStatus } from "../api/types";
import { StatusChip } from "../components/ui";
import {
  accessLabel,
  dataStatusLabel,
  deviceStatusLabel,
  deviceStatusTone,
  platformStatusLabel,
  platformStatusTone,
} from "./labels";

export function DeviceStatusChip({
  status,
  detail,
}: {
  status: DeviceStatus;
  detail?: string;
}) {
  return (
    <StatusChip
      tone={deviceStatusTone(status)}
      label={deviceStatusLabel(status)}
      detail={detail ?? status}
    />
  );
}

export function PlatformStatusChip({ device }: { device: DeviceEntry }) {
  return (
    <StatusChip
      tone={platformStatusTone(device.platform_status)}
      label={platformStatusLabel(device.platform_status)}
      detail={`platform_status=${device.platform_status}`}
    />
  );
}

export function DataStatusChip({ status }: { status: DeviceEntry["data_status"] }) {
  return (
    <StatusChip
      tone={status === "measured" ? "ok" : status === "partial" ? "warning" : "neutral"}
      label={dataStatusLabel(status)}
      detail={`data_status=${status}`}
    />
  );
}

export function StatusDot({ status }: { status: DeviceStatus }) {
  const tone = deviceStatusTone(status);
  return (
    <span
      className={`device-status-dot device-status-dot-${tone}`}
      title={deviceStatusLabel(status)}
      aria-label={deviceStatusLabel(status)}
    />
  );
}

export function FunctionRow({
  device,
  item,
  compact = false,
}: {
  device: DeviceEntry;
  item: DeviceFunction;
  compact?: boolean;
}) {
  return (
    <div className={`device-function-row${compact ? " device-function-row-compact" : ""}`}>
      <div className="device-function-main">
        <div className="device-function-title">
          <strong>{item.title}</strong>
          <span className="device-function-capability">{item.capability_title}</span>
          <span className="device-function-access">{accessLabel(item.access)}</span>
          {item.phase && <span className="device-function-phase">{item.phase}</span>}
        </div>
        <p className="device-function-description">{item.description}</p>
        <p className="device-function-detail">{item.detail}</p>
      </div>
      <div className="device-function-status">
        <DeviceStatusChip status={item.status} detail={item.detail} />
      </div>
      {!compact && (
        <span className="device-function-route" aria-hidden="true">
          {device.id}/{item.route || "overview"}
        </span>
      )}
    </div>
  );
}

export function FunctionSummary({ device }: { device: DeviceEntry }) {
  const entries = Object.entries(device.function_summary) as Array<
    [DeviceStatus, number]
  >;
  if (entries.length === 0) {
    return null;
  }
  return (
    <span className="device-function-summary">
      {entries.map(([status, count]) => (
        <span key={status} className="device-function-summary-item">
          <StatusDot status={status} />
          {deviceStatusLabel(status)} {count}
        </span>
      ))}
    </span>
  );
}
