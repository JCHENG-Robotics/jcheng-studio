import type { DeviceEntry } from "../../api/types";
import { Card, KeyValue } from "../../components/ui";
import { DataStatusChip, DeviceStatusChip } from "../../devices/ui";

export function TitanAgxProfile({ device }: { device: DeviceEntry }) {
  return (
    <div className="page">
      <div className="grid grid-2">
        <Card title="档案来源" subtitle="Studio 设备目录投影">
          <div className="kv-list">
            <KeyValue label="设备 ID">
              <span className="mono">{device.id}</span>
            </KeyValue>
            <KeyValue label="档案版本">{device.profile_version ?? "—"}</KeyValue>
            <KeyValue label="档案路径">
              <span className="mono">{device.profile_ref}</span>
            </KeyValue>
            <KeyValue label="档案 SHA-256">
              <span className="mono break-all">
                {device.profile_sha256 ?? "未记录"}
              </span>
            </KeyValue>
            <KeyValue label="数据状态">
              <DataStatusChip status={device.data_status} />
            </KeyValue>
            <KeyValue label="绑定">
              <DeviceStatusChip
                status={device.binding.status}
                detail={device.binding.detail}
              />
            </KeyValue>
          </div>
        </Card>

        <Card title="现场验证">
          <div className="kv-list">
            <KeyValue label="状态">ERCS → NRP 镜像</KeyValue>
            <KeyValue label="采集">头部及双腕相机与 ERCS 回合记录</KeyValue>
            <KeyValue label="操控">ERCS Operator</KeyValue>
          </div>
        </Card>
      </div>

      <Card title="设备事实">
        <div className="device-fact-grid">
          {device.facts.map((fact) => (
            <div key={fact.label} className="device-fact">
              <span>{fact.label}</span>
              <strong>{fact.value}</strong>
            </div>
          ))}
        </div>
      </Card>

      <Card title="接口与兼容性">
        <ul className="device-check-list">
          {device.contexts.map((item) => (
            <li key={item.label}>
              <strong>{item.label}：</strong>
              {item.value}
            </li>
          ))}
        </ul>
      </Card>

    </div>
  );
}
