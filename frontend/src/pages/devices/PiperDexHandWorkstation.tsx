import { useCallback, useEffect, useRef, useState } from "react";
import { Button, Card, StatusChip } from "../../components/ui";

const endpoint = "/api/router/workstation";
const names = ["J1", "J2", "J3", "J4", "J5", "J6"];
const fingers = ["指 1", "指 2", "指 3", "旋转"];
const cameras = { rgb: "D435i 彩色", depth: "深度", ir: "红外", usb: "USB 相机" };
type Camera = keyof typeof cameras;
type Pose = { id: string; label: string; angles: number[] };
type Target = { angles: number[]; duration: number };
type Telemetry = {
  arm?: { joints?: number[]; pose?: number[]; status?: number[]; error?: string; interface?: string };
  hand?: {
    motors?: number[][]; touch?: (number | null)[][]; board?: number;
    fault?: { hex: string }; error?: string; interface?: string;
  };
  cameras?: { imu?: { imu?: Record<string, number[]>; error?: string } };
};
type Status = {
  ready?: boolean; stop?: boolean; remote_read_only?: boolean; mode_switch?: boolean; arm_available?: boolean;
  safety?: string; reason?: string; gateway?: string; poses?: Pose[]; limits?: [number, number][];
};
type Reply = { error?: string | { message?: string }; mode?: string; safety?: {state?: string};
  token?: string; duration?: number; outcome?: string; result?: {outcome?: string; reason_code?: string};
  meters?: number | null };

async function request<T>(path: string, payload?: object): Promise<T> {
  const response = await fetch(endpoint + path, payload === undefined ? undefined : {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!response.ok) {
    const data: Reply = await response.json().catch(() => ({}));
    throw new Error((typeof data.error === "string" ? data.error : data.error?.message) ||
      `工作站请求失败（HTTP ${response.status}）`);
  }
  return response.json() as Promise<T>;
}

function measured(value: number | null | undefined, digits = 2) {
  return typeof value === "number" && Number.isFinite(value) ? value.toFixed(digits) : "—";
}

function useWorkstationData() {
  const [telemetry, setTelemetry] = useState<Telemetry>({});
  const [status, setStatus] = useState<Status>({});
  const [error, setError] = useState("");
  useEffect(() => {
    let mounted = true;
    async function pollState() {
      try {
        const next = await request<Telemetry>("/state");
        if (mounted) setTelemetry(next);
      } catch {
        if (mounted) setTelemetry({});
      }
    }
    async function pollStatus() {
      try {
        const next = await request<Status>("/status");
        if (mounted) { setStatus(next); setError(""); }
      } catch (error) {
        if (mounted) { setStatus({}); setError((error as Error).message); }
      }
    }
    void pollState();
    void pollStatus();
    const telemetryTimer = window.setInterval(() => void pollState(), 600);
    const statusTimer = window.setInterval(() => void pollStatus(), 1800);
    return () => {
      mounted = false;
      window.clearInterval(telemetryTimer);
      window.clearInterval(statusTimer);
    };
  }, []);
  return { telemetry, status, error };
}

function CameraPanel({ imu }: {imu?: NonNullable<Telemetry["cameras"]>["imu"]}) {
  const [camera, setCamera] = useState<Camera>("rgb");
  const [frame, setFrame] = useState("");
  const [measurement, setMeasurement] = useState("");
  const latest = useRef<Camera>("rgb");

  useEffect(() => {
    let running = true;
    let previous = "";
    let timer: number;
    const abort = new AbortController();
    async function next() {
      try {
        const response = await fetch(`${endpoint}/frame/${camera}`, {signal: abort.signal});
        if (!response.ok) throw new Error("画面不可用");
        const blob = await response.blob();
        if (running) {
          const url = URL.createObjectURL(blob);
          if (previous) URL.revokeObjectURL(previous);
          previous = url;
          setFrame(url);
        }
      } catch {
        if (running) setFrame("");
      }
      if (running) timer = window.setTimeout(() => void next(), 125);
    }
    void next();
    return () => {
      running = false;
      abort.abort();
      window.clearTimeout(timer);
      if (previous) URL.revokeObjectURL(previous);
    };
  }, [camera]);

  return (
    <Card title="工作区视觉">
      <div className="workstation-controls" role="group" aria-label="选择相机画面">
        {(Object.keys(cameras) as Camera[]).map(key => (
          <Button key={key} variant={camera === key ? "primary" : "secondary"} aria-pressed={camera === key}
            onClick={() => {
              if (camera === key) return;
              latest.current = key; setFrame(""); setMeasurement(""); setCamera(key);
            }}>{cameras[key]}</Button>
        ))}
      </div>
      <div className="workstation-camera">
        {frame ? (
          <img src={frame} alt={cameras[camera] + "实时画面"} onClick={event => {
            if (camera !== "rgb" && camera !== "depth") return;
            const img = event.currentTarget;
            if (!img.naturalWidth || !img.naturalHeight) return;
            const box = img.getBoundingClientRect();
            const scale = Math.min(box.width / img.naturalWidth, box.height / img.naturalHeight);
            const x = Math.floor((event.clientX - box.left - (box.width - img.naturalWidth * scale) / 2) / scale);
            const y = Math.floor((event.clientY - box.top - (box.height - img.naturalHeight * scale) / 2) / scale);
            if (x < 0 || y < 0 || x >= img.naturalWidth || y >= img.naturalHeight) return;
            void request<Reply>(`/depth?x=${x}&y=${y}`).then(value => {
              if (latest.current === camera) setMeasurement(value.meters == null
                ? "该像素无有效深度" : `像素 (${x}, ${y}) · ${measured(value.meters, 3)} m`);
            }).catch(() => { if (latest.current === camera) setMeasurement("测距暂不可用"); });
          }} />
        ) : <p className="muted">等待相机画面</p>}
      </div>
      <div className="workstation-controls">
        {frame && <a href={frame} download={`${camera}-${Date.now()}.jpg`}>保存画面</a>}
        <span className="muted" role="status">{measurement ||
          (camera === "rgb" || camera === "depth" ? "点击画面读取对齐深度" : "")}</span>
      </div>
      <details>
        <summary>RealSense 惯性测量</summary>
        <p className="mono">{imu?.imu ? Object.entries(imu.imu).map(([name, values]) =>
          `${name} ${values.map(value => measured(value, 3)).join(" / ")}`).join(" · ")
          : imu?.error?.includes("Permission denied") ? "IMU 设备权限不足" : imu?.error || "等待 IMU 数据"}</p>
      </details>
    </Card>
  );
}

function JointValues({ labels, values }: { labels: string[]; values?: number[] }) {
  return <dl className="workstation-fields workstation-telemetry">
    {labels.map((label, i) => <div key={label}><dt>{label}</dt><dd className="mono">{measured(values?.[i])}°</dd></div>)}
  </dl>;
}

export function PiperDexHandWorkstation() {
  const {telemetry, status, error} = useWorkstationData();
  const [angles, setAngles] = useState(names.map(() => ""));
  const [handAngles, setHandAngles] = useState(["0", "0", "0", "0"]);
  const [duration, setDuration] = useState("3");
  const [simulation, setSimulation] = useState(false);
  const [simArm, setSimArm] = useState<number[]>();
  const [simHand, setSimHand] = useState<number[]>();
  const [sequence, setSequence] = useState<{ arm: Target; hand: number[] }[]>([]);
  const simulationTimer = useRef<number>();
  const [confirmed, setConfirmed] = useState(false);
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState("");
  const [preview, setPreview] = useState<string>();
  const revision = useRef(0);
  const [poseId, setPoseId] = useState("");
  const [poseName, setPoseName] = useState("");
  const [custom, setCustom] = useState<Pose[]>(() => {
    try {
      const saved = JSON.parse(localStorage.getItem("dex-piper-panel.poses.v1") || "[]");
      return Array.isArray(saved) ? saved.filter((pose: Pose) =>
        typeof pose?.id === "string" && typeof pose.label === "string" &&
        pose.angles?.length === 6 && pose.angles.every(Number.isFinite)) : [];
    } catch { return []; }
  });
  const allPoses = [...(status.poses || []), ...custom];
  const arm = telemetry.arm;
  const hand = telemetry.hand;
  const mode = ({0: "待机", 1: "CAN 模式", 2: "示教模式"} as Record<number, string>)[arm?.status?.[0] ?? -1];
  const invalidate = useCallback(() => { revision.current += 1; setPreview(undefined); }, []);
  useEffect(() => { if (!status.ready) invalidate(); }, [status.ready, invalidate]);
  useEffect(() => {
    if (!preview) return;
    const timeout = window.setTimeout(() => { invalidate(); setNotice("校验已过期"); }, 15000);
    return () => window.clearTimeout(timeout);
  }, [preview, invalidate]);
  useEffect(() => () => window.clearTimeout(simulationTimer.current), []);

  function target(): Target | null {
    const values = angles.map(Number);
    const seconds = Number(duration);
    if (!angles.every((value, i) => value.trim() && Number.isFinite(values[i])
        && (!status.limits?.[i] || (values[i] >= status.limits[i][0] && values[i] <= status.limits[i][1])))
        || !Number.isFinite(seconds) || seconds < 0.2 || seconds > 30) {
      setNotice("请检查六轴角度、登记限位与运行时间");
      return null;
    }
    return {angles: values, duration: seconds};
  }

  function fill(values?: number[]) {
    if (values?.length !== 6 || !values.every(Number.isFinite)) return;
    setAngles(values.map(value => value.toFixed(3)));
    invalidate();
    setNotice("目标已填入");
  }

  function persist(poses: Pose[]) {
    try {
      localStorage.setItem("dex-piper-panel.poses.v1", JSON.stringify(poses));
      setCustom(poses);
      return true;
    } catch {
      setNotice("浏览器存储不可用");
      return false;
    }
  }

  async function operate(action: string, body: object = {}) {
    const expected = revision.current;
    if (action !== "stop") setBusy(action);
    setNotice(action === "execute" ? "正在等待网关执行回执…" : "正在请求工作站…");
    try {
      const reply = await request<Reply>("/" + action, body);
      if (action === "prepare" && reply.token && expected === revision.current) {
        setPreview(reply.token);
        setNotice(`已通过校验，预计 ${measured(reply.duration, 1)} 秒。请在 15 秒内执行。`);
      } else if (action === "connect") {
        setNotice(reply.mode === "CAN" ? "控制器已确认 CAN 模式" : "未确认 CAN 模式");
      } else if (action === "arm") {
        setNotice(reply.safety?.state === "ARMED_IDLE" ? "已允许关节遥控" : "等待安全网关状态");
      } else if (action === "execute" || action === "stop") {
        setNotice(`网关回执 · ${reply.result?.outcome || reply.outcome || "请查看实时状态"}${reply.result?.reason_code ? " · " + reply.result.reason_code : ""}`);
      }
    } catch (error) {
      setNotice((error as Error).message);
    } finally {
      if (action !== "stop") setBusy("");
      if (action === "arm") setConfirmed(false);
    }
  }

  function simulationTarget() {
    const arm = target();
    const hand = handAngles.map(Number);
    return arm && hand.every(Number.isFinite) ? {arm, hand} : null;
  }

  function play(steps: {arm: Target; hand: number[]}[]) {
    window.clearTimeout(simulationTimer.current);
    let beforeArm = simArm || arm?.joints || names.map(() => 0);
    let beforeHand = simHand || fingers.map(() => 0);
    let i = 0;
    let started = performance.now();
    const tick = () => {
      const step = steps[i];
      if (!step) { setNotice("仿真完成"); return; }
      const elapsed = (performance.now() - started) / (1000 * step.arm.duration);
      const fraction = Math.min(1, elapsed);
      setSimArm(step.arm.angles.map((value, j) => beforeArm[j] + fraction * (value - beforeArm[j])));
      setSimHand(step.hand.map((value, j) => beforeHand[j] + fraction * (value - beforeHand[j])));
      if (fraction === 1) {
        beforeArm = step.arm.angles; beforeHand = step.hand; i += 1; started = performance.now();
      }
      simulationTimer.current = window.setTimeout(tick, 33);
    };
    setNotice("正在运行仿真");
    tick();
  }

  return (
    <div className="page workstation-console">
      <Card title={simulation ? "联动仿真" : "实机关节遥控"} actions={
        <div className="workstation-controls" role="group" aria-label="操作模式">
          <Button variant={!simulation ? "primary" : "secondary"} aria-pressed={!simulation}
            disabled={Boolean(busy)} onClick={() => {
              window.clearTimeout(simulationTimer.current); setSimulation(false); invalidate();
            }}>实机遥控</Button>
          <Button variant={simulation ? "primary" : "secondary"} aria-pressed={simulation}
            disabled={Boolean(busy)} onClick={() => {setSimulation(true); invalidate();}}>联动仿真</Button>
        </div>}>
        {!simulation && <>
          <div className={status.ready ? "banner banner-info" : "banner banner-warning"}>
            <StatusChip tone={status.ready ? "ok" : "warning"} label={mode || "模式未知"} />
            <span>{error || (!status.remote_read_only && status.safety === "DISARMED" ? "安全网关等待操作员准入"
              : status.reason || "正在读取安全网关")}</span>
          </div>
          <div className="workstation-controls">
            <Button disabled={!status.mode_switch || Boolean(busy)} onClick={() => {invalidate(); void operate("connect");}}>连接设备</Button>
            <Button variant="danger" disabled={status.remote_read_only || (!status.stop && busy !== "execute")}
              onClick={() => {invalidate(); void operate("stop");}}>停止 PiPER</Button>
          </div>
          {status.arm_available && <div className="workstation-controls">
            <label><input type="checkbox" checked={confirmed} onChange={event => setConfirmed(event.target.checked)} />
              我已确认工作区净空、机械臂得到必要支撑且现场急停可用
            </label>
            <Button disabled={!confirmed || Boolean(busy)} onClick={() => void operate("arm", {confirmed})}>允许关节遥控</Button>
          </div>}
        </>}
        <div className="workstation-fields">
          {names.map((name, index) => <label key={name}>{name} / °
            <input type="number" step="any" value={angles[index]} min={status.limits?.[index]?.[0]}
              max={status.limits?.[index]?.[1]} onChange={event => {
                const value = event.target.value;
                setAngles(previous => previous.map((old, i) => i === index ? value : old)); invalidate();
              }} />
          </label>)}
        </div>
        <div className="workstation-controls">
          <Button disabled={!arm?.joints} onClick={() => fill(arm?.joints)}>采用实测姿态</Button>
          <select aria-label="姿态预设" value={poseId} onChange={event => setPoseId(event.target.value)}>
            <option value="">选择姿态预设</option>
            {allPoses.map(pose => <option key={pose.id} value={pose.id}>{pose.label}</option>)}
          </select>
          <Button disabled={!poseId} onClick={() => fill(allPoses.find(pose => pose.id === poseId)?.angles)}>填入目标</Button>
          <input aria-label="自定义姿态名" maxLength={32} value={poseName}
            onChange={event => setPoseName(event.target.value)} placeholder="自定义姿态名" />
          <Button disabled={!poseName.trim()} onClick={() => {
            const next = target();
            if (!next) return;
            const label = poseName.trim();
            const existing = custom.find(pose => pose.label === label);
            const pose = {id: existing?.id || crypto.randomUUID(), label, angles: next.angles};
            if (persist([...custom.filter(item => item.id !== pose.id), pose])) setPoseId(pose.id);
          }}>保存当前目标</Button>
          <Button disabled={!custom.some(pose => pose.id === poseId)} onClick={() => {
            if (persist(custom.filter(pose => pose.id !== poseId))) setPoseId("");
          }}>删除自定义姿态</Button>
        </div>
        {simulation && <>
          <div className="workstation-fields">{fingers.map((finger, i) => <label key={finger}>{finger} / °
            <input type="number" step="any" value={handAngles[i]} onChange={event => {
              const value = event.target.value;
              setHandAngles(values => values.map((old, index) => index === i ? value : old));
            }} /></label>)}</div>
          <div className="workstation-controls">
            {Object.entries({"张开":[0,0,0],"捏合":[35,35,0],"包络":[55,55,55]}).map(([name, values]) =>
              <Button key={name} onClick={() => setHandAngles([...values.map(String), handAngles[3]])}>{name}</Button>)}
          </div>
        </>}
        <div className="workstation-controls">
          <label>运行时间 <input aria-label="运行时间" type="number" min=".2" max="30" step=".1"
            value={duration} onChange={event => {setDuration(event.target.value); invalidate();}} /> 秒</label>
          {simulation ? <>
            <Button variant="primary" onClick={() => {const step = simulationTarget(); if (step) play([step]);}}>执行仿真目标</Button>
            <Button onClick={() => {const step = simulationTarget(); if (step) setSequence(items => [...items, step]);}}>添加示教点</Button>
            <Button disabled={!sequence.length} onClick={() => play(sequence)}>回放序列</Button>
            <Button disabled={!sequence.length} onClick={() => setSequence([])}>清空示教点（{sequence.length}）</Button>
            <Button variant="danger" onClick={() => {
              window.clearTimeout(simulationTimer.current); setNotice("已停止仿真");
            }}>停止仿真</Button>
          </> : <>
            <Button disabled={!status.ready || Boolean(busy)} onClick={() => {
              const next = target(); if (next) {invalidate(); void operate("prepare", next);}
            }}>校验实机目标</Button>
            <Button variant="primary" disabled={!preview || !status.ready || Boolean(busy)}
              onClick={() => {const token = preview; invalidate(); void operate("execute", {token});}}>执行已校验目标</Button>
          </>}
        </div>
        {notice && <p role="status">{notice}</p>}
      </Card>

      <div className="workstation-layout">
        <CameraPanel imu={telemetry.cameras?.imu} />
        <div className="workstation-telemetry">
          <Card title={simulation ? "机械臂仿真角度" : "PiPER 实测角度"}>
            <JointValues labels={names} values={simulation ? simArm : arm?.joints} />
            {!simulation && <p className="mono">{arm?.pose ? `法兰 XYZ / RPY · ${arm.pose.map(value => measured(value)).join(" / ")}（mm / °）` : arm?.error || "无新鲜反馈"}</p>}
          </Card>
          <Card title={simulation ? "灵巧手仿真角度" : "DexHand021 S 实测反馈"}>
            <JointValues labels={fingers} values={simulation ? simHand : hand?.motors?.map(motor => motor[0])} />
            {!simulation && <>
              <p>{hand?.motors ? `板温 ${measured(hand.board, 0)} °C` :
                [hand?.interface, hand?.error || "无新鲜反馈"].filter(Boolean).join(" · ")}</p>
              {hand?.fault && <p className="mono">最近的故障帧 · {hand.fault.hex}</p>}
              <p className="muted">实机手指控制等待独立 CAN-FD 链路与停止接口。</p>
              <details><summary>马达与触觉反馈</summary>
                {hand?.motors?.map((motor, i) => <p key={fingers[i]} className="mono">
                  {fingers[i]} · {measured(motor[1])}°/s · {measured(motor[2])} mA · {measured(motor[3])}°C · 霍尔 {measured(motor[4], 0)}
                </p>)}
                {hand?.touch?.map((touch, i) => <p key={fingers[i]} className="mono">
                  {fingers[i]} · 法向 {measured(touch[0])} N · 切向 {measured(touch[1])} N · 方向 {measured(touch[2])}° · 接近 {measured(touch[3], 0)}
                </p>)}
              </details>
            </>}
          </Card>
        </div>
      </div>
    </div>
  );
}
