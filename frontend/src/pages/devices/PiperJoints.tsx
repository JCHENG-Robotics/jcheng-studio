import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { api, ApiError } from "../../api/client";
import type { DeviceEntry } from "../../api/types";
import { Button, Card, ErrorBanner, StatusChip } from "../../components/ui";
import { DeviceStatusChip } from "../../devices/ui";
import { PiperExecute } from "./PiperExecute";

export function PiperJoints({ device }: { device: DeviceEntry }) {
  const navigate = useNavigate();
  const [arriving, setArriving] = useState<string | null>(null);
  const [arriveError, setArriveError] = useState<string | null>(null);
  const readable =
    device.binding.status === "read_only" || device.binding.status === "available";
  const canPlan = device.active && device.binding.status === "available";

  const arrive = async (poseId: string) => {
    setArriveError(null);
    setArriving(poseId);
    try {
      const plan = await api.piperReplayPosePlan(poseId);
      navigate(
        `/devices/${device.id}/joints?trajectory=${encodeURIComponent(plan.id)}`,
      );
    } catch (caught) {
      setArriveError(
        caught instanceof ApiError ? `${caught.code}: ${caught.message}` : String(caught),
      );
    } finally {
      setArriving(null);
    }
  };

  return (
    <div className="page">
      <div className={`banner ${readable ? "banner-simulation" : "banner-warning"}`}>
        <DeviceStatusChip
          status={device.binding.status}
          detail={device.binding.detail}
        />
        <span>
          {readable
            ? "只读 /v1 已连接；登记档案见下表，实时实测与回放在页面下方。"
            : "下表是登记限位，不是安全包络；回放网关启用后，实时实测在页面下方显示。"}
        </span>
      </div>

      {arriveError && (
        <ErrorBanner message={arriveError} onDismiss={() => setArriveError(null)} />
      )}

      <Card
        title="关节与登记限位"
        subtitle="取官方手册与官方 URDF/pyAgxArm 预设的逐关节交集；限位未实测，小范围零位/跟踪已实测（2026-11-29）"
        actions={<StatusChip tone="warning" label="Partially verified" detail="限位为登记数据；小范围零位/跟踪已实测" />}
      >
        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>关节</th>
                <th>下限</th>
                <th>上限</th>
                <th>最大速度</th>
                <th>限位实测</th>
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
          2026-11-29 的 R38 小范围会话已实测零点与 j2/j3/j4 正反向跟踪；关节极限、
          速度上限与夹爪完整行程仍未实测。固件里配置的限位可编辑，必须在交付单元上
          读取；J4/J5 的符号随固件版本变化。
        </p>
      </Card>

      {device.poses.length > 0 && (
        <Card
          title="登记位姿"
          subtitle="命名关节位姿；登记值，不是安全包络"
          actions={
            <StatusChip
              tone="info"
              label={`${device.poses.length} 个位姿`}
              detail={device.poses.map((pose) => pose.id).join(", ")}
            />
          }
        >
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>位姿</th>
                  {device.joints.map((joint) => (
                    <th key={joint.name}>{joint.name.replace("joint", "j")}</th>
                  ))}
                  <th>记录</th>
                  <th>操作</th>
                </tr>
              </thead>
              <tbody>
                {device.poses.map((pose) => (
                  <tr key={pose.id}>
                    <td>
                      <strong>{pose.label}</strong>
                      <div className="pose-source muted">{pose.source}</div>
                      {pose.note && (
                        <div className="pose-source muted">{pose.note}</div>
                      )}
                    </td>
                    {device.joints.map((joint) => (
                      <td key={joint.name} className="mono">
                        {pose.joints_deg[joint.name]?.toFixed(3)}°
                      </td>
                    ))}
                    <td>
                      <StatusChip
                        tone={pose.verified ? "ok" : "warning"}
                        label={pose.verified ? "实机记录" : "未实测"}
                        detail={pose.source}
                      />
                    </td>
                    <td>
                      <Button
                        variant="secondary"
                        onClick={() => void arrive(pose.id)}
                        disabled={!canPlan || arriving !== null}
                      >
                        {arriving === pose.id ? "生成中…" : "到达"}
                      </Button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="footnote">
            单位：度，关节顺序 joint1–joint6。「实机记录」表示数值来自实机测量或
            已完成的实机执行，不表示该位姿对每台单元都安全。回放前实测位姿需与轨迹
            首点一致，系统不会把臂拉到起点；执行仍由系统层按限位与租约判定。
            「到达」按当前实测位姿生成一条 ≤3°/s 的两点轨迹，并在下方回放面选中；
            Studio 不执行运动，仍需操作员提供系统租约并点击执行。
            网关未就绪或回放未启用时按钮不可用。
          </p>
        </Card>
      )}

      <PiperExecute embedded />

      <div className="grid grid-2">
        <Card title="读数前置条件" subtitle="交付单元的只读验收条件">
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
                厂商 joint_states 一类的命令回显不作为测量，不参与完成判定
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
            本页没有轮询 /v1，也没有打开 CAN；实时反馈只在下方回放面读取网关 /v1 时显示。
          </p>
        </Card>
      </div>
    </div>
  );
}
