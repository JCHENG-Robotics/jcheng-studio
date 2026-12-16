import { useEffect, useState } from "react";
import { api, ApiError } from "../../api/client";
import type { DeviceEntry, PiperFeedback } from "../../api/types";
import { Card, KeyValue } from "../../components/ui";
import { useDeviceCatalog } from "../../devices/DeviceCatalog";
import { DeviceStatusChip } from "../../devices/ui";

export function PiperOverview({ device }: { device: DeviceEntry }) {
  const { catalog } = useDeviceCatalog();
  const [feedback, setFeedback] = useState<PiperFeedback | null>(null);
  const [readAt, setReadAt] = useState<string>();
  const [message, setMessage] = useState("正在读取");
  useEffect(() => {
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    async function refresh() {
      try {
        const result = await api.piperObserverStatus(controller.signal);
        if (controller.signal.aborted) return;
        setFeedback(result);
        setReadAt(new Date().toLocaleString("zh-CN", { hour12: false }));
        setMessage(result.fresh ? "反馈新鲜" : "六轴或控制器反馈不新鲜");
      } catch (error) {
        if (controller.signal.aborted) return;
        setFeedback(null);
        setMessage(error instanceof ApiError ? error.message : "无法读取实机反馈");
      }
      timer = setTimeout(refresh, 1000);
    }
    void refresh();
    return () => {
      controller.abort();
      clearTimeout(timer);
    };
  }, []);
  const controller = feedback?.fresh ? feedback.controller : null;
  const controlModes: Record<number, string> = { 0: "待机", 1: "CAN", 2: "示教", 6: "联动示教输入" };
  return (
    <div className="page">
      <Card title="PiPER Observer" subtitle="来源：ti5robot Orin → PiPER Observer">
        <div className="kv-list">
          <KeyValue label="接口状态">{feedback ? "可读" : readAt || message !== "正在读取" ? "不可用" : "正在读取"}</KeyValue>
          <KeyValue label="最近成功读取">{readAt ?? "—"}</KeyValue>
        </div>
      </Card>
      <Card title="设备域反馈" subtitle="来源：PiPER Observer · 独立显示机械臂与夹爪">
        <div className="kv-list">
          <KeyValue label="六轴与控制器反馈">{message}</KeyValue>
          {feedback && <KeyValue label="CAN 通道">{feedback.interface}</KeyValue>}
          <KeyValue label="六轴反馈年龄">{feedback?.age_ms == null ? "未知" : `${feedback.age_ms} ms`}</KeyValue>
          {controller && <>
            <KeyValue label="控制器状态">{controller.name}（{controller.fault ? "有故障" : "无故障"}）</KeyValue>
            <KeyValue label="控制模式">{controlModes[controller.ctrl_mode] ?? controller.ctrl_mode}</KeyValue>
            <KeyValue label="运动状态码">{controller.motion_status}</KeyValue>
            <KeyValue label="模式反馈码">{controller.mode_feed}</KeyValue>
            <KeyValue label="错误代码">0x{controller.err_code.toString(16)}</KeyValue>
            <KeyValue label="关节限位 / 通信位掩码">
              0x{controller.joint_limit_bits.toString(16)} / 0x{controller.joint_comm_bits.toString(16)}
            </KeyValue>
          </>}
          {feedback?.fresh && Object.entries(feedback.joints_deg).sort(([left], [right]) => left.localeCompare(right)).map(([joint, angle]) => (
            <KeyValue key={joint} label={joint}>{angle.toFixed(3)}°</KeyValue>
          ))}
          <KeyValue label="夹爪反馈">{feedback?.gripper
            ? `开度 ${feedback.gripper.position_raw.toFixed(3)} / 力反馈 ${feedback.gripper.effort_raw}（原始读数），状态码 ${feedback.gripper.status_code}`
            : "当前无新鲜反馈"}</KeyValue>
        </div>
      </Card>

      <Card title="急停反馈" subtitle="来源：PiPER Observer">
        <div className="kv-list">
          <KeyValue label="软件停止状态">未知（接口未提供）</KeyValue>
          <KeyValue label="物理急停按钮反馈">未知（接口未提供）</KeyValue>
        </div>
      </Card>

      <Card title="接入状态" subtitle="Studio 只通过 HTTP/WS 读取；不打开 CAN 设备">
        <div className="kv-list">
          <KeyValue label="绑定">
            <DeviceStatusChip
              status={device.binding.status}
              detail={device.binding.detail}
            />
          </KeyValue>
          <KeyValue label="传输">实机反馈与运行网关均经 HTTP 接入</KeyValue>
          <KeyValue label="本后端">ARMPI_DEVICE={catalog?.active_device_id ?? "—"}</KeyValue>
          <KeyValue label="本工作区">{device.active ? "已绑定" : "未绑定（档案视图）"}</KeyValue>
          <KeyValue label="运行时权威">jcheng-system 的 per-robot robot-profile v2</KeyValue>
        </div>
        <p className="footnote">{device.binding.note}</p>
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
