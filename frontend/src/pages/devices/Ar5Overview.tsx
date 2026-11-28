import { Link } from "react-router-dom";
import type { DeviceEntry } from "../../api/types";
import { Card, StatusChip } from "../../components/ui";
import { DataStatusChip, DeviceStatusChip, PlatformStatusChip } from "../../devices/ui";

const IDENTITY_GATE = [
  "厂商与型号：珞石 AR5 还是其他厂商？",
  "控制器拓扑：一控双腕，还是两套控制器？",
  "SDK 与许可：Rokae ROS 2 包、依赖使用条款。",
  "EtherCAT 主站与实时性：主机、RT 内核、周期。",
  "URDF / 关节符号 / 限位。",
  "夹爪型号、行程、控制接口。",
];

export function Ar5Overview({ device }: { device: DeviceEntry }) {
  return (
    <div className="page">
      <div className="banner banner-warning">
        <strong>P4 身份门禁未通过。</strong>
        <span>
          任一项未知时，AR5 保持 planned：不写后端、不改登记、不接 DDS、不规划运动。
        </span>
        <DeviceStatusChip
          status={device.binding.status}
          detail={device.binding.detail}
        />
      </div>

      <div className="grid grid-2">
        <Card title="身份门禁" subtitle="平台转向文档 P4 的六项">
          <ol className="device-step-list">
            {IDENTITY_GATE.map((item) => (
              <li key={item}>
                <StatusChip tone="warning" label="待确认" />
                <span>{item}</span>
              </li>
            ))}
          </ol>
          <p className="footnote">
            六项都有出处或明确写“未知”之后，才进入 P5 只读与双臂。
          </p>
        </Card>

        <Card title="平台角色" subtitle="第二阶段双臂，不是当前执行臂">
          <div className="kv-list">
            <div className="key-value">
              <span className="key-value-label">生态角色</span>
              <span className="key-value-value">
                第二阶段双臂；P5 单臂只读 → 顺序动作 → 协调动作。
              </span>
            </div>
            <div className="key-value">
              <span className="key-value-label">当前执行臂</span>
              <span className="key-value-value">PiPER X（P3）</span>
            </div>
            <div className="key-value">
              <span className="key-value-label">数据状态</span>
              <DataStatusChip status={device.data_status} />
            </div>
            <div className="key-value">
              <span className="key-value-label">本地资产</span>
              <span className="key-value-value">
                无 SDK、URDF、控制器、标定或实测数据。
              </span>
            </div>
          </div>
          <Link className="link-button" to={`/devices/${device.id}/profile`}>
            查看登记的厂商公开事实 →
          </Link>
        </Card>
      </div>

      <Card
        title="厂商公开事实"
        subtitle="只用于登记；不是本地能力、精度或安全声明"
        actions={<PlatformStatusChip device={device} />}
      >
        <div className="device-fact-grid">
          {device.facts.map((fact) => (
            <div key={fact.label} className="device-fact">
              <span>{fact.label}</span>
              <strong>{fact.value}</strong>
            </div>
          ))}
        </div>
      </Card>

      <Card title="未确认项" subtitle="在身份门禁通过前保持 Unknown">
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
