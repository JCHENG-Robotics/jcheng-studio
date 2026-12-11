import { useEffect, useState, type FormEvent } from "react";
import { api, type AgxAction, type AgxWorkbenchStatus } from "../../api/client";
import { Button, Card, KeyValue, StatusChip } from "../../components/ui";

const GROUPS = {
  left_arm: { label: "左臂", domain: "LEFT_ARM", count: 7 },
  right_arm: { label: "右臂", domain: "RIGHT_ARM", count: 7 },
  body: { label: "机身", domain: "BODY", count: 5 },
  neck: { label: "头部", domain: "NECK", count: 3 },
} as const;
type Group = keyof typeof GROUPS;

function values(form: HTMLFormElement, count: number) {
  const data = new FormData(form);
  return Array.from({ length: count }, (_, index) => Number(data.get(`joint-${index}`)));
}

export function TitanAgxControl({ active }: { active: boolean }) {
  const [ui] = useState(() => crypto.randomUUID());
  const [current, setCurrent] = useState<AgxWorkbenchStatus>();
  const [received, setReceived] = useState(0);
  const [now, setNow] = useState(0);
  const [statusError, setStatusError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const [holding, setHolding] = useState(false);
  const [group, setGroup] = useState<Group>("left_arm");
  const [targets, setTargets] = useState<string[]>([]);
  const [visible, setVisible] = useState(!document.hidden);

  useEffect(() => {
    const refresh = () => setVisible(!document.hidden);
    document.addEventListener("visibilitychange", refresh);
    const interval = window.setInterval(() => setNow(performance.now()), 250);
    return () => {
      document.removeEventListener("visibilitychange", refresh);
      window.clearInterval(interval);
    };
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    let timer: number;
    async function poll() {
      try {
        const result = await api.agxWorkbenchStatus(ui, controller.signal);
        if (controller.signal.aborted) return;
        setReceived(performance.now());
        setCurrent(result);
        setStatusError("");
      } catch (error) {
        if (controller.signal.aborted) return;
        setCurrent(undefined);
        setStatusError(error instanceof Error ? error.message : "无法读取 Operator 状态。");
      }
      timer = window.setTimeout(poll, 1000);
    }
    void poll();
    return () => { controller.abort(); window.clearTimeout(timer); };
  }, [ui]);

  useEffect(() => {
    if (!holding || !active || !visible) return;
    let ended = false;
    let timer: number;
    async function heartbeat() {
      try {
        await api.agxWorkbenchAction("heartbeat", ui, {});
      } catch {
        if (!ended) {
          setHolding(false);
          setNotice("租约心跳未确认，请重新检查 Operator 状态。");
        }
        return;
      }
      if (!ended) timer = window.setTimeout(heartbeat, 800);
    }
    void heartbeat();
    return () => { ended = true; window.clearTimeout(timer); };
  }, [ui, active, holding, visible]);

  useEffect(() => {
    if (visible || !holding) return;
    setHolding(false);
  }, [visible, holding]);

  useEffect(() => {
    if (!holding) return;
    const release = () => { void api.agxWorkbenchAction("release", ui, {}, true).catch(() => {}); };
    window.addEventListener("pagehide", release);
    return () => {
      window.removeEventListener("pagehide", release);
      release();
    };
  }, [ui, holding]);

  const enabled = active && current?.enabled === true && current.local_owner;
  const lag = Math.max(0, now - received);
  const fresh = Boolean(current) && lag < 6000;
  const softwareNormal = current?.software_estop === "NORMAL";
  const motionReady = Boolean(enabled && holding && current?.lease_owned && current.ready
    && visible && fresh && softwareNormal && current.physical_estop !== true && !busy);
  const domainReady = (name: string, maxAgeMs = 1000) => {
    const domain = current?.domains[name];
    return domain?.level === "OK" && typeof domain.feedback_age_ns === "number"
      && domain.feedback_age_ns >= 0 && domain.feedback_age_ns / 1e6 + lag <= maxAgeMs;
  };

  async function send(action: AgxAction, body: Record<string, unknown> = {}) {
    setBusy(true);
    setNotice("");
    try {
      const result = await api.agxWorkbenchAction(action, ui, body);
      if (action === "claim") setHolding(true);
      if (action === "release") setHolding(false);
      setNotice(result.no_op ? "Operator 报告无需动作。" : "Operator 已接收请求，请核对反馈。");
    } catch (error) {
      setNotice(error instanceof Error ? error.message : "请求未获确认。");
    } finally {
      setBusy(false);
    }
  }

  function submitJoints(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const joints_deg = values(event.currentTarget, GROUPS[group].count);
    if (!motionReady || !domainReady(GROUPS[group].domain) || !groupValuesValid
      || joints_deg.some((value) => !Number.isFinite(value))) return;
    if (!window.confirm(`向实机发送${GROUPS[group].label}目标（°）？\n${joints_deg.join(" / ")}`)) return;
    if (group === "body" || group === "neck") void send(group, { joints_deg });
    else void send("arm", { side: group === "left_arm" ? "left" : "right", joints_deg });
  }

  const feedback = current?.joints_rad[group];
  const groupValuesValid = targets.length === GROUPS[group].count
    && targets.every((value) => value.trim() !== "" && Number.isFinite(Number(value)));

  return (
    <div className="page">
      <Card title="操控会话" actions={
        <Button variant="danger" disabled={!enabled} onClick={() => void send("stop")}>软件急停</Button>
      }>
        <div className="kv-list">
          <KeyValue label="控制接口">{enabled ? "ERCS 本机所有者已授权" : active ? "实机转发未启用" : "请先切换到钛虎 AGX 控制台"}</KeyValue>
          <KeyValue label="租约">{current?.lease_owned ? "本页持有" : current?.lease_active ? "其他页面持有" : "未持有"}</KeyValue>
          <KeyValue label="软件急停">{fresh ? current?.software_estop ?? "未知" : "未知"}</KeyValue>
          <KeyValue label="物理急停反馈">{fresh && typeof current?.physical_estop === "boolean" ? current.physical_estop ? "已触发" : "未触发" : "未知"}</KeyValue>
        </div>
        {statusError && <p role="status">{statusError}</p>}
        {current?.blocking_codes.includes("CONTROL_SERVICE_CONFIGURATION_MISMATCH") &&
          <p role="status">现场 Core 配置与 Operator 预期不一致，ERCS 已阻止运动。</p>}
        {notice && <p role="status">{notice}</p>}
        {active && current?.enabled && !current.local_owner &&
          <p role="status">ERCS 未确认本机所有者授权。</p>}
        <div className="button-row">
          <Button disabled={!enabled || busy || holding || Boolean(current?.lease_active)} onClick={() => void send("claim")}>申请操控租约</Button>
          <Button disabled={!enabled || busy || !current?.lease_owned} onClick={() => void send("release")}>释放租约</Button>
        </div>
      </Card>

      <Card title="关节目标" actions={<StatusChip tone={motionReady ? "ok" : "warning"} label={motionReady ? "可提交运动意图" : "运动门禁未通过"} />}>
        <form className="form-grid" onSubmit={submitJoints}>
          <label className="field">控制域<select className="input" value={group} onChange={(event) => { setGroup(event.target.value as Group); setTargets([]); }}>
            {Object.entries(GROUPS).map(([id, item]) => <option key={id} value={id}>{item.label}</option>)}
          </select></label>
          <Button type="button" disabled={!domainReady(GROUPS[group].domain) || !feedback
            || feedback.length !== GROUPS[group].count || feedback.some((angle) => typeof angle !== "number" || !Number.isFinite(angle))}
            onClick={() => setTargets(feedback!.map((angle) => ((angle as number) * 180 / Math.PI).toFixed(3)))}>
            填入实测角度
          </Button>
          {Array.from({ length: GROUPS[group].count }, (_, index) =>
            <label className="field" key={index}>J{index + 1} 目标（°）
              <input className="input" name={`joint-${index}`} type="number" step="any" required value={targets[index] ?? ""}
                onChange={(event) => setTargets((before) => Array.from({ length: GROUPS[group].count }, (_, position) =>
                  position === index ? event.target.value : before[position] ?? ""))} />
            </label>)}
          <Button variant="primary" type="submit" disabled={!motionReady || !domainReady(GROUPS[group].domain) || !groupValuesValid}>发送关节目标</Button>
        </form>
      </Card>

      <Card title="夹爪与底盘">
        <div className="form-grid">
          <form className="form-grid" onSubmit={(event) => {
            event.preventDefault();
            const data = new FormData(event.currentTarget);
            const side = data.get("side");
            const opening = Number(data.get("opening"));
            if ((side === "left" || side === "right") && Number.isFinite(opening) && motionReady
              && domainReady(side === "left" ? "LEFT_GRIPPER" : "RIGHT_GRIPPER", 10000)
              && window.confirm(`发送${side === "left" ? "左" : "右"}夹爪开度 ${opening}？`)) {
              void send("gripper", { side, opening });
            }
          }}>
            <label className="field">侧别<select className="input" name="side"><option value="left">左夹爪</option><option value="right">右夹爪</option></select></label>
            <label className="field">开度（Operator 单位）<input className="input" name="opening" type="number" step="any" required /></label>
            <Button variant="primary" type="submit" disabled={!motionReady}>发送夹爪目标</Button>
          </form>
          <form className="form-grid" onSubmit={(event) => {
            event.preventDefault();
            const data = new FormData(event.currentTarget);
            const distance_m = Number(data.get("distance"));
            const direction_deg = Number(data.get("direction"));
            if (motionReady && domainReady("CHASSIS", 10000) && Number.isFinite(distance_m) && Number.isFinite(direction_deg)
              && window.confirm(`底盘相对移动 ${distance_m} m，方向 ${direction_deg}°？`)) {
              void send("base-translate", { distance_m, direction_deg });
            }
          }}>
            <label className="field">距离（m）<input className="input" name="distance" type="number" step="any" required /></label>
            <label className="field">方向（°）<input className="input" name="direction" type="number" step="any" required /></label>
            <Button variant="primary" type="submit" disabled={!motionReady || !domainReady("CHASSIS", 10000)}>底盘相对移动</Button>
          </form>
          <form className="form-grid" onSubmit={(event) => {
            event.preventDefault();
            const yaw_deg = Number(new FormData(event.currentTarget).get("yaw"));
            if (motionReady && domainReady("CHASSIS", 10000) && Number.isFinite(yaw_deg)
              && window.confirm(`底盘相对旋转 ${yaw_deg}°？`)) void send("base-rotate", { yaw_deg });
          }}>
            <label className="field">旋转角度（°）<input className="input" name="yaw" type="number" step="any" required /></label>
            <Button variant="primary" type="submit" disabled={!motionReady || !domainReady("CHASSIS", 10000)}>底盘相对旋转</Button>
            <Button type="button" variant="secondary" disabled={!enabled} onClick={() => void send("base-stop")}>停止底盘</Button>
          </form>
        </div>
      </Card>
    </div>
  );
}
