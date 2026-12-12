import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { ApiError } from "../../api/client";
import type { DeviceEntry } from "../../api/types";
import { EmptyState, ErrorBanner } from "../../components/ui";
import { useDeviceCatalog } from "../../devices/DeviceCatalog";
import {
  DataStatusChip,
  DeviceStatusChip,
  StatusDot,
  PlatformStatusChip,
} from "../../devices/ui";

export function DevicePicker() {
  const navigate = useNavigate();
  const { catalog, consoles, loading, error, switching, activate, reload } =
    useDeviceCatalog();
  const [inspectId, setInspectId] = useState<string>();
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

  const selected = catalog.devices.find((device) => device.id === inspectId)
    ?? active ?? catalog.devices[0];
  if (!selected) return <EmptyState title="设备目录为空" />;

  return (
    <main className="page device-picker fleet-home">
      <header className="fleet-heading">
        <h1>设备工作区</h1>
        <span>{catalog.devices.length} 台已登记设备</span>
      </header>
      {actionError && <ErrorBanner message={actionError} onDismiss={() => setActionError(null)} />}
      <section className="fleet-panel" aria-label="选择设备">
        <div className="fleet-list" aria-label="设备列表">
          {catalog.devices.map(device => (
            <button type="button" key={device.id} aria-pressed={selected.id === device.id}
              onClick={() => setInspectId(device.id)}>
              <span>{device.vendor}</span>
              <strong>{device.display_name}</strong>
              <StatusDot status={device.binding.status} />
            </button>
          ))}
        </div>
        <article className="fleet-detail" aria-label="所选设备">
          <div className="fleet-status"><PlatformStatusChip device={selected} />
            <DeviceStatusChip status={selected.binding.status} detail={selected.binding.detail} /></div>
          <h2>{selected.display_name}</h2>
          <p>{selected.summary}</p>
          <div className="device-capabilities" aria-label="设备能力">
            {selected.capability_details.map(item => <span key={item.id} className="device-capability-tag">{item.title}</span>)}
          </div>
          <dl>{selected.facts.slice(0, 4).map(fact => <div key={fact.label}>
            <dt>{fact.label}</dt><dd>{fact.value}</dd>
          </div>)}</dl>
          <div className="fleet-enter"><button type="button" disabled={switchingConsole}
            onClick={() => void select(selected)}>{switchingConsole ? "正在切换…" : "进入设备工作区"}</button>
            <DataStatusChip status={selected.data_status} /></div>
        </article>
      </section>
      <section aria-label="数据工作台" className="fleet-tools">
        <Link to="/capture-workbench"><strong>数据采集工作台</strong>
          <span>选择采集主机，录制和保存回合</span></Link>
        <Link to="/data-review"><strong>数据审查工作台</strong>
          <span>查看回合、审核数据和导出结果</span></Link>
      </section>
    </main>
  );
}
