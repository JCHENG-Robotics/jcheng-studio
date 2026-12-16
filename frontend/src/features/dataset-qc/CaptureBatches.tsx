import { useAuth } from "../../components/AuthGate";
import { useEffect, useState } from "react";
import { reviewHref } from "../../workbenchNavigation";
import { Recorders, SharedGroups, type Registry } from "./Registration";
import { localReviewsSchema } from "./model";

type Batch = {
  batch: string; revision: string; title: string; count: number;
  status: "matched" | "archived" | "ambiguous" | "invalid" | "blocked" | "unavailable" | "unmatched";
  dataset?: string; registrationRevision?: string;
};
type Report = { batches: Batch[]; invalid: string[]; registry?: Registry; registering?: boolean; registryError?: boolean };
const labels = { archived: "归档已校验", matched: "双路视频索引一致", ambiguous: "匹配不唯一", unmatched: "尚未匹配",
  unavailable: "总库暂不可用", invalid: "索引不完整", blocked: "共享索引未通过检查" };

function useBatches() {
  const [attempt, setAttempt] = useState(0);
  const [report, setReport] = useState<Report>();
  const [error, setError] = useState(false);
  useEffect(() => {
    const controller = new AbortController();
    setError(false);

    void fetch("/_studio-lan/capture-batches", { signal: controller.signal, cache: "no-store" })
      .then(async response => {
        if (!response.ok) throw new Error();
        const body = await response.json();
        if (!Array.isArray(body.batches) || !Array.isArray(body.invalid)) throw new Error();
        if (!controller.signal.aborted) setReport(body);
      }).catch(() => { if (!controller.signal.aborted) { setError(true); setReport(undefined); } });
    return () => controller.abort();
  }, [attempt]);
  useEffect(() => {
    const timer = window.setInterval(() => {
      if (document.visibilityState === "visible") setAttempt(n => n + 1);
    }, report?.registering ? 1500 : 30000);
    return () => window.clearInterval(timer);
  }, [report?.registering]);
  return { report, error, retry: () => setAttempt(n => n + 1) };
}

function historicalCount(row: Batch) {
  try {
    const key = "studio.qc-preview:" + JSON.stringify([row.batch, row.revision]);
    const entries = localReviewsSchema.parse(JSON.parse(localStorage.getItem(key) ?? "[]"));
    return new Set(entries.map(entry => entry.episodeId)).size + " 回合";
  } catch { return "无法读取"; }
}

function Destination({ row }: { row: Batch }) {
  return <div className="qc-inline-actions">
    <span>{labels[row.status]}</span>
    {(row.status === "matched" || row.status === "archived") && row.dataset &&
      <a href={reviewHref("pool", { dataset: row.dataset, ...(row.registrationRevision ? { revision: row.registrationRevision } : {}) })}>打开共享任务池</a>}
  </div>;
}

export function BatchDestination({ batch, revision }: { batch: string; revision: string }) {
  const { report, error, retry } = useBatches();
  const row = report?.batches.find(item => item.batch === batch && item.revision === revision);
  return <section className="qc-panel qc-ops-panel qc-ops-body">
    <div className="qc-inline-actions">
      {row ? <Destination row={row} /> : <span role="status">{error ? "无法读取批次索引" : report ? "批次未登记" : "正在核对批次…"}</span>}
      <button type="button" className="qc-button" onClick={retry}>重新核对</button>
    </div>
    <p className="qc-form-note">此处仅回放录像和查阅本浏览器的历史初审。正式质检在共享任务池完成。</p>
  </section>;
}

function LocalEpisodes() {
  const [summary, setSummary] = useState("正在读取本机回合…");
  useEffect(() => {
    const controller = new AbortController();
    void fetch("/api/ckw-review/episodes", { signal: controller.signal, cache: "no-store" })
      .then(async response => {
        if (!response.ok) throw new Error();
        const episodes: { review?: { verdict: string } | null }[] = await response.json();
        const done = episodes.filter(row => row.review?.verdict === "pass" || row.review?.verdict === "fail").length;
        if (!controller.signal.aborted) setSummary(`${episodes.length} 个回合，${done} 个已有初审结论`);
      }).catch(() => { if (!controller.signal.aborted) setSummary("初审统计暂不可用"); });
    return () => controller.abort();
  }, []);
  return <section className="qc-panel qc-ops-panel">
    <div className="qc-ops-heading"><h2>本机 ckw 采集</h2>
      <a href="/#/data-review/ckw">本机 ckw 回合与初审</a>
    </div>
    <div className="qc-ops-body"><strong>{summary}</strong>
      <p className="qc-form-note">初审记录保存在采集服务。共享质检以入库数据集为准。</p>
    </div>
  </section>;
}

export function CaptureBatches() {
  const collector = useAuth().actor?.role === "collector";
  const { report, error, retry } = useBatches();
  return <>
    {report?.registry && <Recorders registry={report.registry} retry={retry} />}
    {report?.registering && <p role="status">正在读取采集端和共享目录…</p>}
    {report?.registryError && <p className="qc-alert" role="alert">自动登记失败，等待下一轮扫描。</p>}
    <section className="qc-panel qc-ops-panel">
      <div className="qc-ops-heading"><h2>Thor 采集批次</h2>
        {!report?.registry && <button type="button" className="qc-button" onClick={retry}>刷新批次</button>}</div>
      {error && <p className="qc-alert" role="alert">无法读取批次索引，请刷新重试。</p>}
      {!report && !error && <p role="status" className="qc-ops-note">正在核对采集批次…</p>}
      {report && <>
        {report.invalid.length > 0 && <p className="qc-alert" role="alert">{report.invalid.length} 个快照无法读取。</p>}
        {!report.batches.length ? <p className="qc-ops-note">暂无已登记的 Thor 批次。</p> :
          <div className="qc-ops-table-wrap" tabIndex={0} role="region" aria-label="Thor 采集批次">
            <table className="qc-ops-table">
              <thead><tr><th>任务与批次</th><th>回合数</th><th>本浏览器初审</th><th>共享质检</th><th>原始记录</th></tr></thead>
              <tbody>{report.batches.map(row => <tr key={row.batch}>
                <td><strong>{row.title}</strong><br />{row.revision}</td>
                <td>{row.count}</td><td>{historicalCount(row)}</td>
                <td><Destination row={row} /></td>
                <td><a href={reviewHref("batches", { batch: row.batch })}>批次回放</a></td>
              </tr>)}</tbody>
            </table>
          </div>}
      </>}
      <p className="qc-ops-note">按全部回合的来源编号、帧数和两路视频分段定位数据集。历史初审单独保留，不计入共享质检。</p>
    </section>
    {report?.registry ? !collector && <SharedGroups registry={report.registry} /> : !report?.registering && <LocalEpisodes />}
    <div className="qc-inline-actions">
      <a className="qc-button" href="/#/capture-workbench">返回数据采集</a>
      {!collector && <a className="qc-button" href={reviewHref("catalog")}>浏览全部已入库数据</a>}
    </div>
  </>;
}
