import { useEffect, useRef, useState } from "react";
import { Button, Card, KeyValue } from "../../components/ui";
import { DexHandOfflineControl } from "./DexHandOfflineControl";

const endpoint = "/api/router/workstation";
const names = ["J1", "J2", "J3", "J4", "J5", "J6"];
const fingers = ["指 1", "指 2", "指 3", "旋转"];
type Pose = { id: string; label: string; angles: number[] };
type Target = { angles: number[]; duration: number };
type Telemetry = {
  arm?: { joints?: number[]; pose?: number[]; status?: number[]; error?: string; interface?: string };
  hand?: {
    motors?: number[][]; touch?: (number | null)[][]; board?: number;
    fault?: { hex: string }; error?: string; interface?: string;
  };
};
type Status = {
  ready?: boolean; stop?: boolean; mode_switch?: boolean;
  safety?: string; reason?: string; gateway?: string; poses?: Pose[]; limits?: [number, number][];
};
type Reply = { error?: string | { message?: string }; mode?: string; safety?: {state?: string};
  lease_id?: string; outcome?: string; result?: {outcome?: string; reason_code?: string};
};

async function request<T>(path: string, payload?: object, session = "", lease = "", keepalive = false): Promise<T> {
  const response = await fetch(endpoint + path, payload === undefined ? undefined : {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-Workstation-Session": session, "X-Workstation-Lease": lease },
    keepalive,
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
  const [offlineHand, setOfflineHand] = useState(false);
  const [simArm, setSimArm] = useState<number[]>();
  const [simHand, setSimHand] = useState<number[]>();
  const [sequence, setSequence] = useState<{ arm: Target; hand: number[] }[]>([]);
  const simulationTimer = useRef<number>();
  const [confirmed, setConfirmed] = useState(false);
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState("");
  const [session] = useState(() => crypto.randomUUID());
  const [lease, setLease] = useState("");
  const operating = useRef(false);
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
  useEffect(() => {
    if (!lease) return;
    let closed = false;
    let timer: number;
    async function renew() {
      try { await request("/heartbeat", {}, session, lease); }
      catch {
        if (!closed) {
          setLease("");
          setNotice("操控租约已失效，请重新连接。");
        }
        return;
      }
      if (!closed) timer = window.setTimeout(renew, 3000);
    }
    timer = window.setTimeout(renew, 3000);
    const release = () => { void request("/release", {}, session, lease, true).catch(() => {}); };
    const visibility = () => {
      if (!document.hidden) return;
      release();
      setLease("");
    };
    document.addEventListener("visibilitychange", visibility);
    window.addEventListener("pagehide", release);
    return () => {
      closed = true;
      window.clearTimeout(timer);
      document.removeEventListener("visibilitychange", visibility);
      window.removeEventListener("pagehide", release);
      release();
    };
  }, [session, lease]);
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
    if (action !== "stop") {
      if (operating.current) return;
      operating.current = true;
      setBusy(action);
    }
    setNotice(action === "move" ? "正在执行安全校验并等待系统回执…" : "正在请求工作站…");
    try {
      const reply = await request<Reply>("/" + action, body, session, lease);
      if (action === "connect" && reply.lease_id) {
        setLease(reply.lease_id);
        setNotice("已取得工作站租约，等待安全网关就绪。");
      } else if (action === "release") {
        setLease("");
        setNotice("工作站租约已释放。");
      } else {
        setNotice(`网关回执 · ${reply.result?.outcome || reply.outcome || "请查看实时状态"}${reply.result?.reason_code ? " · " + reply.result.reason_code : ""}`);
      }
    } catch (error) {
      setNotice((error as Error).message);
    } finally {
      if (action !== "stop") {
        operating.current = false;
        setBusy("");
      }
      if (action === "connect") setConfirmed(false);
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
      <Card title="操控会话" actions={
        <Button variant="danger" disabled={!status.stop && busy !== "move"} onClick={() => void operate("stop")}>停止 PiPER</Button>
      }>
        <div className="kv-list">
          <KeyValue label="控制器模式">{mode ?? "未知"}</KeyValue>
          <KeyValue label="工作站租约">{lease ? "本页持有" : "未持有"}</KeyValue>
          <KeyValue label="安全网关">{status.safety ?? "未知"}</KeyValue>
        </div>
        <p role="status">{notice || error || status.reason || "正在读取安全网关"}</p>
        <label className="field"><span>
          <input type="checkbox" checked={confirmed} disabled={Boolean(lease || busy)}
            onChange={(event) => setConfirmed(event.target.checked)} />
          我已确认工作区净空、机械臂得到必要支撑且现场急停可用
        </span></label>
        <div className="button-row">
          <Button variant="primary" disabled={!confirmed || !status.mode_switch || Boolean(lease || busy)}
            onClick={() => void operate("connect", {confirmed})}>连接设备</Button>
          <Button disabled={!lease || Boolean(busy)} onClick={() => void operate("release")}>释放租约</Button>
        </div>
      </Card>
      <Card title={simulation ? "联动仿真" : "PiPER X 关节目标"} actions={
        <div className="button-row" role="group" aria-label="操作模式">
          <Button variant={!simulation ? "primary" : "secondary"} aria-pressed={!simulation}
            disabled={Boolean(busy)} onClick={() => {window.clearTimeout(simulationTimer.current); setSimulation(false);}}>实机遥控</Button>
          <Button variant={simulation ? "primary" : "secondary"} aria-pressed={simulation}
            disabled={Boolean(busy)} onClick={() => setSimulation(true)}>联动仿真</Button>
        </div>}>
        {!simulation && <p className="muted">PiPER 实机接口提供六轴位置控制。关节扭矩和末端力调节未接入。</p>}
        <div className="workstation-fields">
          {names.map((name, index) => <label className="field" key={name}>{name} / °
            <input className="input" type="number" step="any" value={angles[index]} min={status.limits?.[index]?.[0]}
              max={status.limits?.[index]?.[1]} onChange={event => {
                const value = event.target.value;
                setAngles(previous => previous.map((old, i) => i === index ? value : old));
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
            <input className="input" type="number" step="any" value={handAngles[i]} onChange={event => {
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
            value={duration} onChange={event => {setDuration(event.target.value);}} /> 秒</label>
          {simulation ? <>
            <Button variant="primary" onClick={() => {const step = simulationTarget(); if (step) play([step]);}}>执行仿真目标</Button>
            <Button onClick={() => {const step = simulationTarget(); if (step) setSequence(items => [...items, step]);}}>添加示教点</Button>
            <Button disabled={!sequence.length} onClick={() => play(sequence)}>回放序列</Button>
            <Button disabled={!sequence.length} onClick={() => setSequence([])}>清空示教点（{sequence.length}）</Button>
            <Button variant="danger" onClick={() => {
              window.clearTimeout(simulationTimer.current); setNotice("已停止仿真");
            }}>停止仿真</Button>
          </> : <>
            <Button variant="primary" disabled={!lease || !status.ready || Boolean(busy)} onClick={() => {
              const next = target();
              if (next && window.confirm(`向实机发送六轴目标（°）：${next.angles.join(" / ")}？`)) void operate("move", next);
            }}>发送关节目标</Button>
          </>}
        </div>
      </Card>

      <div className="button-row">
        <Button aria-expanded={offlineHand} onClick={() => setOfflineHand((shown) => !shown)}>
          {offlineHand ? "关闭 DexHand 离线验收" : "打开 DexHand 离线验收"}
        </Button>
      </div>
      {offlineHand && <DexHandOfflineControl />}
      <div className="form-grid">
          <Card title={simulation ? "机械臂仿真角度" : "PiPER 实测角度"}>
            <JointValues labels={names} values={simulation ? simArm : arm?.joints} />
            {!simulation && <p className="mono">{arm?.pose ? `法兰 XYZ / RPY · ${arm.pose.map(value => measured(value)).join(" / ")}（mm / °）` : arm?.error || "无新鲜反馈"}</p>}
          </Card>
          <Card title={simulation ? "灵巧手仿真角度" : "DexHand021 S-T 实测反馈"}>
            <JointValues labels={fingers} values={simulation ? simHand : hand?.motors?.map(motor => motor[0])} />
            {!simulation && <>
              <p>{hand?.motors ? `板温 ${measured(hand.board, 0)} °C` :
                [hand?.interface, hand?.error || "无新鲜反馈"].filter(Boolean).join(" · ")}</p>
              {hand?.fault && <p className="mono">最近的故障帧 · {hand.fault.hex}</p>}
              <p className="muted">手指目标和电流上限可在离线页验证。此处显示实机触觉和马达反馈。</p>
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
  );
}
