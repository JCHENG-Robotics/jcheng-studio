import type { DeviceEntry } from "../../api/types";
import { Card, KeyValue, StatusChip } from "../../components/ui";
import { DataStatusChip, DeviceStatusChip } from "../../devices/ui";

export function Ar5Profile({ device }: { device: DeviceEntry }) {
  return (
    <div className="page">
      <div className="grid grid-2">
        <Card title="档案来源" subtitle="厂商公开事实；本地零资产">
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

        <Card title="验证状态" subtitle="不是本地能力或安全声明">
          <div className="kv-list">
            <KeyValue label="验证">
              <StatusChip tone="warning" label="Unverified" />
            </KeyValue>
            <KeyValue label="本地资产">无 SDK、URDF、控制器、标定或实测数据</KeyValue>
            <KeyValue label="使用条件">P4 六项身份门禁全部有出处后才能进入 P5</KeyValue>
          </div>
          <p className="footnote">
            档案中的关节范围、控制模式与反馈项都是厂商公开资料，不是本地测量，
            不得用于规划、限位检查或部署。
          </p>
        </Card>
      </div>

      <Card title="设备事实" subtitle="厂商公布">
        <div className="device-fact-grid">
          {device.facts.map((fact) => (
            <div key={fact.label} className="device-fact">
              <span>{fact.label}</span>
              <strong>{fact.value}</strong>
            </div>
          ))}
        </div>
      </Card>

      <Card title="未确认项" subtitle="身份门禁与平台计划">
        <ul className="device-check-list">
          {device.contexts.map((item) => (
            <li key={item.label}>
              <strong>{item.label}：</strong>
              {item.value}
            </li>
          ))}
        </ul>
      </Card>

      <Card title="官方来源" subtitle="外部链接；访问日期 2026-11-28">
        <ul className="device-source-list">
          {device.sources.map((source) => (
            <li key={source}>
              <a href={source} target="_blank" rel="noreferrer">
                {source}
              </a>
            </li>
          ))}
        </ul>
      </Card>
    </div>
  );
}
