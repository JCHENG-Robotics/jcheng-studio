import { Link, Outlet, useParams } from "react-router-dom";
import { StatusChip } from "../../components/ui";
import { useDeviceCatalog, useDevice } from "../../devices/DeviceCatalog";
import {
  DataStatusChip,
  DeviceStatusChip,
  PlatformStatusChip,
} from "../../devices/ui";

export function DeviceWorkspace() {
  const { deviceId } = useParams<{ deviceId: string }>();
  const { catalog, loading, error } = useDeviceCatalog();
  const device = useDevice(deviceId);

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
            {device.active ? (
              <StatusChip tone="ok" label="本后端已绑定" detail="ARMPI_DEVICE" />
            ) : (
              <StatusChip
                tone="warning"
                label={`未绑定 · 后端为 ${activeDevice?.display_name ?? catalog.active_device_id}`}
                detail={device.binding.detail}
              />
            )}
          </div>
          <h1 className="page-title">{device.display_name}</h1>
          <p className="page-subtitle">{device.summary}</p>
        </div>
        <div className="device-header-chips">
          <PlatformStatusChip device={device} />
          <DataStatusChip status={device.data_status} />
          <DeviceStatusChip
            status={device.binding.status}
            detail={device.binding.detail}
          />
        </div>
      </header>

      {!device.active && (
        <div className="banner banner-warning">
          <strong>此工作区当前是档案视图。</strong>
          <span>
            本后端只绑定 {activeDevice?.display_name ?? catalog.active_device_id}。
            {device.platform_status === "planned"
              ? " 该设备仍处于 Planned / 身份门禁，切换绑定也不会启用运行面。"
              : ` 读取、执行与实时状态都需要把 ARMPI_DEVICE 切到 ${device.id} 并重启后端，并完成该设备的运行面接入。`}
          </span>
        </div>
      )}
      {device.active && device.binding.status === "not_configured" && (
        <div className="banner banner-warning">
          <strong>运行面未接入。</strong>
          <span>{device.binding.detail}</span>
        </div>
      )}

      <Outlet />
    </div>
  );
}
