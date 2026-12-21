import { useCallback, useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import { FrameReview, type FrameData } from "./FrameReview";
import { integrated, reviewHref, sharedApi } from "../../workbenchNavigation";
import { roleLabels, type WorkbenchDestination } from "../../components/WorkbenchSidebar";
import { episodeLabel } from "./model";
import { stages } from "./Intake";
import { shortDate } from "./operations";
import { HttpError, httpRequest } from "../../api/http";
import { Panel, Submit } from "./ui";
import {
  filterSnapshotEpisodes, snapshotExclusionLabels, snapshotReasonBadges,
  snapshotStatusLabels, type ReviewSnapshot,
} from "./snapshotView";

export type SharedPage = Exclude<WorkbenchDestination, "services" | "home" | "capture" | "batches" | "devices">;
export const sharedPages: Array<{ id: SharedPage; label: string }> = [
  { id: "catalog", label: "数据总库" },
  { id: "exports", label: "导出清单" },
  { id: "dispatch", label: "批次派发" },
  { id: "mine", label: "个人看板" },
  { id: "pool", label: "人工质检入口" },
  { id: "frames", label: "帧级诊断" },
  { id: "approvals", label: "复审审批" },
  { id: "history", label: "历史审计" },
  { id: "training", label: "训练数据集" },
  { id: "accounts", label: "账号管理" },
];

type Dataset = { revision?: string; batchId?: string; stage?: keyof typeof stages; progress?: {done: number}; id: string; name: string; date?: string; kind?: "episodes" | "images"; sampleLabels?: string[]; scenario: string; task: string; assigned: number; episodeCount: number };
type Task = {
  id: number; episode: number; batch: string; version: number; plan: string;
  status: "queued" | "assigned" | "done"; reviewer: string | null;
  current: boolean; expires: number | null; mine: boolean;
  verdict: string | null; previous: number | null;
};
type ReviewRequest = {
  id: number; task: number; episode: number; version: number; requester: string; reason: string; at: string;
  status: "pending" | "approved" | "rejected"; decided_by: string | null; decision_note: string | null;
  next_task: number | null;
};
type Person = { name: string; role: "manager" | "reviewer" | "collector"; enabled: number };
type Learning = {
  status: "missing" | "stale" | "current"; qualified: boolean; result?: string; scope?: string;
  sourceSha256?: string; reportSha256?: string; learningRoot?: string; frames?: number; episodeCount?: number;
  actionDifferenceFrames?: number; limitations?: string[];
  summary?: { checks: number; errors: number; warnings: number; skipped: number };
  checks?: Array<{ id: string; status: string; message: string }>;
};
type AdmissionKind = "license" | "authorization" | "calibration" | "action";
type Admission = {
  sourceSha256: string; capturedAt: string; softwareAudit?: { result: string; frames: number };
  findings: Array<{ kind: AdmissionKind; status: "missing" | "partial"; summary: string; required: string; source?: string }>;
  submissions: Array<{ id: number; kind: AdmissionKind; reference: string; note: string;
    action_source: "policy-request" | "driver-target" | null; actor: string; at: string }>;
};
const admissionKinds: Record<AdmissionKind,string> = {
  license: "训练使用许可", authorization: "采集授权", calibration: "实机标定", action: "训练动作语义",
};
type ReviewState = {
  registration?: { revision: string; batchId: string; issues: string[] } | null;
  progress?: { unplanned: number; queued: number; assigned: number; done: number; approval: number; requeued: number; rereview: number } | null;
  actor: Pick<Person, "name" | "role">;
  admission?: Admission | null;
  learning: Learning; frameEpisodes: Array<{ episode: number; frames: number; flags: number }>;
  datasets: Dataset[]; batches: Array<{ id: string; name: string; episodes: number }>; tasks: Task[];
  requests: ReviewRequest[]; people: Person[]; reasons: Record<string, string>; candidates: number;
  audit: Array<{ id: number; actor: string; action: string; detail: string; at: string }>;
  manifests: Array<{ id: number; actor: string; format: string; entries: number; at: string; scope: "candidates" | "training" }>;
};
type Detail = {
  current: boolean; technical: string; initial: string; issues: string[]; note: string; frames: number | null;
  views: Record<string, { start?: number; end?: number; preview?: string }>;
  history: Array<{ task: number; version: number; actor: string; verdict: string; at: string; reason: string; note: string }>;
};
type ActionResult = { count?: number; key?: string; manifest?: number };
type Mutate = (action: string, fields?: Record<string, unknown>, message?: string) => Promise<ActionResult | undefined>;

const api = sharedApi();
let tabId: string | undefined;
const verdicts: Record<string, string> = { pass: "通过", fail: "失败", pending: "待确认" };
const technical: Record<string, string> = { pass: "通过", fail: "失败", pending: "待核验" };
const cameraNames: Record<string, string> = {
  top: "俯视", front: "正面", wrist: "腕部", leftWrist: "左腕", rightWrist: "右腕",
  "observation.images.top": "俯视", "observation.images.wrist": "腕部",
};
const taskStatus = (task: Task) => !task.current ? "版本已变化" : task.status === "queued" ? "待派发" :
  task.status === "done" ? "已完成" : task.expires ? "审核中" : "待认领";

async function request<T>(path: string, payload?: Record<string, unknown>, signal?: AbortSignal): Promise<T> {
  tabId ??= Array.from(crypto.getRandomValues(new Uint8Array(18)), byte => byte.toString(16).padStart(2, "0")).join("");
  try {
    const value = await httpRequest<T>(api + path, {
      signal,
      headers: { "X-Studio-QC-Tab": tabId },
      body: payload ? payload : undefined,
      notifyAuth: false,
    });
    return (value ?? undefined) as T;
  } catch (error) {
    if (error instanceof HttpError) {
      const raw = (error.data as { error?: unknown } | null)?.error;
      const message = typeof raw === "string" && raw ? raw : "质检服务暂不可用，请刷新重试。";
      throw new HttpError(message, error.status, error.data);
    }
    throw error;
  }
}

function Table({ columns, rows, empty }: { columns: string[]; rows: Array<{ key: string | number; cells: ReactNode[] }>; empty: string }) {
  return <div className="qc-ops-table-wrap" tabIndex={0} role="region" aria-label={columns.join("、")}>
    <table className="qc-ops-table">
      <thead><tr>{columns.map(label => <th key={label} scope="col">{label}</th>)}</tr></thead>
      <tbody>{rows.length ? rows.map(({ key, cells }) => <tr key={key}>
        {cells.map((cell, index) => <td key={columns[index]}>{cell}</td>)}
      </tr>) : <tr><td colSpan={columns.length} className="qc-ops-empty">{empty}</td></tr>}</tbody>
    </table>
  </div>;
}

function submitForm(fn: (fields: FormData) => void) {
  return (event: FormEvent<HTMLFormElement>) => { event.preventDefault(); fn(new FormData(event.currentTarget)); };
}

function EvidenceVideos({ views, params }: { views: Detail["views"]; params: URLSearchParams }) {
  const [parallel, setParallel] = useState(false);
  const [camera, setCamera] = useState(() => Object.keys(views)[0] ?? "");
  const [offset, setOffset] = useState(0);
  const [duration, setDuration] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [failures, setFailures] = useState<string[]>([]);
  const videos = useRef(new Map<string, HTMLVideoElement>());
  const cameras = parallel ? Object.keys(views) : [camera].filter(Boolean);
  function seek(value: number) {
    setOffset(value);
    videos.current.forEach(video => {
      if (Number.isFinite(video.duration)) video.currentTime = Math.max(0, video.duration - duration + value);
    });
  }
  function refreshDuration() {
    const lengths = [...videos.current.values()].map(video => video.duration).filter(value => value > 0 && Number.isFinite(value));
    if (lengths.length) setDuration(Math.min(...lengths));
  }
  function changeLayout(next: boolean, nextCamera = camera) {
    videos.current.forEach(video => video.pause());
    setPlaying(false); setOffset(0); setDuration(0);
    setParallel(next); setCamera(nextCamera); setFailures([]);
  }
  function toggle() {
    if (playing) {
      videos.current.forEach(video => video.pause());
      setPlaying(false);
      return;
    }
    const from = offset >= duration ? 0 : offset;
    seek(from);
    const ready = [...videos.current.values()].filter(video => Number.isFinite(video.duration));
    setPlaying(ready.length > 0);
    void Promise.all(ready.map(video => video.play())).catch(() => {
      videos.current.forEach(video => video.pause()); setPlaying(false);
    });
  }
  useEffect(() => {
    if (duration > 0) {
      const start = (video: HTMLVideoElement) => {
        if (Number.isFinite(video.duration)) video.currentTime = Math.max(0, video.duration - duration);
      };
      videos.current.forEach(start);
    }
  }, [duration]);
  if (!cameras.length) return <p>当前回合暂无可播放视角。</p>;
  return <div className="qc-ops-form">
    <div className="qc-inline-actions">
      {!parallel && <label>相机视角<select aria-label="相机视角" value={camera} onChange={event => changeLayout(false, event.target.value)}>
        {Object.keys(views).map(key => <option key={key} value={key}>{cameraNames[key] ?? key}</option>)}
      </select></label>}
      {Object.keys(views).length > 1 && <button type="button" className="qc-button" aria-pressed={parallel}
        onClick={() => changeLayout(!parallel)}>{parallel ? "单视角" : "并排视角"}</button>}
    </div>
    <div key={parallel ? "parallel" : camera} className={parallel ? "qc-shared-videos" : ""}>
      {cameras.map(key => <div key={key}>
        <strong>{cameraNames[key] ?? key}</strong>
        <video ref={video => { if (video) videos.current.set(key, video); else videos.current.delete(key); }} playsInline preload="metadata"
          aria-label={(cameraNames[key] ?? key) + "质检短片"} onLoadedMetadata={refreshDuration}
          onTimeUpdate={event => {
            if (key === cameras.find(item => !failures.includes(item)) && playing) {
              const next = Math.max(0, event.currentTarget.currentTime - (event.currentTarget.duration - duration));
              setOffset(Math.min(next, duration));
            }
          }}
          onEnded={() => { videos.current.forEach(video => video.pause()); setPlaying(false); }}
          onError={() => setFailures(previous => [...previous, key])}
          src={`${api}media?${params}&camera=${encodeURIComponent(key)}`} />
        {failures.includes(key) && <p role="status">该视角短片暂不可用</p>}
        {typeof views[key]?.start === "number" && typeof views[key]?.end === "number" &&
          <small>原片定位 {views[key].start?.toFixed(2)}–{views[key].end?.toFixed(2)} 秒</small>}
      </div>)}
    </div>
    <div className="qc-ops-toolbar qc-ops-fields">
      <button type="button" className="qc-button" disabled={!duration} onClick={toggle}>{playing ? "暂停" : "播放"}</button>
      <label>回合末段时间轴<input type="range" min={0} max={duration} step={0.01} disabled={!duration}
        value={Math.min(offset, duration)} onChange={event => seek(Number(event.target.value))} /></label>
      <span>{offset.toFixed(2)} / {duration.toFixed(2)} 秒</span>
    </div>
    {parallel && <small>按短片末端对齐共同预览时段。原始帧同步由采集记录与结构检查核验。</small>}
  </div>;
}

function FrameEvidence({ dataset, id, episode }: { dataset: string; id?: number; episode?: number }) {
  const [data, setData] = useState<FrameData>();
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);
  const query = new URLSearchParams({ dataset, ...(id == null ? { episode: String(episode) } : { id: String(id) }) });
  const search = query.toString();
  useEffect(() => {
    const controller = new AbortController();
    void request<FrameData>(`frame?${search}`, undefined, controller.signal).then(setData)
      .catch(err => { if (!controller.signal.aborted) setError(err.message); });
    return () => controller.abort();
  }, [search, attempt]);
  if (error) return <div>
    <p className="qc-alert" role="alert">{error}</p>
    <button type="button" className="qc-button" onClick={() => { setError(""); setAttempt(value => value+1); }}>重读帧级证据</button>
  </div>;
  return data ? <FrameReview data={data} mediaQuery={query} /> : <p role="status">正在加载视频和遥测索引…</p>;
}

function Frames({ dataset, state, requested }: { dataset: string; state: ReviewState; requested: string | null }) {
  const [local, setLocal] = useState<number>();
  const episode = requested === null ? local ?? state.frameEpisodes[0]?.episode :
    state.frameEpisodes.find(row => String(row.episode) === requested)?.episode;
  function selectEpisode(value: string) {
    if (!integrated()) return setLocal(Number(value));
    const revision = state.registration?.revision;
    window.location.assign(reviewHref("frames", { dataset, episode: value, ...(revision ? { revision } : {}) }));
  }
  return <Panel title="视频与遥测">
    <div className="qc-ops-body qc-ops-form">
      {state.frameEpisodes.length ? <>
        <label>诊断回合<select aria-label="诊断回合" value={episode ?? ""} onChange={event => selectEpisode(event.target.value)}>
          {episode === undefined && <option value="" disabled>指定回合已变化，请重新选择</option>}
          {state.frameEpisodes.map(row => <option value={row.episode} key={row.episode}>
            {episodeLabel(row.episode)} · {row.frames} 帧 · {row.flags} 段提示
          </option>)}
        </select></label>
        {episode !== undefined && <FrameEvidence key={episode} dataset={dataset} episode={episode} />}
      </> : <p>{state.learning.status === "stale" ? "现有帧索引与当前批次版本不同。" : "该数据集还没有帧级索引，请选择已完成定位的批次。"}</p>}
    </div>
  </Panel>;
}

function AdmissionPanel({ admission, dataset, mutate, busy }: {
  admission: Admission; dataset: string; mutate: Mutate; busy: boolean;
}) {
  const [kind, setKind] = useState<AdmissionKind>("license");
  const [reference, setReference] = useState("");
  const [note, setNote] = useState("");
  const [actionSource, setActionSource] = useState("");
  const params = new URLSearchParams({dataset});
  const current = admission.findings.find(item => item.kind === kind);
  return <Panel title="训练准入证据">
    <div className="qc-ops-body qc-ops-form">
      <p>采集日 {admission.capturedAt} · 提交记录绑定当前源数据版本。</p>
      <div className="qc-inline-actions">
        <a href={`${api}admission-source?${params}&record=capture`} download>下载 Thor 采集日志</a>
        <a href={`${api}admission-source?${params}&record=driver`} download>下载录制和驱动源码摘录</a>
        {admission.softwareAudit && <a href={`${api}admission-source?${params}&record=software-learning`} download>下载按 Thor 软件映射复跑的 Learning 报告</a>}
      </div>
      {admission.softwareAudit && <p>软件映射诊断覆盖 {admission.softwareAudit.frames.toLocaleString("zh-CN")} 帧，Learning 复跑仍为 {admission.softwareAudit.result === "fail" ? "失败" : "需复核"}。</p>}
    </div>
    <Table columns={["门槛", "证据状态", "已核对的情况", "待补原始材料"]} empty="暂无准入记录"
      rows={admission.findings.map(item => ({key:item.kind,cells:[
        admissionKinds[item.kind],
        admission.submissions.some(row => row.kind === item.kind) ? "已提交 · 待复核" : item.status === "missing" ? "未找到" : "部分证实",
        <span>{item.summary}{item.source && <details className="qc-hash"><summary>归档 SHA-256</summary>{item.source}</details>}</span>,
        item.required,
      ]}))} />
    <form className="qc-ops-body qc-ops-form" onSubmit={submitForm(() => {
      void mutate("admission-note", {kind, source:admission.sourceSha256, reference, note, actionSource},
        "证据引用已登记，等待原件复核").then(result => {
          if (result) { setReference(""); setNote(""); }
        });
    })}>
      <h3>提交原始证据引用</h3>
      <label>证据类别<select aria-label="证据类别" value={kind} onChange={event => setKind(event.target.value as AdmissionKind)}>
        {Object.entries(admissionKinds).map(([value,label]) => <option key={value} value={value}>{label}</option>)}
      </select></label>
      {kind === "action" && <label>训练部署接口<select aria-label="训练部署接口" required value={actionSource}
        onChange={event => setActionSource(event.target.value)}>
        <option value="">请选择</option><option value="policy-request">策略输出接入同一驱动限幅前，请求值</option>
        <option value="driver-target">训练接口直接消费驱动处理后的目标</option>
      </select></label>}
      <label>原件引用<input aria-label="原件引用" value={reference} onChange={event=>setReference(event.target.value)}
        required maxLength={400} placeholder="文档链接、项目记录编号或原始文件路径" /></label>
      <label>适用范围与依据<textarea aria-label="适用范围与依据" value={note} onChange={event=>setNote(event.target.value)}
        required maxLength={1000} rows={3} placeholder={current?.required} /></label>
      <p>提交后进入原件复核。正式导出使用已核验的证据和匹配当前版本的 Learning 报告。</p>
      <Submit disabled={busy}>登记证据</Submit>
    </form>
    <Table columns={["类别", "原件引用", "说明", "提交者", "时间"]} empty="当前版本暂无补交材料"
      rows={admission.submissions.map(row=>({key:row.id,cells:[
        admissionKinds[row.kind], <span className="qc-hash">{row.reference}</span>,
        <span>{row.action_source && (row.action_source === "policy-request" ? "请求值 · " : "驱动目标 · ")}{row.note}</span>,
        row.actor, shortDate(row.at),
      ]}))} />
  </Panel>;
}

function ImageCatalog({ dataset }: { dataset: Dataset }) {
  const [index, setIndex] = useState(0);
  const labels = dataset.sampleLabels ?? [];
  const media = (variant: string) => api + "media?" + new URLSearchParams({
    dataset: dataset.id, sample: String(index), variant,
  });
  return <Panel title={dataset.name}>
    <div className="qc-ops-body qc-image-gallery">
      <div className="qc-image-breadcrumb">
        <a href={reviewHref("catalog")}>返回数据总库</a>
        <span>{dataset.scenario} / {dataset.task}</span>
      </div>
      {labels.length > 0 && <>
        <div className="qc-image-nav">
          <label>图像 <select value={index} onChange={e => setIndex(Number(e.target.value))}>
            {labels.map((label, i) => <option key={label} value={i}>{i + 1} / {labels.length} · {label}</option>)}
          </select></label>
          <button type="button" className="qc-button" disabled={index === 0} onClick={() => setIndex(index - 1)}>上一张</button>
          <button type="button" className="qc-button" disabled={index + 1 >= labels.length} onClick={() => setIndex(index + 1)}>下一张</button>
        </div>
        <div className="qc-image-pair">
          <figure><figcaption>原图</figcaption><img src={media("image")} alt={labels[index] + " 矿石场景原图"} /></figure>
          <figure><figcaption>实例分割掩码 · 伪彩色</figcaption><img src={media("colored-mask")} alt={labels[index] + " 实例分割掩码"} /></figure>
        </div>
        <a href={media("mask")} download={labels[index] + "-mask.png"}>下载原始掩码 PNG</a>
      </>}
    </div>
  </Panel>;
}

function WorkspaceCatalog({ datasets, gallery }: { datasets: Dataset[]; gallery: string | null }) {
  const [filter, setFilter] = useState("");
  const selected = datasets.find(row => row.kind === "images" && row.id === gallery);
  if (selected) return <ImageCatalog key={selected.id} dataset={selected} />;
  const term = filter.trim().toLowerCase();
  const matching = datasets.filter(row => `${row.name} ${row.scenario} ${row.task} ${row.id}`.toLowerCase().includes(term));
  function destination(row: Dataset, view: SharedPage) {
    return reviewHref(view, { dataset: row.id, ...(row.revision ? {revision: row.revision} : {}) });
  }
  const scenes = new Map<string, Map<string, Dataset[]>>();
  for (const row of matching) {
    const scene = row.scenario || "待分类";
    const task = row.task || "任务待复核";
    const tasks = scenes.get(scene) ?? new Map<string, Dataset[]>();
    const entries = tasks.get(task) ?? [];
    entries.push(row);
    tasks.set(task, entries);
    scenes.set(scene, tasks);
  }
  return <Panel title="按场景浏览">
    <div className="qc-ops-body qc-lan-search">
      <label>搜索数据集 <input value={filter} onChange={event => setFilter(event.target.value)} type="search" placeholder="名称、日期、场景或任务" /></label>
      <span role="status">{matching.length} / {datasets.length} 个数据集</span>
    </div>
    {matching.length === 0 && <p className="qc-ops-body">没有匹配的数据集</p>}
    {[...scenes].map(([scene, tasks]) => <section className="qc-catalog-scene" key={scene}>
      <h3 data-catalog-scene>{scene}</h3>
      {[...tasks].map(([task, entries]) => <details className="qc-catalog-task" key={task} open>
        <summary>{task}<span>{entries.length} 个数据集</span></summary>
        <Table columns={["批次日期", "数据集", "数量", "审核进度", "打开"]} empty="没有匹配的数据集"
          rows={[...entries].sort((a,b) => (a.date || a.name).localeCompare(b.date || b.name) || a.name.localeCompare(b.name)).map(row => ({ key: row.id, cells: [
            row.date || "待核", <strong>{row.name}</strong>,
            row.kind === "images" ? (row.sampleLabels?.length ?? 0) + " 张图像" : row.episodeCount + " 回合",
            row.kind === "images" ? "图像浏览" : row.stage ? <span title={row.batchId}>{stages[row.stage]}
              {row.progress && <small> · {row.progress.done}/{row.episodeCount}</small>}</span> : "—",
            row.kind === "images" ? <a href={reviewHref("catalog", { gallery: row.id })}>查看图像</a> : <div className="qc-inline-actions">
              <a href={destination(row,"pool")}>质检</a>
              {row.revision && <a href={destination(row,"frames")}>帧级诊断</a>}
              {row.revision && <a href={destination(row,"training")}>训练准入</a>}
            </div>,
          ] }))} />
      </details>)}
    </section>)}
  </Panel>;
}

function LearningReceipt({ receipt }: { receipt: Learning }) {
  if (receipt.status !== "current") return <p>
    {receipt.status === "stale" ? "源数据版本已变更，当前 Learning 报告已失效。" : "当前版本尚无 Learning 报告。"}
  </p>;
  const label = receipt.result === "pass" ? "通过" : receipt.result === "fail" ? "失败" : "需复核";
  return <section className="qc-ops-form" aria-label="Learning 核验凭据">
    <p>Learning 核验 <strong>{label}</strong> · {receipt.episodeCount} 条 · {receipt.frames?.toLocaleString("zh-CN")} 帧
      {receipt.summary && ` · ${receipt.summary.checks} 项检查 · ${receipt.summary.errors} 项错误`}</p>
    {receipt.checks?.map(check => <p key={`${check.id}:${check.message}`} className="qc-alert">{check.id} · {check.message}</p>)}
    <details><summary>查看数据版本与核验范围</summary>
      <p>范围 {receipt.scope === "telemetry-diagnostic" ? "遥测诊断" : "完整采集核验"}</p>
      {receipt.limitations?.map(note => <p key={note}>{note}</p>)}
      <p className="qc-hash">源数据 SHA-256 <code>{receipt.sourceSha256}</code></p>
      <p className="qc-hash">Learning 报告 SHA-256 <code>{receipt.reportSha256}</code></p>
      <p className="qc-hash">Learning 原生数据指纹 <code>{receipt.learningRoot}</code></p>
    </details>
  </section>;
}

function ReviewDetail({ task, dataset, state, mutate, busy, close }: {
  task: Task; dataset: string; state: ReviewState; mutate: Mutate; busy: boolean; close: () => void;
}) {
  const [detail, setDetail] = useState<Detail>();
  const [error, setError] = useState("");
  const [verdict, setVerdict] = useState("pass");
  const params = new URLSearchParams({ dataset, id: String(task.id) });
  const assigned = task.status === "assigned" && task.reviewer === state.actor.name && task.current;
  useEffect(() => {
    const controller = new AbortController();
    void request<Detail>(`detail?${new URLSearchParams({ dataset, id: String(task.id) })}`, undefined, controller.signal)
      .then(setDetail)
      .catch(err => { if (!controller.signal.aborted) setError(err.message); });
    return () => controller.abort();
  }, [dataset, task.id, task.status]);
  useEffect(() => {
    if (!task.mine || !assigned) return;
    const timer = window.setInterval(() => {
      if (document.visibilityState === "visible") {
        void request("action", { dataset, action: "claim", task: task.id }).catch(() => undefined);
      }
    }, 25000);
    return () => clearInterval(timer);
  }, [task.id, task.mine, assigned, dataset]);
  return <Panel title={`回合 ${episodeLabel(task.episode)} · v${task.version}`}>
    <div className="qc-ops-body qc-shared-detail">
      <div className="qc-ops-toolbar qc-ops-fields">
        <strong>{taskStatus(task)}{task.mine ? " · 由本标签持锁" : ""}</strong>
        {task.reviewer && <span>审核员 {task.reviewer}</span>}
        {task.expires && <span>锁到期 {shortDate(new Date(task.expires * 1000).toISOString())}</span>}
        <button type="button" className="qc-button" onClick={close}>返回任务列表</button>
      </div>
      {error && <p className="qc-alert" role="alert">{error}</p>}
      {!detail && !error && <p role="status">正在读取回合证据…</p>}
      {detail && <>
        {!detail.current && <p role="status">当前目录中没有这个回合版本，历史仍可查看。</p>}
        {detail.current && <div className={state.learning.status === "current" ? "qc-frame-review" : "qc-shared-evidence"}>
          {state.learning.status === "current" ? <FrameEvidence dataset={dataset} id={task.id} /> :
            <EvidenceVideos views={detail.views} params={params} />}
          <div>
            <p>结构检查 <strong>{technical[detail.technical] ?? "待核验"}</strong></p>
            <p>录像初审 <strong>{verdicts[detail.initial] ?? "待确认"}</strong></p>
            {detail.frames != null && <p>{detail.frames} 帧</p>}
            {detail.note && <p>{detail.note}</p>}
            {detail.issues.length > 0 && <ul>{detail.issues.map(issue => <li key={issue}>{issue}</li>)}</ul>}
          </div>
        </div>}
        {assigned && !task.mine && <button type="button" className="qc-button qc-primary" disabled={busy || !!task.expires}
          onClick={() => void mutate("claim", { task: task.id }, "已认领回合")}>认领任务</button>}
        {assigned && task.mine && <form className="qc-ops-form" onSubmit={submitForm(data => {
          void mutate("submit", { task: task.id, verdict, reason: data.get("reason"), note: data.get("note") }, "质检结论已保存");
        })}>
          <h3>提交人工结论</h3>
          <label>结论<select aria-label="结论" value={verdict} onChange={event => setVerdict(event.target.value)}>
            {Object.entries(verdicts).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
          </select></label>
          <label>主原因码<select aria-label="主原因码" name="reason" required={verdict === "fail"}>
            <option value="">请选择</option>
            {Object.entries(state.reasons).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
          </select></label>
          <label>审核依据<textarea name="note" rows={3} maxLength={1000} required placeholder="注明视角和原片时间" /></label>
          <div className="qc-inline-actions">
            <Submit disabled={busy}>提交结论</Submit>
            <button type="button" className="qc-button" disabled={busy}
              onClick={() => void mutate("release", { task: task.id }, "已释放审核锁")}>释放审核锁</button>
          </div>
        </form>}
        {task.status === "done" && task.current && (state.actor.role === "manager" || task.reviewer === state.actor.name) &&
          <form className="qc-ops-form" onSubmit={submitForm(data => {
            void mutate("request", { task: task.id, note: data.get("note") }, "复审申请已提交");
          })}>
            <label>复审原因<textarea name="note" required rows={2} maxLength={1000} /></label>
            <Submit disabled={busy || state.requests.some(row => row.episode === task.episode &&
              row.version === task.version && (row.status === "pending" || row.status === "approved"))}>申请复审</Submit>
          </form>}
        <Table columns={["版本", "审核员", "结论", "依据", "时间"]} empty="还没有人工结论"
          rows={detail.history.map(row => ({ key: row.task, cells: [
            `v${row.version}`, row.actor, verdicts[row.verdict], [state.reasons[row.reason], row.note].filter(Boolean).join(" · "), shortDate(row.at),
          ] }))} />
      </>}
    </div>
  </Panel>;
}

function ReviewProgress({ state, dataset, page }: { state: ReviewState; dataset: string; page: SharedPage }) {
  const p = state.progress;
  if (!p) return null;
  const params: Record<string, string> = state.registration ? { dataset, revision: state.registration.revision } : { dataset };
  return <section className="qc-panel qc-ops-toolbar qc-ops-fields" aria-label="当前版本审核进度">
    <strong>当前进度</strong>
    <span>未建任务 {p.unplanned}</span><span>待派发 {p.queued}</span>
    <span>已派发 {p.assigned}</span><span>待审批 {p.approval}</span>
    <span>复审待派发 {p.requeued}</span><span>复审中 {p.rereview}</span><span>已完成 {p.done}</span>
    {p.approval > 0 && page !== "approvals" && <a href={reviewHref("approvals", params)}>处理复审申请</a>}
    {page !== "dispatch" && (p.queued + p.requeued + p.unplanned > 0) &&
      <a href={reviewHref("dispatch", params)}>前往批次派发</a>}
    {page !== "pool" && <a href={reviewHref("pool", params)}>查看当前任务</a>}
  </section>;
}

function Dispatch({ state, mutate, busy, open }: { state: ReviewState; mutate: Mutate; busy: boolean; open: (id: number) => void }) {
  const previous = new Set(state.tasks.filter(task => task.current).map(task => task.previous));
  const pending = new Set(state.requests.filter(row => row.status === "pending").map(row => row.task));
  const [batch, setBatch] = useState(state.batches[0]?.id ?? "");
  const [mode, setMode] = useState("count");
  const [reviewer, setReviewer] = useState("");
  const reviewers = state.people.filter(person => person.enabled && person.role !== "collector");
  const queued = state.tasks.filter(task => task.batch === batch && task.status === "queued" && task.current);
  const assigned = state.tasks.filter(task => task.batch === batch && task.status === "assigned" && task.current);
  return <>
    <Panel title="批次进度">
      <Table columns={["批次", "可审回合", "待派发", "待认领", "审核中", "已完成"]} empty="当前数据集没有带录像定位的回合"
        rows={state.batches.map(row => {
          const tasks = state.tasks.filter(task => task.batch === row.id && task.current && !previous.has(task.id) && !pending.has(task.id));
          return { key: row.id, cells: [row.name, row.episodes, tasks.filter(task => task.status === "queued").length,
            tasks.filter(task => task.status === "assigned" && !task.expires).length, tasks.filter(task => task.expires).length,
            tasks.filter(task => task.status === "done").length] };
        })} />
    </Panel>
    <Panel title="生成与派发">
      <div className="qc-ops-body">
        <label className="qc-ops-field">批次<select aria-label="批次" value={batch} onChange={event => setBatch(event.target.value)}>
          {state.batches.map(row => <option key={row.id} value={row.id}>{row.name}</option>)}
        </select></label>
        <div className="qc-ops-columns">
          <form className="qc-ops-form" onSubmit={submitForm(data => {
            void mutate("plan", { batch, mode, scope: data.get("scope"), amount: Number(data.get("amount")) }, "已生成派发计划");
          })}>
            <label>派发方式<select aria-label="派发方式" value={mode} onChange={event => setMode(event.target.value)}>
              <option value="count">按数量抽检</option><option value="percent">按百分比抽检</option><option value="full">批次全量</option>
            </select></label>
            {mode !== "full" && <label>{mode === "percent" ? "抽检比例（%）" : "抽检数量"}
              <input key={mode} name="amount" type="number" required min={1} max={mode === "percent" ? 100 : 50000} defaultValue={10} />
            </label>}
            <label>范围<select aria-label="范围" name="scope"><option value="all">批次未派发回合</option><option value="pending">仅待确认回合</option></select></label>
            <Submit disabled={busy || !batch}>生成待派发任务</Submit>
          </form>
          <form className="qc-ops-form" onSubmit={submitForm(() => {
            void mutate("assign", { batch, people: reviewer === "*" ? reviewers.map(person => person.name) : [reviewer] }, "任务已派发");
          })}>
            <p>{queued.length} 条任务待派发</p>
            <label>审核员<select aria-label="审核员" value={reviewer} onChange={event => setReviewer(event.target.value)} required>
              <option value="">请选择</option>
              {reviewers.length > 1 && <option value="*">平均分配给启用的审核员</option>}
              {reviewers.map(person => <option key={person.name}>{person.name}</option>)}
            </select></label>
            {!reviewers.length && <p>请在账号管理签发审核员访问密钥。</p>}
            <Submit disabled={busy || !queued.length || !reviewer}>确认派发</Submit>
          </form>
        </div>
      </div>
    </Panel>
    <Panel title="已派发任务">
      <Table columns={["回合", "审核员", "状态", "操作"]} empty="本批次没有已派发任务" rows={assigned.map(task => ({
        key: task.id, cells: [<button type="button" className="qc-ops-link" onClick={() => open(task.id)}>{episodeLabel(task.episode)} · v{task.version}</button>,
          task.reviewer, taskStatus(task), <div className="qc-inline-actions">
            <button type="button" className="qc-button" disabled={busy || !!task.expires} onClick={() =>
              void mutate("recall", { task: task.id }, "任务已撤回")}>撤回</button>
            <button type="button" className="qc-button" disabled={busy || !!task.expires || !reviewer || reviewer === "*" || reviewer === task.reviewer}
              onClick={() => void mutate("transfer", { task: task.id, people: [reviewer] }, "已转派至所选审核员")}>转给所选审核员</button>
          </div>],
      }))} />
    </Panel>
  </>;
}

function Accounts({ state, mutate, busy }: { state: ReviewState; mutate: Mutate; busy: boolean }) {
  const [issued, setIssued] = useState("");
  return <Panel title="Studio 账号">
    <p className="qc-ops-note">采集员负责录制和初审。审核员处理分配给自己的任务。主管管理设备入口、派发、复审、账号与后台服务。</p>
    <div className="qc-ops-body">
      <form className="qc-ops-form" onSubmit={submitForm(data => {
        const name = String(data.get("name")).trim(), role = data.get("role");
        if (state.people.some(person => person.name === name) && !window.confirm(`为 ${name} 更换密钥并使旧密钥失效？`)) return;
        setIssued("");
        void mutate("person", { name, role }, "已签发访问密钥").then(result => setIssued(result?.key ?? ""));
      })}>
        <label>账号名称<input name="name" required maxLength={80} /></label>
        <label>角色<select aria-label="角色" name="role"><option value="reviewer">审核员</option><option value="collector">采集员</option><option value="manager">主管</option></select></label>
        <Submit disabled={busy}>签发访问密钥</Submit>
      </form>
      {issued && <label className="qc-ops-field">访问密钥（仅显示本次）<input value={issued} readOnly onFocus={event => event.target.select()} /></label>}
    </div>
    <Table columns={["账号", "角色", "状态", "操作"]} empty="尚无审核账号"
      rows={state.people.map(person => ({ key: person.name, cells: [
        person.name, roleLabels[person.role], person.enabled ? "启用" : "停用",
        <button type="button" className="qc-button" disabled={busy || !person.enabled || state.actor.name === person.name}
          onClick={() => void mutate("disable", { name: person.name }, "已停用账号")}>停用</button>,
      ] }))} />
  </Panel>;
}

function SnapshotPanel({ snapshot, dataset, state, open }: {
  snapshot: ReviewSnapshot; dataset: string; state: ReviewState; open: (id?: number) => void;
}) {
  const [reason, setReason] = useState("all");
  const [query, setQuery] = useState("");
  const reasons = snapshotReasonBadges(snapshot);
  const rows = filterSnapshotEpisodes(snapshot.episodes, reason, query);
  const frames = new Set(state.frameEpisodes.map(row => row.episode));
  const stale = Boolean(state.registration?.revision && snapshot.catalog_revision &&
    state.registration.revision !== snapshot.catalog_revision);
  const mismatch = snapshot.counts.candidates !== state.candidates;
  return <Panel title="批次审核快照">
    <div className="qc-ops-body qc-ops-form">
      <p>
        数据版本 <code>{snapshot.catalog_revision ?? "未登记"}</code> · 更新于 {shortDate(snapshot.generated_at)}
        {snapshot.source_batches.length ? ` · 源批次 ${snapshot.source_batches.join("、")}` : ""}
        {snapshot.batch_id ? ` · 目录批次 ${snapshot.batch_id}` : ""}
      </p>
      <p>
        <strong>{snapshot.counts.total} 回合</strong> · 候选 {snapshot.counts.candidates} · 排除 {snapshot.counts.excluded}
        {" · "}快照对账 {snapshot.reconciliation.consistent ? "一致" : "不一致"}
      </p>
      {stale && <p className="qc-alert" role="alert">快照目录版本与当前登记版本不同，请刷新后再操作。</p>}
      {mismatch && <p className="qc-alert" role="alert">快照候选数与当前候选数不同：当前 {state.candidates} 条。</p>}
      {reasons.length > 0 && <p>排除原因：{reasons.map(row =>
        <span key={row.reason}>{row.label} {row.count}　</span>)}</p>}
      <details><summary>数据版本、证据与快照摘要</summary>
        <p>Learning 证据：{snapshot.evidence.status ?? "缺失"} · {snapshot.evidence.qualified ? "满足准入" : "不满足准入"}</p>
        <p className="qc-hash">快照 SHA-256 <code>{snapshot.snapshot_sha256}</code></p>
        <p className="qc-hash">Learning 源 SHA-256 <code>{snapshot.evidence.source_sha256 ?? "—"}</code></p>
        <p className="qc-hash">Learning 报告 SHA-256 <code>{snapshot.evidence.report_sha256 ?? "—"}</code></p>
      </details>
    </div>
    <div className="qc-ops-toolbar qc-ops-fields">
      <label>异常筛选<select aria-label="异常筛选" value={reason} onChange={event => setReason(event.target.value)}>
        <option value="all">全部回合（{snapshot.counts.total}）</option>
        <option value="candidate">候选（{snapshot.counts.candidates}）</option>
        {reasons.map(row => <option key={row.reason} value={row.reason}>{row.label}（{row.count}）</option>)}
      </select></label>
      <label>搜索<input type="search" value={query} onChange={event => setQuery(event.target.value)}
        placeholder="回合、源回合或指纹" /></label>
      <span>{rows.length} / {snapshot.counts.total} 回合</span>
    </div>
    <Table columns={["回合", "源回合", "帧数", "视角", "任务 / 版本", "结论", "状态", "排除原因", "操作"]}
      empty="没有匹配的回合"
      rows={rows.map(row => ({ key: row.episode, cells: [
        episodeLabel(row.episode),
        String(row.source_episode),
        row.frames ?? "—",
        row.views.join("、") || "—",
        row.review_task == null ? "—" : `#${row.review_task} · v${row.review_version ?? "—"}`,
        row.verdict ? (verdicts[row.verdict] ?? row.verdict) : "—",
        snapshotStatusLabels[row.status] ?? row.status,
        row.exclusion_reason ? (snapshotExclusionLabels[row.exclusion_reason] ?? row.exclusion_reason) : "候选",
        <div className="qc-inline-actions">
          {row.review_task != null && <button type="button" className="qc-ops-link"
            onClick={() => open(row.review_task ?? undefined)}>查看回合</button>}
          {frames.has(row.episode) && state.registration?.revision &&
            <a href={reviewHref("frames", {
              dataset, revision: state.registration.revision, episode: String(row.episode),
            })}>定位帧</a>}
        </div>,
      ] }))} />
  </Panel>;
}

export function SharedReview({ page, preferredDataset = "", standalone = false, query = new URLSearchParams(window.location.search) }: {
  page: SharedPage; preferredDataset?: string; standalone?: boolean; query?: URLSearchParams;
}) {
  const requested = query.get("dataset");
  const revision = query.get("revision");
  const linkedTask = integrated() && ["mine", "pool", "dispatch"].includes(page) ? query.get("task") : null;
  const needsDataset = linkedTask !== null || (page === "frames" && query.has("episode"));
  const stateDataset = useRef("");
  const [dataset, setDataset] = useState(() => requested ?? (sessionStorage.getItem("studio-shared-dataset") || preferredDataset));
  const [state, setState] = useState<ReviewState>();
  const [snapshot, setSnapshot] = useState<ReviewSnapshot>();
  const [snapshotError, setSnapshotError] = useState("");
  const [status, setStatus] = useState<"loading" | "ready" | "login" | "error">("loading");
  const [notice, setNotice] = useState("");
  const [loadError, setLoadError] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [selected, setSelected] = useState<number>();
  const [filter, setFilter] = useState("open");
  const loadedRef = useRef(false);
  const seqRef = useRef(0);
  useEffect(() => { loadedRef.current = false; }, [dataset, requested, page]);
  const refresh = useCallback(async (signal?: AbortSignal) => {
    const seq = ++seqRef.current;
    try {
      if (needsDataset && !requested) {
        setStatus("error");
        setLoadError("此链接缺少数据集，请从数据总库重新进入。");
        return;
      }
      const value = await request<ReviewState>(`state?${new URLSearchParams({ dataset })}`, undefined, signal);
      if (signal?.aborted || seq !== seqRef.current) return;
      const episodeDatasets = value.datasets.filter(row => row.kind !== "images");
      const present = episodeDatasets.some(row => row.id === dataset);
      if (!present && (requested !== null || stateDataset.current === dataset && dataset !== "") && page !== "catalog") {
        setState(undefined);
        setStatus("error");
        setLoadError("指定数据集未入库或已变更，请返回数据总库重新选择。");
        return;
      }
      if (revision && revision !== value.registration?.revision) {
        setState(undefined);
        setStatus("error");
        setLoadError("登记版本已变化，请返回采集批次核对最新索引。");
        return;
      }
      if (episodeDatasets.length && !present && page !== "catalog") {
        const next = value.actor.role === "reviewer"
          ? episodeDatasets.find(row => row.assigned > 0)
          : episodeDatasets.find(row => row.id === preferredDataset);
        setDataset(next?.id ?? episodeDatasets[0].id);
        return;
      }
      if (present && page !== "catalog") {
        stateDataset.current = dataset;
        sessionStorage.setItem("studio-shared-dataset", dataset);
      }
      setLoadError("");
      setState(value);
      setStatus("ready");
      loadedRef.current = true;
    } catch (err) {
      if (signal?.aborted || seq !== seqRef.current) return;
      if (err instanceof HttpError && err.status === 401) {
        setState(undefined);
        setStatus("login");
        if (integrated()) window.dispatchEvent(new CustomEvent("studio:auth-required"));
        return;
      }
      if (loadedRef.current) {
        // Keep the last good view during a transient poll failure.
        setLoadError(err instanceof Error ? err.message : "无法连接质检服务");
        return;
      }
      setStatus("error");
      setLoadError(err instanceof Error ? err.message : "无法连接质检服务");
    }
  }, [dataset, preferredDataset, requested, page, revision, needsDataset]);
  useEffect(() => {
    const controller = new AbortController();
    void refresh(controller.signal);
    const timer = window.setInterval(() => { if (document.visibilityState === "visible") void refresh(controller.signal); }, 8000);
    return () => { controller.abort(); clearInterval(timer); };
  }, [refresh]);
  useEffect(() => { setSelected(undefined); }, [page]);
  useEffect(() => { setSnapshot(undefined); setSnapshotError(""); }, [dataset, page]);
  useEffect(() => {
    if (status !== "ready" || !state || state.actor.role !== "manager" || !dataset ||
        !["pool", "exports", "training", "dispatch"].includes(page)) {
      return;
    }
    const controller = new AbortController();
    void request<ReviewSnapshot>(`snapshot?${new URLSearchParams({ dataset })}`, undefined, controller.signal)
      .then(value => {
        if (!controller.signal.aborted) { setSnapshot(value); setSnapshotError(""); }
      })
      .catch(err => {
        if (!controller.signal.aborted) {
          setSnapshotError(err instanceof Error ? err.message : "无法读取批次快照");
        }
      });
    return () => controller.abort();
  }, [status, state, dataset, page]);
  async function mutate(action: string, fields: Record<string, unknown> = {}, message = "操作已保存") {
    setBusy(true); setError(""); setNotice("");
    try {
      const result = await request<ActionResult>("action", {
        action, dataset, registrationRevision: state?.registration?.revision, ...fields,
      });
      await refresh();
      setNotice(result.count == null ? message : `${message} · ${result.count} 条`);
      if (result.manifest) {
        const link = document.createElement("a");
        link.href = `${api}download?id=${result.manifest}`;
        link.download = "";
        link.click();
      }
      return result;
    } catch (err) {
      setError(err instanceof Error ? err.message : "请求失败");
      await refresh();
      return undefined;
    } finally { setBusy(false); }
  }
  async function session(action: "login" | "logout", fields: Record<string, unknown>) {
    setBusy(true); setError(""); setNotice("");
    try { await request(action, fields); setSelected(undefined); await refresh(); }
    catch (err) { setError(err instanceof Error ? err.message : "登录失败"); }
    finally { setBusy(false); }
  }
  const currentDataset = state?.datasets.find(item => item.id === dataset);
  function openTask(id?: number) {
    if (!integrated()) return setSelected(id);
    const version = state?.registration?.revision;
    window.location.assign(reviewHref(page, {
      dataset, ...(version ? { revision: version } : {}), ...(id !== undefined ? { task: String(id) } : {}),
    }));
  }
  const chosen = state && state.tasks.find(task =>
    (linkedTask === null ? task.id === selected : String(task.id) === linkedTask) &&
    (page !== "mine" || task.reviewer === state.actor.name));
  const manager = state?.actor.role === "manager";
  const managerOnly = page === "dispatch" || page === "accounts" || page === "training" || page === "exports" || page === "history" || page === "frames";
  return <div className="qc-shared-workflow">
    {error && <p className="qc-alert" role="alert">{error}</p>}
    {notice && <p className="qc-ops-note" role="status">{notice}</p>}
    {status === "loading" && <p role="status">正在连接 Studio 质检服务…</p>}
    {status === "error" && <Panel title="无法加载质检数据">
      <p className="qc-alert" role="alert">{loadError}</p>
      <div className="qc-ops-body"><button type="button" className="qc-button" onClick={() => { setError(""); void refresh(); }}>重新连接</button>
        {integrated() && <a href={reviewHref("batches")}>返回采集批次</a>}
        {standalone && <a href={reviewHref("catalog")}>返回数据总库</a>}</div>
    </Panel>}
    {status === "login" && !integrated() && <Panel title="登录 Studio 质检">
      <form className="qc-ops-body qc-ops-form qc-shared-access" onSubmit={submitForm(data => void session("login", { key: data.get("key") }))}>
        <label>访问密钥<input name="key" type="password" autoComplete="off" required /></label>
        <p>访问密钥由本机 Studio 的质检主管签发。</p>
        <Submit disabled={busy}>登录</Submit>
      </form>
    </Panel>}
    {status === "login" && integrated() && <p role="status">需要重新登录 Studio…</p>}
    {status === "ready" && state && <>
      <div className="qc-panel qc-ops-toolbar qc-ops-fields qc-shared-toolbar">
        {page !== "catalog" && <label>数据集 <select aria-label="数据集" value={dataset} onChange={event => {
          if (integrated()) {
            const next = state.datasets.find(row => row.id === event.target.value);
            window.location.replace(reviewHref(page, { dataset: event.target.value, ...(next?.revision ? {revision:next.revision} : {}) }));
            return;
          }
          setDataset(event.target.value); sessionStorage.setItem("studio-shared-dataset", event.target.value);
          if (standalone) {
            const url = new URL(window.location.href);
            url.searchParams.set("dataset", event.target.value);
            const next = state.datasets.find(row => row.id === event.target.value);
            if (next?.revision) url.searchParams.set("revision", next.revision);
            else url.searchParams.delete("revision");
            window.history.replaceState(null, "", url);
            window.dispatchEvent(new Event("studio-dataset-change"));
          }
          setSelected(undefined); setState(undefined); setStatus("loading"); setNotice(""); setError("");
        }}>
          <option value="" disabled>选择数据集</option>
          {state.datasets.filter(row => row.kind !== "images").map(row => <option key={row.id} value={row.id}>{row.name} · {row.scenario || "归属待确认"}{row.assigned ? ` · ${row.assigned} 条待处理` : ""}</option>)}
        </select></label>}
        <span>{state.actor.name} · {manager ? "质检主管" : "审核员"}</span>
        {!integrated() && state.actor.name !== "Studio 本机管理员" && <button type="button" className="qc-button" disabled={busy}
          onClick={() => void session("logout", {})}>退出质检账号</button>}
        {standalone && state.actor.name === "Studio 本机管理员" && <small>本机管理会话</small>}
      </div>
      {!state.datasets.length && <p>目录暂无可审数据。完成入库后可重新连接。</p>}
      {state.registration?.issues.length && !["accounts", "catalog", "history"].includes(page) ?
        <p className="qc-alert" role="alert">索引检查未通过，已暂停派发与审核。{state.registration.issues.join("、")}</p> :
      managerOnly && !manager ? <Panel title="此页面需要质检主管权限">
        <p className="qc-ops-note">审核员可以在个人看板处理派发任务，并在复审审批查看自己的申请。</p>
      </Panel> : linkedTask !== null && !chosen ? <Panel title="无法打开指定任务">
        <p className="qc-alert" role="alert">该任务不在当前数据集或账号的可见范围内。</p>
        <button type="button" className="qc-button" onClick={() => openTask()}>返回任务列表</button>
      </Panel> : chosen ? <ReviewDetail key={chosen.id} task={chosen} dataset={dataset} state={state} mutate={mutate}
        busy={busy} close={() => openTask()} /> : <>
        {manager && ["pool", "dispatch", "approvals", "frames", "training", "exports"].includes(page) &&
          <ReviewProgress state={state} dataset={dataset} page={page} />}
        {page === "catalog" && <WorkspaceCatalog datasets={state.datasets} gallery={query.get("gallery")} />}
        {page === "frames" && <Frames key={dataset} dataset={dataset} state={state} requested={query.get("episode")} />}
        {page === "dispatch" && <Dispatch key={dataset} state={state} mutate={mutate} busy={busy} open={openTask} />}
        {manager && page === "pool" && snapshotError && !snapshot &&
          <p className="qc-alert" role="alert">批次快照不可用：{snapshotError}</p>}
        {manager && page === "pool" && snapshot &&
          <SnapshotPanel snapshot={snapshot} dataset={dataset} state={state} open={openTask} />}
        {(page === "mine" || page === "pool") && <Panel title={page === "mine" ? "我的审核任务" : "人工质检任务池"}>
          <div className="qc-ops-toolbar qc-ops-fields">
            <label>任务范围<select aria-label="任务范围" value={filter} onChange={event => setFilter(event.target.value)}>
              <option value="open">当前任务</option><option value="done">完成历史</option><option value="all">全部</option>
            </select></label>
            <span>{state.tasks.filter(task => task.current && task.status === "assigned" &&
              (page !== "mine" || task.reviewer === state.actor.name)).length} 条处理中</span>
          </div>
          {manager && standalone && dataset && !state.progress && !state.tasks.length && <p className="qc-ops-note">
            此数据集尚未生成质检任务。<a href={reviewHref("dispatch", { dataset })}>前往批次派发</a>
          </p>}
          <Table columns={["回合", "批次", "审核员", "状态", "人工结论", "操作"]} empty="当前数据集下没有匹配的任务"
            rows={state.tasks.filter(task => (page !== "mine" || task.reviewer === state.actor.name) &&
              (filter === "all" || (filter === "done" ? task.status === "done" : task.status !== "done" && task.current))).map(task => ({
              key: task.id, cells: [`${episodeLabel(task.episode)} · v${task.version}`, task.batch, task.reviewer ?? "—", taskStatus(task),
                task.verdict ? verdicts[task.verdict] : "—",
                <button type="button" className="qc-ops-link" onClick={() => openTask(task.id)}>查看回合</button>],
            }))} />
        </Panel>}
        {page === "approvals" && <Panel title="复审审批">
          <Table columns={["回合", "申请人", "原因", "状态", "审批记录"]} empty="暂无复审申请。完成的任务可在历史中发起复审。"
            rows={state.requests.map(row => ({ key: row.id, cells: [
              `${episodeLabel(row.episode)} · v${row.version}`, row.requester, row.reason,
              { pending: "待审批", approved: "已批准", rejected: "已驳回" }[row.status],
              row.status === "pending" && manager ? <form className="qc-ops-form" onSubmit={submitForm(data => {
                void mutate("decide", { request: row.id, decision: data.get("decision"), note: data.get("note") }, "已处理复审申请");
              })}>
                <label>审批结论<select aria-label="审批结论" name="decision"><option value="approved">批准并重开</option><option value="rejected">驳回</option></select></label>
                <label>审批依据<input name="note" maxLength={1000} required /></label>
                <Submit disabled={busy}>确认审批</Submit>
              </form> : [row.decided_by, row.decision_note, row.next_task && `新任务 #${row.next_task}`].filter(Boolean).join(" · ") || "—",
            ] }))} />
        </Panel>}
        {page === "training" && state.admission && <AdmissionPanel key={state.admission.sourceSha256}
            admission={state.admission} dataset={dataset} mutate={mutate} busy={busy} />}
        {page === "training" && standalone && <Panel title="Learning 核验">
          <div className="qc-ops-body qc-ops-form">
            <LearningReceipt receipt={state.learning} />
            <p><strong>{state.candidates} 条候选</strong> · {state.learning.qualified ? "正式导出可用" : "正式训练导出已拦截"}</p>
            <a className="qc-button" href={reviewHref("exports", { dataset, ...(state.registration ? {revision:state.registration.revision} : {}) })}>进入导出清单</a>
          </div>
        </Panel>}
        {(page === "exports" || page === "training" && !standalone) && <>
          {currentDataset && dataset.startsWith("studio-archive:") && <Panel title="归档场景分类">
            <form className="qc-ops-body qc-ops-form" key={dataset + currentDataset.scenario}
              onSubmit={submitForm(data => void mutate("archive-scenario", {
                scenario: data.get("scenario"), previous: currentDataset.scenario,
              }, "归档场景已保存"))}>
              <label>场景名称<input name="scenario" maxLength={80} defaultValue={currentDataset.scenario}
                placeholder="填写实际采集场景" required /></label>
              <Submit disabled={busy || !state.registration?.revision}>保存场景</Submit>
              <p>场景归类会写入审计记录。结构检查、人工结论和训练准入仍单独核验。</p>
            </form>
          </Panel>}
          <Panel title="清单生成">
            <form className="qc-ops-body qc-ops-form" onSubmit={submitForm(data => {
              const scope = data.get("scope");
              void mutate("export", {
                format: data.get("format"), scope,
                ...(snapshot ? { snapshot: snapshot.snapshot_sha256 } : {}),
              }, scope === "training" ? "正式训练清单已生成" : "候选清单已生成");
            })}>
              <p><strong>{state.candidates} 条可导出候选</strong> · {state.learning.qualified ? "当前版本可进行正式训练导出" : "正式训练导出已拦截"}</p>
              {snapshot && <p>导出将绑定批次快照 <code>{snapshot.snapshot_sha256.slice(0, 12)}</code>
                · 生成于 {shortDate(snapshot.generated_at)} · 候选 {snapshot.counts.candidates} 条</p>}
              {snapshot && !snapshot.reconciliation.consistent &&
                <p className="qc-alert" role="alert">快照对账不一致，暂时不能导出。</p>}
              {snapshotError && !snapshot &&
                <p className="qc-ops-note">未读取到批次快照（{snapshotError}），导出不会绑定快照版本。</p>}
              <LearningReceipt receipt={state.learning} />
              <label>导出范围<select aria-label="导出范围" name="scope">
                <option value="candidates">训练候选清单</option>
                <option value="training" disabled={!state.learning.qualified}>正式训练清单</option>
              </select></label>
              <p>仅纳入当前版本中人工通过、结构检查通过且无待处理复审的回合。</p>
              <label>清单格式<select aria-label="清单格式" name="format"><option value="json">JSON</option><option value="csv">CSV</option><option value="jsonl">JSONL</option></select></label>
              <Submit disabled={busy || !state.candidates || (!!snapshot && !snapshot.reconciliation.consistent)}>生成并下载候选清单</Submit>
            </form>
          </Panel>
          <Panel title="导出记录（实际生成清单）">
            <Table columns={["清单", "范围", "格式", "回合数", "导出人", "时间", "下载"]} empty="尚未生成候选清单"
              rows={state.manifests.map(row => ({ key: row.id, cells: [`#${row.id}`, row.scope === "training" ? "正式训练" : "候选", row.format.toUpperCase(),
                row.entries, row.actor, shortDate(row.at), <a href={`${api}download?id=${row.id}`} download>下载原清单</a>] }))} />
          </Panel>
        </>}
        {page === "accounts" && <Accounts state={state} mutate={mutate} busy={busy} />}
        {page === "history" && <Panel title="最近 100 条质检操作">
          <Table columns={["时间", "操作者", "操作", "记录"]} empty="暂无质检操作"
            rows={state.audit.map(row => ({ key: row.id, cells: [shortDate(row.at), row.actor, row.action, row.detail] }))} />
        </Panel>}
      </>}
    </>}
  </div>;
}
