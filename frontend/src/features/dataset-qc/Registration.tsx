import { useState } from "react";
import { Apply, Requests, useIntake, type Intake } from "./Intake";
import { capturePath, reviewHref } from "../../workbenchNavigation";

type RecordSummary = { batchId: string; count: number; reviewed: number; revision: string };
type Recording = RecordSummary & { archiveDataset?: string; archiveRevision?: string; provisional: number; passed: number; failed: number; index?: number; savedAt?: string };
type Dataset = RecordSummary & { archived?: boolean; title: string; dataset: string; issues: string[] };
const labels = { ok: "已读取", offline: "暂时离线", invalid: "无法读取", unconfigured: "未配置", partial: "部分待核对" };
type Source = { target: string; label: string; status: keyof typeof labels; invalid?: number; excluded?: number; batches: Recording[] };
type Archive = { unavailable: true } | { unavailable?: false; at: string; held: number; archived: number; queued?: number; inserted?: number; direct?: Record<string, string>; sources: Record<string, string> };
export type ReviewSource = {
  host: string; root: string; available: boolean; at?: string; groups?: number; episodes?: number;
  galleries?: number; images?: number; waiting?: number;
};
export type Registry = { intakeEnabled?: boolean; source?: ReviewSource; archive?: Archive | null; scanned: string; available: boolean; catalogTime?: string; sources: Source[]; groups: Dataset[] };

function stamp(iso: string) {
  return new Date(iso).toLocaleString("zh-CN", { hour12: false });
}

function RecordList({ rows, target, intake }: { rows: Recording[]; target: string; intake?: Intake }) {
  const count = rows.reduce((total, row) => total + row.count, 0);
  const reviewed = rows.reduce((total, row) => total + row.reviewed, 0);
  if (!count) return <>暂无已保存回合</>;
  return <details>
    <summary>{count} 个回合，{reviewed} 个已有初审结论</summary>
    {rows.map(row => <div className="qc-inline-actions" key={row.batchId}>
      <code title={row.batchId}>{row.batchId.slice(0, 12)}</code>
      {row.index !== undefined && row.savedAt
        ? <a href={"/#/data-review/ckw?" + new URLSearchParams({ episode: String(row.index), saved: row.savedAt })}>
          回合 {row.index} · {stamp(row.savedAt)}</a>
        : <span>{row.count} 个回合</span>}
      <span>初审通过 {row.passed} · 未通过 {row.failed} · 待确认 {row.count - row.reviewed}</span>
      {row.archiveDataset && row.archiveRevision &&
        <a href={reviewHref("pool", { dataset: row.archiveDataset, revision: row.archiveRevision })}>归档审核进度</a>}
      {intake && !row.provisional && <Apply intake={intake} target={target} batchId={row.batchId} revision={row.revision} />}
      {row.provisional > 0 && <span>{row.provisional} 条仅有临时编号，需核对来源</span>}
    </div>)}
  </details>;
}

function ArchiveStatus({ archive }: { archive: Archive }) {
  if (archive.unavailable) return <p className="qc-alert" role="alert">归档服务暂未返回检查结果。</p>;
  const stale = Date.now() - Date.parse(archive.at) > 5 * 60 * 1000;
  return <div className="qc-ops-note">
    <strong>原件自动归档</strong> · 已校验 {archive.archived} 组 · 待核对 {archive.held} 项 · 最近检查 {stamp(archive.at)}
    {stale && <span role="status"> · 等待下一次归档结果</span>}
    {archive.queued !== undefined && <p>归档回合中有 {archive.queued} 条待派发，最近一次检查新增 {archive.inserted ?? 0} 条。</p>}
    <p>新录制完成归档和视频检查后，自动建立待派发任务。主管负责分配审核员，历史数据保持原状。</p>
  </div>;
}

function archiveSource(archive: Archive | null | undefined, target: string) {
  if (!archive || archive.unavailable) return "";
  const direct = archive.direct?.[target];
  if (direct) {
    const status = direct === "ready" ? "文件直连正常" : direct === "held" ? "直连文件待核对" : "文件直连不可用";
    const inbox = archive.sources[target];
    return status + (inbox === "ready" ? " · 可导入" : inbox === "held" ? " · 导入待核对" : "");
  }
  switch (archive.sources[target]) {
    case "ready": return target === "orin-ckw" ? "保存后归档" : target === "thor" ? "转换后归档" : "仅接收导入目录";
    case "held": return "有记录待核对";
    case "unavailable": return "归档源不可用";
    case "baseline": return "待初始化";
    default: return "未接入";
  }
}

export function Recorders({ registry, retry }: { registry: Registry; retry: () => void }) {
  const intake = useIntake(!!registry.intakeEnabled);
  return <><section className="qc-panel qc-ops-panel">
    <div className="qc-ops-heading">
      <h2>采集端登记</h2>
      <div className="qc-inline-actions"><span>最近读取 {stamp(registry.scanned)}</span>
        <button type="button" className="qc-button" onClick={retry}>刷新批次</button>
      </div>
    </div>
    <div className="qc-ops-table-wrap" tabIndex={0} role="region" aria-label="采集端登记">
      <table className="qc-ops-table">
        <thead><tr><th>来源</th><th>索引状态</th><th>已保存的回合</th>{registry.archive && <th>归档方式</th>}<th>操作</th></tr></thead>
        <tbody>{registry.sources.map(source => <tr key={source.target}>
          <td><strong>{source.label}</strong></td>
          <td>{labels[source.status]}{source.invalid ? ` · ${source.invalid} 条标识或帧数异常` : ""}
            {source.excluded ? ` · 已排除 ${source.excluded} 条` : ""}</td>
          <td>{source.status === "ok" || source.status === "partial"
            ? <RecordList rows={source.batches} target={source.target} intake={registry.intakeEnabled ? intake : undefined} /> : "—"}</td>
          {registry.archive && <td>{archiveSource(registry.archive, source.target)}</td>}
          <td><a href={"/#" + capturePath(source.target)}>进入采集</a>
            {source.target === "orin-ckw" && <> · <a href="/#/data-review/ckw">本机 ckw 回合与初审</a></>}</td>
        </tr>)}</tbody>
      </table>
    </div>
    {registry.archive && <ArchiveStatus archive={registry.archive} />}
    <p className="qc-ops-note">每 30 秒自动登记已保存回合的元数据。展开数量可查看批次编号。设备端记录和共享目录分别统计，初审结论仅供参考。</p>
  </section>
    {registry.intakeEnabled && <Requests intake={intake} />}
  </>;
}

export function SharedGroups({ registry }: { registry: Registry }) {
  const [search, setSearch] = useState("");
  const [issues, setIssues] = useState(false);
  const rows = registry.groups.filter(row => (!issues || row.issues.length > 0) &&
    (row.title + row.batchId).toLowerCase().includes(search.trim().toLowerCase()));
  const count = registry.groups.reduce((n, row) => n + row.count, 0);
  const blocked = registry.groups.filter(row => row.issues.length).length;
  return <section className="qc-panel qc-ops-panel">
    <div className="qc-ops-heading"><h2>共享目录 · 索引检查</h2>
      {registry.catalogTime && <span>目录扫描 {stamp(registry.catalogTime)}</span>}</div>
    {registry.source && <p className="qc-ops-note" style={{ overflowWrap: "anywhere" }}>
      审核总库 · {registry.source.host} · {registry.source.root}
      {registry.source.available && <> · <a href={reviewHref("catalog")}>{registry.source.galleries} 个图像集 · {registry.source.images} 张图像</a></>}
    </p>}
    {!registry.available && <p className="qc-alert" role="alert">共享目录暂不可用，等待扫描恢复。</p>}
    {(registry.available || registry.groups.length > 0) && <>
      <div className="qc-ops-toolbar qc-ops-fields">
        <strong>{registry.groups.length} 个回合组 · {count} 个回合</strong>
        <input type="search" aria-label="搜索共享回合组" placeholder="搜索名称或登记编号" value={search}
          onChange={event => setSearch(event.target.value)} />
        <label><input type="checkbox" checked={issues} onChange={event => setIssues(event.target.checked)} />仅看异常（{blocked}）</label>
      </div>
      <div className="qc-ops-table-wrap" tabIndex={0} role="region" aria-label="共享目录索引">
        <table className="qc-ops-table">
          <thead><tr><th>数据集</th><th>登记编号</th><th>回合</th><th>索引检查</th><th>正式审核</th></tr></thead>
          <tbody>{rows.map(row => <tr key={row.batchId}>
            <td>{row.archived && <strong>已归档 · </strong>}{row.title}</td><td><code title={row.batchId}>{row.batchId.slice(0, 12)}</code></td>
            <td>{row.count}</td><td>{row.issues.join("、") || "通过"}</td>
            <td>{row.issues.length || !row.dataset ? "暂缓派发" :
              <a href={reviewHref("pool", { dataset: row.dataset, revision: row.revision })}>查看进度</a>}</td>
          </tr>)}</tbody>
        </table>
      </div>
      {!rows.length && <p className="qc-ops-note">没有符合筛选条件的回合组。</p>}
      <p className="qc-ops-note">按任务分组，检查来源、指纹格式、帧数和视频分段。录像内容与训练准入需分别核验。</p>
    </>}
  </section>;
}
