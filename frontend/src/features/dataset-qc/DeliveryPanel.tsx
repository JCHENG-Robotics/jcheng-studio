import { useEffect, useState } from "react";
import { reviewHref } from "../../workbenchNavigation";
import { Requests, useIntake } from "./Intake";
import type { ReviewSource } from "./Registration";
import "./DeliveryPanel.css";

const names: Record<string, string> = {
  "orin-ckw": "本机 ckw", thor: "Thor", "orin-ti5robot": "Orin · ti5robot", "titan-agx": "钛虎 AGX",
};
const stages: Record<string, string> = {
  reading: "读取源文件", checking: "检查视频与索引", publishing: "传输至归档目录并校验",
  registering: "登记本地副本", archived: "已归档", resolved: "来源恢复或记录已移除",
};
const modes: Record<string, string> = {
  ready: "正常", held: "待核对", unavailable: "不可用", baseline: "待初始化", unconfigured: "未配置",
};
type Attempt = { at: string; stage: string; problem?: string };
type Counts = { queued: number; assigned: number; done: number; approval: number; requeued: number; rereview: number; unplanned: number };
type Item = Attempt & {
  item: string; target: string; label: string; title?: string; archive?: string; bytes?: number;
  dataset?: string; revision?: string; counts?: Counts; manifests?: number; attempts: number; history: Attempt[];
};
type Summary = {
  at: string; archived: number; held: number; queued: number;
  sources: Record<string, string>; direct?: Record<string, string>;
};
type Delivery = { source?: ReviewSource; configured: boolean; status?: Summary | { unavailable: true }; location?: string; items: Item[] };

const time = (value: string) => new Date(value).toLocaleString("zh-CN", { hour12: false });
function stage(item: Attempt) {
  return (stages[item.stage] ?? "等待检查") + (item.problem ? " · " + item.problem : "");
}

function review(item: Item) {
  const c = item.counts;
  if (!c || !item.dataset || !item.revision) return "—";
  const params = { dataset: item.dataset, revision: item.revision };
  return <>
    <div>待派发 {c.queued + c.requeued} · 审核中 {c.assigned + c.rereview} · 已完成 {c.done}</div>
    {!!c.approval && <div>复审待批 {c.approval}</div>}
    {!!c.unplanned && <div>等待建任务 {c.unplanned}</div>}
    <div className="qc-inline-actions">
      <a href={reviewHref("pool", params)}>查看任务</a>
      <a href={reviewHref("exports", params)}>场景与导出 · {item.manifests} 份清单</a>
    </div>
  </>;
}

export function DeliveryPanel() {
  const [report, setReport] = useState<Delivery>();
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [sending, setSending] = useState(false);
  const [filter, setFilter] = useState("all");
  const [reload, setReload] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    let timer: number;
    async function refresh() {
      try {
        if (document.hidden) return;
        const response = await fetch("/_studio-lan/delivery", { cache: "no-store", signal: controller.signal });
        if (response.status === 401) window.dispatchEvent(new Event("studio:auth-required"));
        if (!response.ok) throw new Error();
        const data: Delivery = await response.json();
        if (!controller.signal.aborted) { setReport(data); setError(""); }
      } catch {
        if (!controller.signal.aborted) {
          // Keep the last successful report; only surface the degraded state.
          setError("交付记录暂不可用，请检查后台服务。");
        }
      } finally {
        if (!controller.signal.aborted) timer = window.setTimeout(refresh, 8000);
      }
    }
    void refresh();
    return () => { controller.abort(); window.clearTimeout(timer); };
  }, [reload]);

  async function retry() {
    if (!window.confirm("重新扫描全部来源？将重试可读取的待处理文件，同时归档新回合并建立待派发任务。")) return;
    setSending(true);
    try {
      const response = await fetch("/_studio-lan/services", {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ unit: "archive" }),
      });
      if (response.status === 401) window.dispatchEvent(new Event("studio:auth-required"));
      const result = await response.json();
      setNotice(response.ok ? "已提交归档请求，请查看下方进度和最近检查时间。" : result.detail || "启动请求失败。");
      setReload(v => v + 1);
    } catch { setNotice("未能确认请求结果，请刷新检查。"); }
    finally { setSending(false); }
  }

  const source = report?.source;
  const intake = useIntake(!!source);
  if (source) return <div className="qc-delivery">
    <section className="qc-panel qc-ops-panel">
      <div className="qc-ops-heading"><h2>共享审核总库</h2>
        <button type="button" className="qc-button" onClick={() => setReload(v => v + 1)}>刷新</button>
      </div>
      <div className="qc-ops-body">
        <p><strong>{source.host}</strong> · <code>{source.root}</code></p>
        {source.available ? <dl>
          <div><dt>回合数据</dt><dd>{source.groups} 个回合组 · {source.episodes} 个回合</dd></div>
          <div><dt>图像数据</dt><dd>{source.galleries} 个图像集 · {source.images} 张图像</dd></div>
          <div><dt>最近扫描</dt><dd>{source.at && time(source.at)} · {source.waiting} 批等待</dd></div>
        </dl> : <p className="qc-alert" role="alert">共享源未通过核对或扫描超时，已暂停派发。请检查共享目录扫描服务。</p>}
        <p>新录制原件保留在采集端。Studio 只读扫描共享目录，已停用原件自动归档。</p>
        <div className="qc-inline-actions">
          {source.available && <a href={reviewHref("catalog")}>打开数据总库</a>}
          <a href={reviewHref("batches")}>查看采集批次</a>
          <a href={reviewHref("services")}>检查后台服务</a>
        </div>
      </div>
    </section>
    <Requests intake={intake} manage />
  </div>;
  const summary = report?.status && !("unavailable" in report.status) ? report.status : undefined;
  const rows = report?.items.filter(item => filter === "all" || (filter === "held" ? item.problem : item.target === filter)) ?? [];
  return <div className="qc-delivery">
    <section className="qc-panel qc-ops-panel">
      <div className="qc-ops-heading"><h2>原件自动归档</h2>
        <div className="qc-inline-actions">
          <button className="qc-button" type="button" onClick={() => setReload(v => v + 1)}>刷新</button>
          {report?.configured && <button className="qc-button" type="button" disabled={sending} onClick={() => void retry()}>
            重新扫描并重试</button>}
        </div>
      </div>
      {error && <p className="qc-alert" role="alert">{error}</p>}
      {notice && <p className="qc-ops-note" role="status">{notice}</p>}
      {!error && !summary && <p className="qc-ops-note" role="status">{!report ? "正在读取交付记录…" :
        report.configured ? "等待归档服务返回检查结果。" : "尚未配置归档服务。"}</p>}
      {summary && <>
        <div className="qc-ops-body">
          <strong>已归档 {summary.archived} 组 · 待核对 {summary.held} 项 · 待派发 {summary.queued} 条</strong>
          <p>最近检查 {time(summary.at)}{Date.now() - Date.parse(summary.at) > 300000 && " · 检查结果可能已过期"}</p>
          {report?.location && <p>归档位置 <code>{report.location}</code></p>}
          <dl>{Object.entries(names).map(([id, name]) => {
            const local = summary.sources[id];
            const direct = summary.direct?.[id];
            return <div key={id}><dt>{name}</dt><dd>
              {direct && <span>文件直连 · {modes[direct] ?? "未知"}</span>}
              <span>{id === "thor" ? "转换批次" : id === "orin-ckw" ? "已保存回合" : "导入目录"} · {modes[local] ?? "未知"}</span>
            </dd></div>;
          })}</dl>
        </div>
        <p className="qc-ops-note">这里显示文件来源的检查结果。<a href={reviewHref("batches")}>查看采集端在线状态</a></p>
      </>}
    </section>
    {report?.configured && <section className="qc-panel qc-ops-panel">
      <div className="qc-ops-heading"><h2>传输与审核进度</h2>
        <select aria-label="筛选归档记录" value={filter} onChange={e => setFilter(e.target.value)}>
          <option value="all">全部记录</option><option value="held">仅看待核对</option>
          {Object.entries(names).map(([id, label]) => <option key={id} value={id}>{label}</option>)}
        </select>
      </div>
      {!rows.length ? <p className="qc-ops-note">{filter === "all"
        ? "暂无新增归档记录。启用归档前已保存的历史回合不会自动重新入库。" : "没有符合当前条件的记录。"}</p> :
        <div className="qc-ops-table-wrap" role="region" aria-label="归档记录" tabIndex={0}>
          <table className="qc-ops-table"><thead><tr><th>来源与文件</th><th>归档进度</th><th>审核与交付</th></tr></thead>
            <tbody>{rows.map(item => <tr key={item.item}>
              <td><strong>{names[item.target]}{item.title && " · " + item.title}</strong><div>{item.label}</div>
                {item.bytes != null && <small>归档包 {(item.bytes / 1048576).toFixed(2)} MiB</small>}</td>
              <td><strong className={item.problem ? "qc-transfer-error" : ""}>{stage(item)}</strong>
                {!!item.history.length && <details><summary>处理 {item.attempts} 次 · 最近记录</summary>
                  {item.history.map((entry, i) => <p key={i}>{time(entry.at)} · {stage(entry)}</p>)}</details>}
                {item.stage === "archived" && item.archive && report.location && <details>
                  <summary>原件位置</summary><code>{report.location}/{item.archive}/raw</code>
                </details>}</td>
              <td>{review(item)}</td>
            </tr>)}</tbody>
          </table>
        </div>}
      <p className="qc-ops-note">每 8 秒刷新，保留最近 5 次处理结果供查看。归档校验通过后仍需人工审核和训练准入检查。</p>
    </section>}
  </div>;
}
