import type { DeviceEntry } from "../../api/types";
import { Card, StatusChip } from "../../components/ui";
import { DeviceStatusChip } from "../../devices/ui";

export function PiperJoints({ device }: { device: DeviceEntry }) {
  const readable =
    device.binding.status === "read_only" || device.binding.status === "available";

  return (
    <div className="page">
      <div className={`banner ${readable ? "banner-simulation" : "banner-warning"}`}>
        <DeviceStatusChip
          status={device.binding.status}
          detail={device.binding.detail}
        />
        <span>
          {readable
            ? "只读 /v1 已连接，但本页仍只展示登记档案；实时关节反馈在 P2 反馈面板接入后显示。"
            : "没有实时关节反馈：P2 只读后端未接入。下表是登记限位，不是安全包络。"}
        </span>
      </div>

      <Card
        title="关节与登记限位"
        subtitle="取官方手册与官方 URDF/pyAgxArm 预设的逐关节交集；全部未实测"
        actions={<StatusChip tone="warning" label="Unverified" />}
      >
        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>关节</th>
                <th>下限</th>
                <th>上限</th>
                <th>最大速度</th>
                <th>已实测</th>
                <th>说明</th>
              </tr>
            </thead>
            <tbody>
              {device.joints.map((joint) => (
                <tr key={joint.name}>
                  <td className="mono">{joint.name}</td>
                  <td className="mono">{joint.min_deg.toFixed(1)}°</td>
                  <td className="mono">{joint.max_deg.toFixed(1)}°</td>
                  <td className="mono">
                    {joint.max_velocity_deg_s === null
                      ? "—"
                      : `${joint.max_velocity_deg_s.toFixed(0)}°/s`}
                  </td>
                  <td>
                    <StatusChip
                      tone={joint.verified ? "ok" : "warning"}
                      label={joint.verified ? "是" : "否"}
                    />
                  </td>
                  <td>{joint.note}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="footnote">
          这些值是登记数据：两份官方来源的关节范围并不一致，本表取交集。
          固件里配置的限位可编辑，必须在交付单元上读取；J4/J5 的符号随固件版本变化。
        </p>
      </Card>

      <div className="grid grid-2">
        <Card title="读数前置条件" subtitle="P2 只读接入的出口条件">
          <ul className="device-check-list">
            <li>确认 Orin 上两路 candleLight 的通道拓扑，哪一路对应左/右臂。</li>
            <li>读取交付单元的固件版本与配置限位，不照抄 URDF 或预设。</li>
            <li>确认 J4/J5 的符号与零位偏移；未确认前不做限位判定。</li>
            <li>30 min 只读，writes=0，实测与 pyAgxArm 读数一致。</li>
            <li>记录证据到该平台独立的 evidence 目录，不迁移 ArmPi 的 Verified。</li>
          </ul>
        </Card>

        <Card title="反馈语义" subtitle="Studio 只显示有来源的数据">
          <div className="kv-list">
            <div className="key-value">
              <span className="key-value-label">测量值</span>
              <span className="key-value-value">
                CAN 反馈（joint position/velocity/effort、TCP pose、motor status）
              </span>
            </div>
            <div className="key-value">
              <span className="key-value-label">命令缓存</span>
              <span className="key-value-value">
                /joint_states 一类的命令回显不作为测量，不参与完成判定
              </span>
            </div>
            <div className="key-value">
              <span className="key-value-label">缺失时</span>
              <span className="key-value-value">
                显示 Unavailable 与年龄，不填 0，不沿用上一次命令值
              </span>
            </div>
          </div>
          <p className="footnote">
            本页没有轮询 /v1，也没有打开 CAN。实时反馈必须走 P2 的只读后端。
          </p>
        </Card>
      </div>
    </div>
  );
}
