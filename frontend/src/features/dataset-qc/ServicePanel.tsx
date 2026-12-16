import { useEffect, useState } from "react";

type Unit = { id: string; title: string; state: string; restart: boolean; restarts: number; action: string | null };
type ServiceState = { at: string; units: Unit[] };
const labels: Record<string, string> = {
  active: "运行中", inactive: "未启动", idle: "上次成功 · 等待执行", failed: "失败",
  activating: "启动或执行中", deactivating: "正在停止", reloading: "重新加载中",
};
const endpoint = "/_studio-lan/services";

async function read(response: Response) {
  if (response.status === 401) window.dispatchEvent(new CustomEvent("studio:auth-required"));
  const data = await response.json();
  if (!response.ok) throw new Error(data.detail ?? "无法获取服务状态。");
  return data;
}

export function ServicePanel() {
  const [report, setReport] = useState<ServiceState>();
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const [reload, setReload] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    const refresh = () => {
      if (document.visibilityState === "hidden") return;
      void fetch(endpoint, { cache: "no-store", signal: controller.signal }).then(read).then(result => {
        if (!controller.signal.aborted) { setReport(result); setError(""); }
      }).catch(() => {
        if (!controller.signal.aborted) { setReport(undefined); setError("无法读取后台服务，请稍后刷新。"); }
      });
    };
    refresh();
    const timer = window.setInterval(refresh, 15000);
    return () => { controller.abort(); clearInterval(timer); };
  }, [reload]);

  async function start(unit: Unit) {
    if (!window.confirm(`确认对“${unit.title}”执行“${unit.action}”？`)) return;
    setBusy(true);
    setNotice("");
    try {
      await read(await fetch(endpoint, {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ unit: unit.id }),
      }));
      setNotice(`${unit.title}的启动请求已提交。请以刷新后的运行状态为准。`);
      setReload(n => n + 1);
    } catch (e) {
      setError(e instanceof Error ? e.message : "启动失败，请刷新。");
    } finally { setBusy(false); }
  }

  return <section className="qc-panel qc-ops-panel">
    <div className="qc-ops-heading"><h2>本机服务</h2>
      <div className="qc-inline-actions">
        {report && <span>最近读取 {new Date(report.at).toLocaleTimeString("zh-CN")}</span>}
        <button className="qc-button" type="button" onClick={() => setReload(n => n + 1)}>刷新状态</button>
      </div>
    </div>
    {notice && <p role="status" className="qc-ops-note">{notice}</p>}
    {error && <p role="alert" className="qc-alert">{error}</p>}
    {!report && !error && <p role="status" className="qc-ops-note">正在读取服务状态…</p>}
    {report && <div className="qc-ops-table-wrap" role="region" aria-label="后台服务状态" tabIndex={0}>
      <table className="qc-ops-table">
        <thead><tr><th>服务</th><th>状态</th><th>故障自动重启</th><th>重启次数</th><th>操作</th></tr></thead>
        <tbody>{report.units.map(unit => <tr key={unit.id}>
          <td><strong>{unit.title}</strong></td><td>{labels[unit.state] || "暂不可用"}</td>
          <td>{unit.restart ? "已配置" : "—"}</td><td>{unit.restart ? unit.restarts : "—"}</td>
          <td>{unit.action ? <button className="qc-button" type="button" disabled={busy}
            onClick={() => void start(unit)}>{unit.action}</button> : "—"}</td>
        </tr>)}</tbody>
      </table>
    </div>}
    <p className="qc-ops-note">每 15 秒更新。采集通道显示本机连接服务的运行状态。请在采集批次页核对远端是否在线。</p>
    <p className="qc-ops-note">运行归档会传输新增的采集数据，并为校验通过的回合建立待派发任务。这里无法启停采集设备。</p>
  </section>;
}
