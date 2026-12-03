import { Link } from "react-router-dom";
import type { DeviceEntry } from "../../api/types";
import { Card, KeyValue, StatusChip } from "../../components/ui";
import { DataStatusChip, DeviceStatusChip, FunctionRow } from "../../devices/ui";

export function PiperProfile({ device }: { device: DeviceEntry }) {
  return (
    <div className="page">
      <div className="grid grid-2">
        <Card
          title="档案来源"
          subtitle="只读快照；运行时权威不在 Studio"
          actions={
            <StatusChip
              tone="warning"
              label="Partially verified"
              detail="小范围零位/跟踪已实测；极限未实测"
            />
          }
        >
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
          <p className="footnote">
            该快照取自 jcheng-devices 工作树（2026-11-28）；该仓库当时尚未提交
            这批设备登记更新。档案哈希在设备登记工作落地后需要重算。
          </p>
        </Card>

        <Card title="验证与限制" subtitle="厂商公开事实 ≠ 本地实测">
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

      <Card title="阶段前置" subtitle="平台转向文档的 P2 / P3 顺序">
        <ol className="device-step-list">
          <li>
            <strong>P2 · 只读接入</strong>
            <span>30 min 只读、writes=0、实测与 SDK 读数一致；通道拓扑记录在案。</span>
          </li>
          <li>
            <strong>P3a · 示教捕获</strong>
            <span>leader 只读适配器；先验证不使能、不下发也能读反馈。</span>
          </li>
          <li>
            <strong>P3b · 离线回放</strong>
            <span>复用 SafetySupervisor 判定，决策一致率 100%，回放不执行运动。</span>
          </li>
          <li>
            <strong>P3c · 受监督执行</strong>
            <span>仅经 ExecuteMotion；逐帧 CAN 确认；停止中止在飞帧。</span>
          </li>
        </ol>
        <p className="footnote">
          网关未配置或未就绪时，读取与回放入口显示不可用状态并说明原因；入口不隐藏。
        </p>
      </Card>

      <Card title="设备事实" subtitle="厂商公布；未在本地测量">
        <div className="device-fact-grid">
          {device.facts.map((fact) => (
            <div key={fact.label} className="device-fact">
              <span>{fact.label}</span>
              <strong>{fact.value}</strong>
            </div>
          ))}
        </div>
      </Card>

      <Card
        title="关节表"
        subtitle="登记限位与速度；完整说明见“关节与限位”页"
        actions={
          <Link className="link-button" to={`/devices/${device.id}/joints`}>
            查看关节页 →
          </Link>
        }
      >
        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>关节</th>
                <th>范围</th>
                <th>最大速度</th>
                <th>限位实测</th>
              </tr>
            </thead>
            <tbody>
              {device.joints.map((joint) => (
                <tr key={joint.name}>
                  <td className="mono">{joint.name}</td>
                  <td className="mono">
                    {joint.min_deg.toFixed(1)}° … {joint.max_deg.toFixed(1)}°
                  </td>
                  <td className="mono">
                    {joint.max_velocity_deg_s === null
                      ? "—"
                      : `${joint.max_velocity_deg_s.toFixed(0)}°/s`}
                  </td>
                  <td>
                    <StatusChip
                      tone={joint.verified ? "ok" : "warning"}
                      label={joint.verified ? "已测" : "未测"}
                    />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>

      <Card title="能力" subtitle="由设备档案的能力 id 决定工作区入口">
        <div className="device-capability-list">
          {device.capability_details.map((capability) => (
            <div key={capability.id} className="device-capability-item">
              <div>
                <strong>{capability.title}</strong>
                <p>{capability.description}</p>
                <span className="mono muted">{capability.id}</span>
              </div>
              <DeviceStatusChip
                status={capability.status}
                detail={capability.description}
              />
            </div>
          ))}
        </div>
      </Card>

      {device.accessories.length > 0 && (
        <Card title="配件" subtitle="独立档案，不并入臂的能力">
          <div className="device-accessory-list">
            {device.accessories.map((accessory) => (
              <div key={accessory.id} className="device-accessory">
                <div>
                  <strong>{accessory.display_name}</strong>
                  <span className="mono muted">{accessory.id}</span>
                  <p>{accessory.note}</p>
                  <span className="mono muted">{accessory.profile_ref}</span>
                  {accessory.profile_sha256 && (
                    <span className="mono muted">
                      sha256:{accessory.profile_sha256.slice(0, 16)}…
                    </span>
                  )}
                </div>
              </div>
            ))}
          </div>
        </Card>
      )}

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

      <Card
        title="功能与状态"
        subtitle="入口按能力启用；未实现的功能保留为 planned"
      >
        <div className="device-function-list">
          {device.functions.map((item) => (
            <FunctionRow key={item.id} device={device} item={item} />
          ))}
        </div>
      </Card>

      <div className="banner banner-fault">
        <strong>这不是安全包络。</strong>
        <span>
          规划、限位检查与部署必须使用 jcheng-system 的 robot-profile v2，并在实机上
          重新测量关节范围、符号、零位与工作空间。
        </span>
      </div>
    </div>
  );
}
