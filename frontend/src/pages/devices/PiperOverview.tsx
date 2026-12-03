import { Link } from "react-router-dom";
import type { DeviceEntry } from "../../api/types";
import { Card, KeyValue } from "../../components/ui";
import { useDeviceCatalog } from "../../devices/DeviceCatalog";
import { DeviceStatusChip } from "../../devices/ui";

export function PiperOverview({ device }: { device: DeviceEntry }) {
  const { catalog } = useDeviceCatalog();

  return (
    <div className="page">
      <Card title="接入状态" subtitle="Studio 只通过 HTTP/WS 读取；不打开 CAN 设备">
        <div className="kv-list">
          <KeyValue label="绑定">
            <DeviceStatusChip
              status={device.binding.status}
              detail={device.binding.detail}
            />
          </KeyValue>
          <KeyValue label="传输">只读 /v1（HTTP）；无 DDS、无 CAN、无厂商 SDK</KeyValue>
          <KeyValue label="本后端">ARMPI_DEVICE={catalog?.active_device_id ?? "—"}</KeyValue>
          <KeyValue label="本工作区">{device.active ? "已绑定" : "未绑定（档案视图）"}</KeyValue>
          <KeyValue label="运行时权威">jcheng-system 的 per-robot robot-profile v2</KeyValue>
        </div>
        <p className="footnote">{device.binding.note}</p>
      </Card>

      <Card
        title="相机画面"
        subtitle="Studio 不打开相机；图像由 Orin 上唯一的相机进程产出，示教采集页按需显示。"
        actions={
          <Link className="link-button" to={`/devices/${device.id}/teach`}>
            进入示教采集 →
          </Link>
        }
      >
        <p className="hint">
          两路相机现在只由 Orin 上的唯一相机进程打开；Studio 既不取流也不打开设备。
          需要看画面时进入示教采集页，由采集服务转发。
        </p>
      </Card>

      <div className="banner banner-fault">
        <strong>PiPER X 无抱闸。</strong>
        <span>
          快速软件停止会让关节进入阻尼模式，臂可能缓降；Studio 不是急停，也不替代物理断电。
          任何实机动作仍需逐次、显式的操作员授权。
        </span>
      </div>
    </div>
  );
}
