import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, captureApi } from "../../api/client";
import type { CaptureStatus, DeviceEntry } from "../../api/types";
import { Button, Card, KeyValue, StatusChip } from "../../components/ui";
import { Icon } from "../../features/dataset-qc/Icons";
import "./ThorWorkspace.css";

const { captureStatus, captureStreamUrl } = captureApi("thor");
const arms = [
  { name: "主臂", port: "can_leader1", role: "示教输入" },
  { name: "从臂", port: "can_follower1", role: "跟随执行" },
] as const;

async function readStatus() {
  const status = await captureStatus();
  if (!status?.ok || typeof status.connected !== "boolean" || typeof status.mode !== "string") {
    throw new Error("Thor 状态格式无效");
  }
  return status;
}

// Keep the two sources independent. A failed poll discards its previous sample.
function useSnapshot<T>(read: () => Promise<T>, interval: number) {
  const [value, setValue] = useState<T | null>();
  useEffect(() => {
    let active = true;
    let timeout: number;
    async function update() {
      const sample = await read().catch(() => null);
      if (!active) return;
      setValue(sample);
      timeout = window.setTimeout(update, interval);
    }
    void update();
    return () => {
      active = false;
      window.clearTimeout(timeout);
    };
  }, [read, interval]);
  return value;
}

type Status = CaptureStatus | null | undefined;

function cameraViews(status: Status) {
  const cameras = status?.cameras ?? [];
  const wrist = ["wrist", "left_wrist", "right_wrist"].find(id => cameras.includes(id));
  return [
    { label: "俯视相机", id: cameras.includes("top") ? "top" : undefined },
    { label: "腕部相机", id: wrist },
  ].map(view => ({
    ...view,
    reason: !status ? "状态未知" : !status.connected ? "等待设备连接" :
      !view.id ? "未报告此相机" : status.preview_enabled === false ? "主机预览已关闭" : "",
  }));
}

function Camera({ label, id, reason }: ReturnType<typeof cameraViews>[number]) {
  const [preview, setPreview] = useState(false);
  const [failed, setFailed] = useState(false);
  return <Card title={label} actions={
    <Button type="button" disabled={!!reason} onClick={() => {
      setFailed(false);
      setPreview(!preview);
    }}>{preview ? "关闭预览" : failed ? "重新预览" : "打开预览"}</Button>
  }>
    <div className="thor-camera">
      {preview && id && !reason
        ? <img src={captureStreamUrl(id)} alt={label + "实时画面"} onError={() => {
          setFailed(true);
          setPreview(false);
        }} />
        : <><Icon name="video" size={26} /><span>{reason || (failed ? "视频流中断" : "预览未开启")}</span></>}
    </div>
  </Card>;
}

function connectionLabel(status: Status) {
  if (!status) return status === null ? "状态未知" : "正在读取";
  return status.connected ? "设备已连接" : "设备未连接";
}

function unit(value: number | undefined, suffix: string) {
  return value == null ? "—" : value.toFixed(1) + " " + suffix;
}

function ThorStatus({ base, view }: { base: string; view: string }) {
  const status = useSnapshot(readStatus, 1500);
  const issues = [...(status?.problems ?? []), ...(status?.error ? [status.error] : [])];
  return (
    <div className="page thor-status">
      {status === null && <div className="banner banner-warning" role="alert">
        暂时无法读取 Thor 设备状态，正在重试。请检查主机服务和 Studio 转发。
      </div>}
      {issues.length > 0 && <div className="banner banner-warning" role="alert">{issues.join(" · ")}</div>}
      {view === "cameras" ? <>
        <div className="grid grid-2">
          {cameraViews(status).map(camera => <Camera key={[camera.label, camera.id, camera.reason].join("/")} {...camera} />)}
        </div>
        <p className="thor-note">预览只在本页打开，不会连接设备或更改主机的预览设置。</p>
      </> : <ArmMonitor base={base} view={view} status={status} issueCount={issues.length} />}
    </div>
  );
}

function ArmMonitor({ base, view, status, issueCount }: {
  base: string;
  view: string;
  status: Status;
  issueCount: number;
}) {
  const snapshot = useSnapshot(api.thorArmLinks, 5000);
  const detailed = view === "arms";
  const diagnostics = view === "diagnostics";
  const operating = status?.connected && !!status.loop_hz;
  const cameras = cameraViews(status);
  const linkTime = snapshot ? new Date(snapshot.observed_at).toLocaleTimeString("zh-CN", { hour12: false }) : "—";
  return (
    <>
      {snapshot === null && <div className="banner banner-warning" role="alert">
        暂时无法读取主从接口，正在重试。请在实验室 Studio 查看 Thor 主机状态。
      </div>}
      <Card title={diagnostics ? "运行诊断" : "主从双臂"} subtitle="Jetson Thor · ums-piper"
        actions={<Link className="link-button" to={base + (detailed ? "/diagnostics" : "/arms")}>
          {detailed ? "查看诊断" : "查看双臂状态"} →
        </Link>}>
        <div className="device-fact-grid">
          <div className="device-fact"><span>主机服务</span>
            <strong>{status ? "在线" : status === null ? "不可达" : "正在读取"}</strong></div>
          <div className="device-fact"><span>设备连接</span><strong>{connectionLabel(status)}</strong></div>
          <div className="device-fact"><span>已启用接口</span>
            <strong>{snapshot ? arms.filter(arm => snapshot.links[arm.port]?.state === "UP").length + " / 2" : "—"}</strong></div>
          <div className="device-fact"><span>接口更新时间</span><strong>{linkTime}</strong></div>
        </div>
      </Card>
      <div className="grid grid-2">
        {arms.map(({ name, port, role }) => {
          const link = snapshot?.links[port];
          const up = link?.state === "UP";
          const state = up ? "接口已启用" : link?.state === "DOWN" ? "接口已关闭" :
            snapshot && !link ? "未发现接口" : "接口状态未知";
          return <Card key={port} title={name} subtitle={role}
            actions={<StatusChip tone={up ? "ok" : "neutral"} label={state} />}>
            <div className="kv-list">
              <KeyValue label="主机接口"><span className="mono">{port}</span></KeyValue>
              <KeyValue label="累计接收">{link?.rx_packets?.toLocaleString() ?? "—"}</KeyValue>
              <KeyValue label="累计发送">{link?.tx_packets?.toLocaleString() ?? "—"}</KeyValue>
              {(detailed || diagnostics) && <>
                <KeyValue label="接收错误">{link?.rx_errors ?? "—"}</KeyValue>
                <KeyValue label="发送错误">{link?.tx_errors ?? "—"}</KeyValue>
              </>}
            </div>
          </Card>;
        })}
      </div>
      <p className="thor-note">
        收发计数由 Thor 主机累计。接口启用不代表机械臂已使能，当前接口未提供逐关节反馈。
      </p>
      {view === "overview" && <Card title="相机" actions={<Link className="link-button" to={base + "/cameras"}>查看相机 →</Link>}>
        <div className="grid grid-2">
          {cameras.map(camera => <KeyValue key={camera.label} label={camera.label}>
            {camera.reason || "可预览"}
          </KeyValue>)}
        </div>
      </Card>}
      {detailed && <Card title="主从关系">
        当前接入一组主从臂。主臂提供示教输入，从臂负责跟随执行。此页面只读取主机接口状态。
      </Card>}
      {diagnostics && <div className="grid grid-2">
        <Card title="控制环时序" subtitle="主机报告有效控制环数据时更新">
          <div className="kv-list">
            <KeyValue label="控制环频率">{operating ? unit(status.loop_hz, "Hz") : "—"}</KeyValue>
            <KeyValue label="间隔抖动">{operating ? unit(status.loop_jitter_ms, "ms") : "—"}</KeyValue>
            <KeyValue label="最大间隔">{operating ? unit(status.loop_worst_ms, "ms") : "—"}</KeyValue>
          </div>
        </Card>
        <Card title="服务报告">
          <div className="kv-list">
            <KeyValue label="运行模式">{status?.mode ?? "—"}</KeyValue>
            <KeyValue label="相机接口">{status?.cameras?.join(" / ") || "—"}</KeyValue>
            <KeyValue label="服务问题">{status ? issueCount + " 项" : "未知"}</KeyValue>
          </div>
        </Card>
      </div>}
    </>
  );
}

export default function ThorWorkspace({ device, view }: { device: DeviceEntry; view: string }) {
  const base = "/devices/" + device.id;
  if (view === "profile") return <div className="page">
    <Card title="设备档案" subtitle={device.profile_ref}>
      <div className="device-fact-grid">
        {device.facts.map(fact => <div className="device-fact" key={fact.label}>
          <span>{fact.label}</span><strong>{fact.value}</strong>
        </div>)}
      </div>
    </Card>
    <Card title="状态来源与访问方式">
      <div className="kv-list">
        <KeyValue label="设备 ID">{device.id}</KeyValue>
        {device.contexts.map(item => <KeyValue key={item.label} label={item.label}>{item.value}</KeyValue>)}
      </div>
    </Card>
  </div>;
  return <ThorStatus base={base} view={view} />;
}
