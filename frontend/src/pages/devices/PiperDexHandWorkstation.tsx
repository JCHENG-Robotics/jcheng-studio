import { useEffect, useRef, useState } from "react";
import { Button, Card, KeyValue } from "../../components/ui";

const endpoint = "/api/router/workstation";
const names = ["J1", "J2", "J3", "J4", "J5", "J6"];
const fingers = ["指 1", "指 2", "指 3", "旋转"];
type Pose = { id: string; label: string; angles: number[]; hand?: number[]; saved?: boolean };
type Target = { angles: number[]; duration: number; hand: number[] };
type Telemetry = {
  arm?: { joints?: number[]; pose?: number[]; status?: number[]; error?: string; interface?: string };
  hand?: {
    motors?: number[][]; touch?: (number | null)[][]; board?: number; angles_deg?: number[];
    fault?: { hex: string }; error?: string; interface?: string;
  };
};
type Status = {
  ready?: boolean; stop?: boolean; mode_switch?: boolean;
  safety?: string; reason?: string; gateway?: string; poses?: Pose[]; limits?: [number, number][];
  hand_deg?: number[]; hand_limits?: [number, number][]; connected?: boolean;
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
  const [stateError, setStateError] = useState("");
  const [stateReadAt, setStateReadAt] = useState<string>();
  const [statusReadAt, setStatusReadAt] = useState<string>();
  useEffect(() => {
    let mounted = true;
    let stateTimer: number;
    let statusTimer: number;
    async function pollState() {
      try {
        const next = await request<Telemetry>("/state");
        if (mounted) {
          setTelemetry(next);
          setStateError("");
          setStateReadAt(new Date().toLocaleString("zh-CN", { hour12: false }));
        }
      } catch (error) {
        if (mounted) { setTelemetry({}); setStateError((error as Error).message); }
      } finally {
        if (mounted) stateTimer = window.setTimeout(pollState, 600);
      }
    }
    async function pollStatus() {
      try {
        const next = await request<Status>("/status");
        if (mounted) {
          setStatus(next);
          setError("");
          setStatusReadAt(new Date().toLocaleString("zh-CN", { hour12: false }));
        }
      } catch (error) {
        if (mounted) { setStatus({}); setError((error as Error).message); }
      } finally {
        if (mounted) statusTimer = window.setTimeout(pollStatus, 1800);
      }
    }
    void pollState();
    void pollStatus();
    return () => {
      mounted = false;
      window.clearTimeout(stateTimer);
      window.clearTimeout(statusTimer);
    };
  }, []);
  return { telemetry, status, error, stateError, stateReadAt, statusReadAt };
}

function JointValues({ labels, values }: { labels: string[]; values?: number[] }) {
  return <dl className="workstation-fields workstation-telemetry">
    {labels.map((label, i) => <div key={label}><dt>{label}</dt><dd className="mono">{measured(values?.[i])}°</dd></div>)}
  </dl>;
}

function workstationSessionId(): string {
  // A workstation session must be per browser tab: two windows sharing a
  // localStorage identifier would renew each other's lease and both could
  // command the same arm.
  try {
    const existing = sessionStorage.getItem("ws-session");
    if (existing) return existing;
    const created = crypto.randomUUID();
    sessionStorage.setItem("ws-session", created);
    return created;
  } catch {
    return crypto.randomUUID();
  }
}

export function PiperDexHandWorkstation({ view = "overview" }: { view?: "overview" | "operate" }) {
  const {telemetry, status, error, stateError, stateReadAt, statusReadAt} = useWorkstationData();
  const [angles, setAngles] = useState(names.map(() => ""));
  const [handAngles, setHandAngles] = useState(["0", "0", "0", "0"]);
  const [duration, setDuration] = useState("3");
  const [confirmed, setConfirmed] = useState(false);
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState("");
  const [session] = useState(workstationSessionId);
  const [lease, setLease] = useState(() => {
    try { return sessionStorage.getItem("ws-lease") || ""; }
    catch { return ""; }
  });
  const operating = useRef(false);
  const [poseId, setPoseId] = useState("");
  const [poseName, setPoseName] = useState("");
  const allPoses = status.poses || [];
  const arm = telemetry.arm;
  const hand = telemetry.hand;
  const mode = ({0: "待机", 1: "CAN 模式", 2: "示教模式"} as Record<number, string>)[arm?.status?.[0] ?? -1];
  useEffect(() => {
    // The two function pages are separate routes; keeping the session and lease
    // here lets 设备总览 ↔ 实机操作 switch without losing the lease.
    try { sessionStorage.setItem("ws-session", session); } catch { /* ignore */ }
    try {
      if (lease) sessionStorage.setItem("ws-lease", lease);
      else sessionStorage.removeItem("ws-lease");
    } catch { /* ignore */ }
  }, [session, lease]);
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
      if (!closed) timer = window.setTimeout(renew, 10000);
    }
    timer = window.setTimeout(renew, 10000);
    const release = () => { void request("/release", {}, session, lease, true).catch(() => {}); };
    const visibility = () => {
      if (!document.hidden) return;
      release();
      setLease("");
    };
    document.addEventListener("visibilitychange", visibility);
    window.addEventListener("pagehide", release);
    return () => {
      // Do not release on unmount: switching to the other function page must
      // keep the lease. Only a hidden page or a real pagehide releases it.
      closed = true;
      window.clearTimeout(timer);
      document.removeEventListener("visibilitychange", visibility);
      window.removeEventListener("pagehide", release);
    };
  }, [session, lease]);

  function target(): Target | null {
    const values = angles.map(Number);
    const handTarget = handAngles.map(Number);
    const seconds = Number(duration);
    for (let i = 0; i < names.length; i += 1) {
      if (!angles[i]?.trim() || !Number.isFinite(values[i])) {
        setNotice(`请先填写 ${names[i]} 的目标角度`);
        return null;
      }
      const limit = status.limits?.[i];
      if (limit && (values[i] < limit[0] || values[i] > limit[1])) {
        setNotice(`${names[i]} ${values[i]}° 超出当前软限位 ${limit[0]}…${limit[1]}°`);
        return null;
      }
    }
    for (let i = 0; i < fingers.length; i += 1) {
      if (!Number.isFinite(handTarget[i])) {
        setNotice(`请填写 ${fingers[i]} 的目标角度`);
        return null;
      }
      const limit = status.hand_limits?.[i];
      if (limit && (handTarget[i] < limit[0] || handTarget[i] > limit[1])) {
        setNotice(`${fingers[i]} ${handTarget[i]}° 超出范围 ${limit[0]}…${limit[1]}°`);
        return null;
      }
    }
    if (!Number.isFinite(seconds) || seconds < 0.2 || seconds > 30) {
      setNotice("运行时间需在 0.2–30 秒之间");
      return null;
    }
    return {angles: values, duration: seconds, hand: handTarget};
  }

  function fill(values?: number[], handValues?: number[]) {
    if (values?.length !== 6 || !values.every(Number.isFinite)) return;
    setAngles(values.map(value => value.toFixed(3)));
    if (handValues?.length === 4 && handValues.every(Number.isFinite)) {
      setHandAngles(handValues.map(value => value.toFixed(1)));
    }
    setNotice("目标已填入");
  }

  async function savePose() {
    const next = target();
    if (!next) return;
    const label = poseName.trim();
    setNotice("正在保存姿态预设…");
    try {
      await request("/pose_save", {label, angles: next.angles, hand: next.hand}, session, lease);
      setNotice(`已保存姿态预设 · ${label}（跨设备共享）`);
      setPoseName("");
    } catch (error) {
      setNotice((error as Error).message);
    }
  }

  async function deletePose() {
    const pose = allPoses.find(item => item.id === poseId);
    if (!pose) return;
    setNotice("正在删除姿态预设…");
    try {
      await request("/pose_delete", {id: pose.id}, session, lease);
      setNotice(`已删除姿态预设 · ${pose.label}`);
      setPoseId("");
    } catch (error) {
      setNotice((error as Error).message);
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

  const overview = (
    <>
      <Card title="操控会话" subtitle="来源：工作站状态接口 → 安全网关" actions={
        <Button variant="danger" disabled={!status.stop && busy !== "move"} onClick={() => void operate("stop")}>停止 PiPER</Button>
      }>
        <div className="kv-list">
          <KeyValue label="控制器模式">{mode ?? "未知"}</KeyValue>
          <KeyValue label="工作站租约">{lease ? "本页持有" : "未持有"}</KeyValue>
          <KeyValue label="安全网关">{status.safety ?? "未知"}</KeyValue>
          <KeyValue label="状态接口">{error ? "不可用" : statusReadAt ? "可读" : "正在读取"}</KeyValue>
          <KeyValue label="状态最近成功读取">{statusReadAt ?? "—"}</KeyValue>
          <KeyValue label="操控就绪">{status.ready === true ? "就绪" : status.ready === false ? "未就绪" : "未知"}</KeyValue>
          <KeyValue label="物理急停按钮反馈">未知（接口未提供）</KeyValue>
        </div>
        <p role="status">{notice || error || status.reason || "正在读取安全网关"}</p>
        <label className="field"><span>
          <input type="checkbox" checked={confirmed} disabled={Boolean(lease || busy)}
            onChange={(event) => setConfirmed(event.target.checked)} />
          我已确认工作区净空、机械臂得到必要支撑且现场急停可用
        </span></label>
        <div className="button-row">
          <Button variant="primary" disabled={!confirmed || !status.mode_switch || Boolean(busy)}
            onClick={() => void operate("connect", {confirmed})}>{lease ? "重新连接" : "连接设备"}</Button>
          <Button disabled={!lease || Boolean(busy)} onClick={() => void operate("release")}>释放租约</Button>
        </div>
      </Card>

      <Card title="实机反馈链路" subtitle="来源：工作站遥测接口 → PiPER / DexHand">
        <div className="kv-list">
          <KeyValue label="遥测接口">{stateError ? "不可用" : stateReadAt ? "可读" : "正在读取"}</KeyValue>
          <KeyValue label="遥测最近成功读取">{stateReadAt ?? "—"}</KeyValue>
          <KeyValue label="PiPER 反馈">{arm?.joints?.length === 6 ? "收到六轴读数" : arm?.error || "未见实测反馈"}</KeyValue>
          <KeyValue label="DexHand 反馈">{hand?.motors?.length ? "收到马达读数" : hand?.error || "未见实测反馈"}</KeyValue>
          <KeyValue label="设备反馈年龄">未知（接口未提供）</KeyValue>
        </div>
        {stateError && <p role="status">{stateError}</p>}
      </Card>
    </>
  );

  const operateView = (
    <>
      <Card title="安全停止" subtitle="软件保持当前位置；不释放租约" actions={
        <Button variant="danger" disabled={!status.stop && busy !== "move"} onClick={() => void operate("stop")}>停止 PiPER</Button>
      }>
        <p role="status">{error || status.reason || "停止按钮始终可用；急停请使用现场物理按钮"}</p>
      </Card>
      <Card title="PiPER X 关节目标" subtitle="臂与手在同一条时间轴上联动">
        <p role="status">{notice || error || status.reason || ""}</p>
        <p className="muted">PiPER 实机接口提供六轴位置控制，DexHand 提供三指与旋转的角度控制。关节扭矩和末端力调节未接入。</p>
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
          <Button disabled={!arm?.joints} onClick={() => fill(arm?.joints, status.hand_deg)}>采用实测姿态</Button>
          <select aria-label="姿态预设" value={poseId} onChange={event => setPoseId(event.target.value)}>
            <option value="">选择姿态预设</option>
            {allPoses.map(pose => <option key={pose.id} value={pose.id}>{pose.label}</option>)}
          </select>
          <Button disabled={!poseId} onClick={() => {
            const pose = allPoses.find(item => item.id === poseId);
            fill(pose?.angles, pose?.hand);
          }}>填入目标</Button>
          <input aria-label="姿态名称" maxLength={32} value={poseName}
            onChange={event => setPoseName(event.target.value)} placeholder="姿态名称" />
          <Button disabled={!poseName.trim()} onClick={() => void savePose()}>保存当前目标</Button>
          <Button disabled={!allPoses.find(pose => pose.id === poseId)?.saved}
            onClick={() => void deletePose()}>删除该预设</Button>
        </div>
        <div className="workstation-fields">{fingers.map((finger, i) => <label key={finger}>{finger} / °
          <input className="input" type="number" step="any" value={handAngles[i]}
            min={status.hand_limits?.[i]?.[0]} max={status.hand_limits?.[i]?.[1]} onChange={event => {
            const value = event.target.value;
            setHandAngles(values => values.map((old, index) => index === i ? value : old));
          }} /></label>)}</div>
        <div className="workstation-controls">
          {Object.entries({"张开":[0,0,0],"捏合":[35,35,0],"包络":[55,55,55]}).map(([name, values]) =>
            <Button key={name} onClick={() => setHandAngles([...values.map(String), handAngles[3]])}>{name}</Button>)}
          <Button disabled={!status.hand_deg} onClick={() => {
            setHandAngles((status.hand_deg || []).map(value => value.toFixed(1)));
          }}>采用实测手位</Button>
        </div>
        <div className="workstation-controls">
          <label>运行时间 <input aria-label="运行时间" type="number" min=".2" max="30" step=".1"
            value={duration} onChange={event => {setDuration(event.target.value);}} /> 秒</label>
          <Button variant="primary" disabled={!lease || !status.ready || Boolean(busy)} onClick={() => {
            const next = target();
            if (next && window.confirm(
              `向实机发送联动目标：\n臂（°）${next.angles.join(" / ")}\n手（°）${next.hand.join(" / ")}\n运行时间 ${next.duration} 秒？`)) {
              void operate("move", next);
            }
          }}>发送联动目标</Button>
        </div>
      </Card>

      <div className="form-grid">
        <Card title="PiPER 实测角度">
          <JointValues labels={names} values={arm?.joints} />
          {arm?.pose
            ? <p className="mono">{`法兰 XYZ / RPY · ${arm.pose.map(value => measured(value)).join(" / ")}（mm / °）`}</p>
            : <p>{arm?.error || "无新鲜反馈"}</p>}
        </Card>
        <Card title="DexHand021 S-T 实测角度">
          <JointValues labels={fingers} values={hand?.angles_deg} />
          <p>{hand?.motors ? `板温 ${measured(hand.board, 0)} °C` :
            [hand?.interface, hand?.error || "无新鲜反馈"].filter(Boolean).join(" · ")}</p>
          {hand?.fault && <p className="mono">最近的故障帧 · {hand.fault.hex}</p>}
          <details><summary>马达与触觉反馈</summary>
            {hand?.motors?.map((motor, i) => <p key={fingers[i]} className="mono">
              {fingers[i]} · {measured(motor[1])}°/s · {measured(motor[2])} mA · {measured(motor[3])}°C · 霍尔 {measured(motor[4], 0)}
            </p>)}
            {hand?.touch?.map((touch, i) => <p key={fingers[i]} className="mono">
              {fingers[i]} · 法向 {measured(touch[0])} N · 切向 {measured(touch[1])} N · 方向 {measured(touch[2])}° · 接近 {measured(touch[3], 0)}
            </p>)}
          </details>
        </Card>
      </div>
    </>
  );

  return (
    <div className="page workstation-console">
      {view === "overview" ? overview : operateView}
    </div>
  );
}
