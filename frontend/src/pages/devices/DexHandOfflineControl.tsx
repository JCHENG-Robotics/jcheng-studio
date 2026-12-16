import { useEffect, useState, type FormEvent } from "react";
import { createSessionId } from "../../session";
import { httpRequest } from "../../api/http";
import { Button, Card, KeyValue, StatusChip } from "../../components/ui";

type Axis = { axis: number; angle_deg: number; max_angle_deg: number; current_limit_raw: number | null };
type Snapshot = { stopped: boolean; held_by_this_page: boolean; lease_active: boolean; axes: Axis[]; lease_id?: string };
type Action = "connect" | "heartbeat" | "release" | "stop" | "position" | "current-limit";
const names = ["手指 1", "手指 2", "手指 3", "旋转轴"];

async function simulationRequest(session: string, lease: string, action?: Action, body: object = {}, keepalive = false) {
  try {
    return await httpRequest<Snapshot>(`/api/router/dexhand-sim/${action ?? "state"}`, {
      method: action ? "POST" : "GET",
      headers: {
        "X-Workstation-Session": session,
        "X-Workstation-Lease": lease,
      },
      body: action ? body : undefined,
      keepalive,
    });
  } catch (error) {
    const message = error instanceof Error && !/^HTTP \d+$/.test(error.message) ? error.message : "";
    throw new Error(message || "离线请求未被接受");
  }
}

export function DexHandOfflineControl() {
  const [session] = useState(createSessionId);
  const [lease, setLease] = useState("");
  const [sample, setSample] = useState<Snapshot>();
  const [axis, setAxis] = useState(1);
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let active = true;
    let timeout: number;
    async function refresh() {
      try {
        const result = await simulationRequest(session, lease, lease ? "heartbeat" : undefined);
        if (!active) return;
        setSample(result);
      } catch (error) {
        if (!active) return;
        setSample(undefined);
        setProblem((error as Error).message);
        if (lease) setLease("");
      }
      if (active) timeout = window.setTimeout(refresh, 2500);
    }
    void refresh();
    return () => {
      active = false;
      window.clearTimeout(timeout);
      if (lease) void simulationRequest(session, lease, "release", {}, true).catch(() => {});
    };
  }, [session, lease]);

  const selected = sample?.axes.find((entry) => entry.axis === axis);
  const controlsEnabled = Boolean(lease && sample?.held_by_this_page && !sample.stopped && !busy);

  async function send(action: Action, body: object = {}) {
    setBusy(true);
    setProblem("");
    try {
      const result = await simulationRequest(session, lease, action, body);
      setSample(result);
      if (action === "connect") setLease(result.lease_id ?? "");
      if (action === "release" || action === "stop") setLease("");
    } catch (error) {
      setProblem((error as Error).message);
    } finally {
      setBusy(false);
    }
  }

  function submit(event: FormEvent<HTMLFormElement>, action: "position" | "current-limit", field: string) {
    event.preventDefault();
    const input = new FormData(event.currentTarget).get(field);
    if (!controlsEnabled || typeof input !== "string" || !input.trim() || !Number.isFinite(Number(input))) return;
    void send(action, { axis, [field]: Number(input) });
  }

  return <Card title="DexHand S-T 离线验收" actions={<StatusChip tone="neutral" label="仿真" />}>
    <p>在模拟器中验证四轴目标、限值回读和停止。这里的回读来自模拟器。</p>
    <div className="kv-list">
      <KeyValue label="离线租约">{sample?.held_by_this_page ? "本页持有" : sample?.lease_active ? "其他页面持有" : "未持有"}</KeyValue>
      <KeyValue label="停止状态">{sample?.stopped ? "已停止，需重新连接" : "—"}</KeyValue>
    </div>
    {problem && <p role="status">{problem}</p>}
    <div className="button-row">
      <Button variant="primary" disabled={busy || Boolean(sample?.lease_active)} onClick={() => void send("connect")}>连接离线设备</Button>
      <Button disabled={!controlsEnabled} onClick={() => void send("release")}>释放离线租约</Button>
      <Button variant="danger" disabled={busy || sample?.stopped} onClick={() => void send("stop")}>停止离线控制</Button>
    </div>
    <label className="field">DexHand 驱动轴
      <select className="input" value={axis} onChange={(event) => setAxis(Number(event.target.value))}>
        {names.map((name, index) => <option key={name} value={index + 1}>{name}</option>)}
      </select>
    </label>
    <div className="form-grid">
      <form className="form-grid" key={`position-${axis}`} onSubmit={(event) => submit(event, "position", "angle_deg")}>
        <label className="field">目标角度（°）
          <input className="input" name="angle_deg" type="number" min={0} max={selected?.max_angle_deg} step={0.1} required />
        </label>
        <Button type="submit" disabled={!controlsEnabled}>设置仿真位置</Button>
      </form>
      <form className="form-grid" key={`limit-${axis}`} onSubmit={(event) => submit(event, "current-limit", "current_limit_raw")}>
        <label className="field">电流上限（SDK 原始值）
          <input className="input" name="current_limit_raw" type="number" min={0} max={65535} step={1} required />
        </label>
        <Button type="submit" disabled={!controlsEnabled}>设置仿真电流上限</Button>
      </form>
    </div>
    <div className="table-wrap"><table>
      <thead><tr><th scope="col">驱动轴</th><th scope="col">仿真角度</th><th scope="col">电流上限回读（SDK 原始值）</th></tr></thead>
      <tbody>{sample?.axes.map((entry) => <tr key={entry.axis}>
        <th scope="row">{names[entry.axis - 1]}</th><td>{entry.angle_deg.toFixed(1)}°</td>
        <td>{entry.current_limit_raw ?? "—"}</td>
      </tr>)}</tbody>
    </table></div>
  </Card>;
}
