import type { DeviceEntry } from "../../api/types";
import { Card, KeyValue, StatusChip } from "../../components/ui";
import { useDeviceCatalog } from "../../devices/DeviceCatalog";
import { DeviceStatusChip, FunctionRow } from "../../devices/ui";

export function PiperOverview({ device }: { device: DeviceEntry }) {
  const { catalog } = useDeviceCatalog();
  return (
    <div className="page">
      <div className="grid grid-2">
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
      </div>

      <Card
        title="关键事实"
        subtitle="厂商数据 + Orin 单元小范围实测；不是安全包络"
        actions={<StatusChip tone="warning" label="Partially verified" detail="小范围零位/跟踪已实测；极限未实测" />}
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

      <div className="grid grid-2">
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

        <Card title="配件" subtitle="独立设备档案；能力不并入臂档案">
          {device.accessories.length === 0 ? (
            <p className="muted">没有登记配件。</p>
          ) : (
            <div className="device-accessory-list">
              {device.accessories.map((accessory) => (
                <div key={accessory.id} className="device-accessory">
                  <div>
                    <strong>{accessory.display_name}</strong>
                    <p>{accessory.note}</p>
                    <span className="mono muted">{accessory.id}</span>
                    {accessory.profile_sha256 && (
                      <span className="mono muted">
                        sha256:{accessory.profile_sha256.slice(0, 12)}…
                      </span>
                    )}
                  </div>
                </div>
              ))}
            </div>
          )}
        </Card>
      </div>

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
        <strong>PiPER X 无抱闸。</strong>
        <span>
          快速软件停止会让关节进入阻尼模式，臂可能缓降；Studio 不是急停，也不替代物理断电。
          任何实机动作仍需逐次、显式的操作员授权。
        </span>
      </div>
    </div>
  );
}
