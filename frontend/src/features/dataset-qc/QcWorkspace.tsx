import { IntakeEpisodeReview } from "./IntakeEpisodeReview";
import { useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import { Icon, type IconName } from "./Icons";
import {
  effectiveVerdict, episodeLabel, localReviewSchema, localReviewsSchema,
  verdictLabels, videoTime, type Episode, type LocalReview, type QcSnapshot, type Verdict,
} from "./model";
import { DispatchSummary, OperationsPanel, type OpsPage } from "./OperationsPanel";
import { loadOperations, now, reasonCodes, type Operations } from "./operations";
import { SharedReview, sharedPages, type SharedPage } from "./SharedReview";
import { LocalClip } from "./LocalClip";
import { WorkbenchSidebar, workbenchHref } from "../../components/WorkbenchSidebar";
import { WorkspaceBrand } from "./WorkspaceBrand";
import "./workspace.css";
import { httpRequest } from "../../api/http";

type Page = "overview" | "batches" | "episodes" | "records" | OpsPage;
type Filter = "all" | Verdict;
type Camera = keyof Episode["views"];

const navigation: { id: Page; label: string; icon: IconName }[] = [
  { id: "overview", label: "工作台", icon: "home" },
  { id: "database", label: "数据总库", icon: "database" },
  { id: "types", label: "任务类型管理", icon: "collection" },
  { id: "pool", label: "人工质检入口", icon: "video" },
  { id: "history", label: "历史审计", icon: "clock" },
  { id: "training", label: "训练数据集", icon: "layers" },
  { id: "accounts", label: "账号管理", icon: "shield" },
];
const utilityNavigation: typeof navigation = [
  { id: "mine", label: "个人看板", icon: "list" },
  { id: "approvals", label: "复审审批", icon: "check" },
  { id: "issues", label: "问题管理", icon: "alert" },
  { id: "settings", label: "设置", icon: "edit" },
];
const pageTitles: Record<Page, string> = {
  overview: "数据审查工作台", batches: "采集批次", episodes: "回合审核", records: "本机审核记录",
  dispatch: "批次派发", database: "数据总库", types: "任务类型管理", pool: "人工质检入口",
  history: "历史审计", training: "训练数据集", accounts: "账号管理", mine: "个人看板",
  approvals: "复审审批", issues: "问题管理", settings: "设置",
};
const filters: { id: Filter; label: string }[] = [
  { id: "all", label: "全部" }, { id: "pending", label: "待确认" },
  { id: "pass", label: "通过" }, { id: "fail", label: "失败" },
];

const cameraLabels: Record<Camera, string> = {
  top: "俯视相机", front: "正面相机", wrist: "腕部相机", leftWrist: "左腕相机", rightWrist: "右腕相机",
};
const cameraOrder = Object.keys(cameraLabels) as Camera[];
const number = new Intl.NumberFormat("zh-CN");
const reviewDate = new Intl.DateTimeFormat("zh-CN", { dateStyle: "medium", timeStyle: "short" });

function loadReviews(key: string) {
  try {
    return { reviews: localReviewsSchema.parse(JSON.parse(localStorage.getItem(key) ?? "[]")), error: false };
  } catch {
    return { reviews: [], error: true };
  }
}

function Status({ verdict }: { verdict: Verdict }) {
  return <span className={`qc-status is-${verdict}`}><i />{verdictLabels[verdict]}</span>;
}

function Dialog({ label, close, children }: { label: string; close: () => void; children: ReactNode }) {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const target = dialog.current;
    target?.showModal();
    return () => target?.close();
  }, []);
  return (
    <dialog ref={dialog} className="qc-dialog" aria-label={label}
      onCancel={(event) => { event.preventDefault(); close(); }}>
      <div className="qc-dialog-title">
        <h2>{label}</h2>
        <button type="button" className="qc-icon-button" aria-label="关闭弹窗" onClick={close}>
          <Icon name="x" />
        </button>
      </div>
      {children}
    </dialog>
  );
}

function ReviewForm({ episode, previous, reviewer, save, close }: {
  episode: Episode;
  previous?: LocalReview;
  reviewer?: string;
  save: (review: LocalReview) => boolean;
  close: () => void;
}) {
  const [verdict, setVerdict] = useState(previous?.verdict ?? episode.verdict);
  const [error, setError] = useState("");
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const fields = new FormData(event.currentTarget);
    const result = localReviewSchema.safeParse({
      episodeId: episode.id, verdict, reviewer: fields.get("reviewer"),
      note: fields.get("note"), reason: String(fields.get("reason") || "") || undefined, savedAt: new Date().toISOString(),
    });
    if (!result.success || verdict === "fail" && !result.data.reason) {
      setError("请填写审核人和审核依据，失败判定需要选择原因。");
      return;
    }
    if (!save(result.data)) setError("浏览器无法保存记录。请检查本地存储权限后重试。");
  }
  return (
    <Dialog label={`记录审核 ${episodeLabel(episode.id)}`} close={close}>
      <form className="qc-review-form" onSubmit={submit}>
        <fieldset>
          <legend>录像判定</legend>
          <div className="qc-review-choices">
            {(["pass", "pending", "fail"] as const).map((value) => (
              <label key={value}>
                <input type="radio" name="verdict" value={value} checked={verdict === value}
                  onChange={() => setVerdict(value)} />
                <Status verdict={value} />
              </label>
            ))}
          </div>
        </fieldset>
        <label>审核人<input name="reviewer" required maxLength={80} defaultValue={previous?.reviewer ?? reviewer} /></label>
        <label>原因码<select name="reason" required={verdict==="fail"} defaultValue={previous?.reason ?? ""}>
          <option value="">请选择</option>{reasonCodes.map((reason) => <option key={reason}>{reason}</option>)}
        </select></label>
        <label>审核依据<textarea name="note" rows={4} required maxLength={1000} defaultValue={previous?.note}
          placeholder="记录观察到的动作、对应视角和原片时间。" /></label>
        <p className="qc-form-note">记录保存在当前浏览器。正式训练资格由 Learning 核验。</p>
        {error && <p className="qc-alert" role="alert">{error}</p>}
        <div className="qc-dialog-actions">
          <button type="button" className="qc-button" onClick={close}>取消</button>
          <button type="submit" className="qc-button qc-primary">保存审核</button>
        </div>
      </form>
    </Dialog>
  );
}

function EpisodePreview({ video, camera }: {video: string; camera: Camera}) {
  const [failed, setFailed] = useState(false);
  return (
    <div className="qc-episode-preview">
      {failed ? <p className="qc-no-media" role="status">预览短片暂不可用，可打开原片继续审查。</p> :
        <video controls playsInline preload="metadata" src={`./${video}#t=0.001`}
          aria-label={`${cameraLabels[camera]}回合短片`} onError={() => setFailed(true)} />}
      <p className="qc-form-note">{video.startsWith("episode-media/thor-") ? "完整回合 · 审核预览" : "回合末段 · 最长 8 秒"}</p>
    </div>
  );
}

function ServerEpisodeAudit({ dataset, episode, cameras }: { dataset: string; episode: number; cameras: string[] }) {
  const [available, setAvailable] = useState(false);
  const [open, setOpen] = useState(false);
  useEffect(() => {
    if (!/^https?:$/.test(window.location.protocol)) return;
    const controller = new AbortController();
    void httpRequest<{ serverReview?: boolean }>("./api/review-capabilities", { signal: controller.signal })
      .then((result) => { if (!controller.signal.aborted && result?.serverReview === true) setAvailable(true); })
      .catch(() => undefined);
    return () => controller.abort();
  }, []);
  if (!available) return null;
  return <details onToggle={(event) => setOpen(event.currentTarget.open)}>
    <summary>后端审核与训练准入</summary>
    {open && <IntakeEpisodeReview dataset={dataset} id={episode} cameras={cameras} />}
  </details>;
}

function EpisodeDetail({ datasetId, episode, batch, review, onReview, setNotice, playback }: {
  datasetId: string;
  episode?: Episode;
  batch?: { name: string; timeLabel: string };
  review?: LocalReview;
  onReview?: () => void;
  setNotice: (notice: string) => void;
  playback: boolean;
}) {
  const availableCameras = cameraOrder.filter((view) => episode?.views[view]);
  const cameras: Camera[] = availableCameras.some((v) => v !== "top" && v !== "wrist") ? availableCameras : ["top", "wrist"];
  const [camera, setCamera] = useState<Camera>(() =>
    availableCameras.find((view) => episode?.views[view]?.preview) ?? availableCameras[0] ?? "top");
  if (!episode) return <aside id="qc-episode-detail" className="qc-panel qc-detail"><h2>回合详情</h2><p>当前没有回合。</p></aside>;
  const video = episode.views[camera];
  const verdict = review?.verdict ?? episode.verdict;
  async function copyLocation() {
    if (!video) return;
    const location = `${video.path} · ${video.start.toFixed(3)}–${video.end.toFixed(3)} 秒`;
    try {
      await navigator.clipboard.writeText(location);
      setNotice("已复制原片定位。");
    } catch {
      setNotice("浏览器无法访问剪贴板，可选中视频路径和时间手动复制。");
    }
  }
  return (
    <aside id="qc-episode-detail" className="qc-panel qc-detail" aria-label="回合详情">
      <div className="qc-detail-header">
        <div>
          <p className="qc-eyebrow">回合详情</p>
          <h2>{episodeLabel(episode.id)}</h2>
        </div>
        <Status verdict={verdict} />
      </div>
      <dl className="qc-detail-meta">
        <div><dt>采集批次</dt><dd>{batch?.name ?? "—"}</dd></div>
        <div><dt>原采集回合</dt><dd>{episode.sourceId}</dd></div>
        <div><dt>结构检查</dt><dd>{{ pass: "通过", fail: "失败", pending: "待核验" }[episode.technical]}</dd></div>
      </dl>
      <div className="qc-details-note">
        <Icon name={verdict === "pending" ? "alert" : "eye"} size={18} />
        <div><strong>{review ? "本机审核依据" : "录像初审观察"}</strong><p>{review?.note || episode.note || "暂无观察记录。"}</p></div>
      </div>
      <section className="qc-media" aria-label="视频证据">
        <div className="qc-media-title"><Icon name="video" size={17}/><h3>{video?.preview ? "回合短片" : "原片定位"}</h3></div>
        <div className="qc-segmented" aria-label="相机视角">
          {cameras.map((view) => (
            <button type="button" key={view} aria-pressed={camera === view} onClick={() => setCamera(view)}>
              {cameraLabels[view]}
            </button>
          ))}
        </div>
        {video && !video.preview && <p className="qc-no-media">当前视角缺可直接播放的短片。</p>}
        {video?.preview && <EpisodePreview key={video.preview} video={video.preview} camera={camera} />}
        {video ? (
          <details className="qc-original-location" open={!video.preview}>
            <summary>原片定位</summary>
            <div className="qc-video-ref">
            <code title={video.path}>{video.path}</code>
            <div className="qc-timeline" aria-hidden="true" />
            <div className="qc-video-times"><span>{videoTime(video.start)}</span><span>{videoTime(video.end)}</span></div>
            <button type="button" className="qc-copy" onClick={() => void copyLocation()}><Icon name="copy" size={15} />复制视频定位</button>
              {playback && /\.(mp4|webm|mov|m4v)$/i.test(video.path) && <LocalClip key={camera} video={video} />}
            </div>
          </details>
        ) : <p className="qc-no-media">当前快照没有此视角的录像定位。</p>}
      </section>
      {onReview && <button type="button" className="qc-button qc-primary qc-review-button" onClick={onReview}>
        <Icon name="edit" size={17} />记录审核
      </button>}
      {onReview && playback && Object.keys(episode.views).length > 0 && (
        <ServerEpisodeAudit
          dataset={datasetId}
          episode={episode.id}
          cameras={Object.keys(episode.views)}
        />
      )}
    </aside>
  );
}

function Queue({ episodes, totals, batches, filter, setFilter, batchId, setBatchId, query, setQuery,
  selectedId, setSelectedId, pageNumber, setPageNumber, reviews, clear }: {
  episodes: Episode[];
  totals: Record<Filter, number>;
  batches: QcSnapshot["batches"];
  filter: Filter; setFilter: (filter: Filter) => void;
  batchId: string; setBatchId: (batch: string) => void;
  query: string; setQuery: (query: string) => void;
  selectedId?: number; setSelectedId: (id: number) => void;
  pageNumber: number; setPageNumber: (page: number) => void;
  reviews: Map<number, LocalReview>; clear: () => void;
}) {
  const pageSize = 6;
  const pageCount = Math.max(1, Math.ceil(episodes.length / pageSize));
  const page = Math.min(pageNumber, pageCount);
  const visible = episodes.slice((page - 1) * pageSize, page * pageSize);
  return (
    <section className="qc-panel qc-queue" id="qc-queue" aria-label="回合列表">
      <div className="qc-queue-heading">
        <div><h2>回合审核队列</h2><p>按录像判定、批次或回合号查找</p></div>
        <span className="qc-count">{number.format(episodes.length)} 条</span>
      </div>
      <div className="qc-queue-filters">
        <div className="qc-filters" aria-label="筛选录像判定">
          {filters.map(({ id, label }) => (
            <button key={id} type="button" aria-pressed={id === filter} onClick={() => setFilter(id)}>
              {label}<span>{number.format(totals[id])}</span>
            </button>
          ))}
        </div>
        <div className="qc-search-row">
          <label className="qc-search"><Icon name="search" size={16} />
            <input type="search" aria-label="搜索回合号或备注" placeholder="搜索回合号或备注" value={query}
              onChange={(event) => setQuery(event.target.value)} />
          </label>
          <label className="qc-select">
            <select aria-label="筛选采集批次" value={batchId} onChange={(event) => setBatchId(event.target.value)}>
              <option value="">全部批次</option>
              {batches.map((batch) => <option key={batch.id} value={batch.id}>{batch.name}</option>)}
            </select>
            <Icon name="down" size={14} />
          </label>
        </div>
      </div>
      {visible.length ? (
        <table className="qc-table">
          <thead><tr><th scope="col">回合</th><th scope="col">采集批次</th><th scope="col">帧数</th><th scope="col">录像判定</th></tr></thead>
          <tbody>
            {visible.map((episode) => (
              <tr key={episode.id} data-selected={episode.id === selectedId}>
                <th scope="row">
                  <button type="button" className="qc-episode-link" onClick={() => setSelectedId(episode.id)}
                    aria-label={`查看回合 ${episodeLabel(episode.id)}`} aria-pressed={episode.id === selectedId}>
                    {episodeLabel(episode.id)}
                  </button>
                </th>
                <td>{batches.find((batch) => batch.id === episode.batchId)?.name}</td>
                <td className="qc-mono">{number.format(episode.frames)}</td>
                <td><Status verdict={effectiveVerdict(episode, reviews)} /></td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : (
        <div className="qc-empty">
          <Icon name="search" size={24} /><h3>没有匹配的回合</h3>
          <button className="qc-button" type="button" onClick={clear}>清除筛选</button>
        </div>
      )}
      <div className="qc-pagination">
        <span>{visible.length ? `${(page - 1) * pageSize + 1}–${(page - 1) * pageSize + visible.length}` : "0"} / {number.format(episodes.length)} 条</span>
        <div>
          <button type="button" className="qc-icon-button" aria-label="上一页" disabled={page <= 1} onClick={() => setPageNumber(page - 1)}><Icon name="left" size={16} /></button>
          <span className="qc-page-position">{page} / {pageCount}</span>
          <button type="button" className="qc-icon-button" aria-label="下一页" disabled={page >= pageCount} onClick={() => setPageNumber(page + 1)}><Icon name="chevron" size={16} /></button>
        </div>
      </div>
    </section>
  );
}

type WorkspaceProps = {
  snapshot: QcSnapshot;
  homeTo?: string;
  homeHref?: string;
  captureLink?: ReactNode;
  sharedReview?: boolean;
  archive?: boolean;
  initialPage?: "overview" | "episodes" | "database" | "settings" | "training";
  initialEpisode?: number;
  headerExtra?: ReactNode;
  banner?: ReactNode;
};

export function QcWorkspace(props: WorkspaceProps) {
  useEffect(() => {
    const previousTitle = document.title;
    document.title = "数据审查工作台 · JCHENG Studio";
    return () => { document.title = previousTitle; };
  }, []);
  const { dataset } = props.snapshot;
  return <Workspace key={`${dataset.id}:${dataset.revision}:${props.initialPage ?? ""}:${props.initialEpisode ?? ""}`} {...props} />;
}

function Workspace({ snapshot, homeTo, homeHref, captureLink, headerExtra, banner, archive = false, sharedReview = false, initialPage = "overview", initialEpisode }: WorkspaceProps) {
  const { dataset, batches, episodes } = snapshot;
  const storageKey = `studio.qc-preview:${JSON.stringify([dataset.id, dataset.revision])}`;
  const [stored, setStored] = useState(() => loadReviews(storageKey));
  const opsKey = `${storageKey}:operations`;
  const [ops, setOps] = useState(() => loadOperations(opsKey, dataset.taskTitle ?? dataset.title, dataset.title));
  const [page, setPage] = useState<Page>(initialPage);
  const [filter, setFilter] = useState<Filter>("all");
  const [batchId, setBatchId] = useState("");
  const [query, setQuery] = useState("");
  const [pageNumber, setPageNumber] = useState(1);
  const [selectedId, setSelectedId] = useState<number | undefined>(() =>
    initialEpisode ?? episodes.find((episode) => episode.verdict === "pending")?.id ?? episodes[0]?.id);
  const [dialog, setDialog] = useState<"review" | "export" | null>(null);
  const [notice, setNotice] = useState("");

  const reviews = new Map(stored.reviews.map((review) => [review.episodeId, review]));
  const selected = episodes.find((episode) => episode.id === selectedId);
  const totals = { all: episodes.length, pass: 0, pending: 0, fail: 0 };
  const frames = episodes.reduce((total, episode) => total + episode.frames, 0);
  const sorted = [...episodes].sort((left, right) =>
    Number(effectiveVerdict(right, reviews) === "pending") - Number(effectiveVerdict(left, reviews) === "pending") || left.id - right.id);
  for (const episode of episodes) totals[effectiveVerdict(episode, reviews)]++;
  const rate = totals.all ? totals.pass / totals.all * 100 : 0;
  const term = query.trim().toLowerCase();
  const filtered = sorted.filter((episode) => {
    if (batchId && episode.batchId !== batchId) return false;
    if (filter !== "all" && effectiveVerdict(episode, reviews) !== filter) return false;
    if (/^#?\d+$/.test(term)) return episode.id === Number(term.replace("#", ""));
    const batchName = batches.find((batch) => batch.id === episode.batchId)?.name ?? "";
    return !term || `${episodeLabel(episode.id)} ${batchName} ${reviews.get(episode.id)?.note ?? episode.note}`.toLowerCase().includes(term);
  });

  function saveOperations(next: Operations, event: string, detail = "") {
    const current = { ...next, audit: [...next.audit, { event, detail, time: now() }] };
    try {
      localStorage.setItem(opsKey, JSON.stringify(current));
      setOps(current);
      setNotice(detail ? `${event} · ${detail}` : event);
      return true;
    } catch {
      setNotice("浏览器无法保存操作记录。");
      return false;
    }
  }

  function navigate(target: Page) {
    setPage(target);
    window.scrollTo({ top: 0 });
  }

  function clearFilters() {
    setFilter("all"); setBatchId(""); setQuery(""); setPageNumber(1);
  }

  function showPending() {
    setFilter("pending"); setBatchId(""); setQuery(""); setPageNumber(1);
    setSelectedId(sorted.find((episode) => effectiveVerdict(episode, reviews) === "pending")?.id ?? selectedId);
    navigate("episodes");
  }

  function openEpisode(id: number, scroll = true) {
    setSelectedId(id);
    if (scroll && window.matchMedia("(max-width: 1050px)").matches) {
      requestAnimationFrame(() => document.getElementById("qc-episode-detail")?.scrollIntoView({ block: "start" }));
    }
  }

  function saveReview(review: LocalReview) {
    const next = [...stored.reviews, review];
    try {
      localStorage.setItem(storageKey, JSON.stringify(next));
    } catch {
      return false;
    }
    setStored({ reviews: next, error: false });
    if (review.verdict !== "pending") {
      const active = ops.tasks.find((task) => task.episode === review.episodeId && task.status === "active" && task.reviewer === review.reviewer);
      if (active) saveOperations({ ...ops, tasks: ops.tasks.map((task) => task.id === active.id ? {...task, status:"done"} : task) }, "完成审核任务", episodeLabel(review.episodeId));
    }
    setDialog(null);
    setNotice(`回合 ${episodeLabel(review.episodeId)} 的审核已保存。`);
    return true;
  }

  function exportReview(candidateOnly: boolean) {
    const entries = episodes.map((episode) => ({
      episodeId: episode.id, batchId: episode.batchId,
      technical: episode.technical, snapshotVerdict: episode.verdict,
      verdict: effectiveVerdict(episode, reviews),
      localReview: reviews.get(episode.id),
      views: episode.views,
    })).filter((entry) => !candidateOnly || (entry.technical === "pass" && entry.verdict === "pass"));
    const payload = {
      schema: "studio.dataset-qc-export.v1",
      scope: candidateOnly ? "visual-candidates" : "review-inventory",
      dataset, entries, ...(archive ? { localHistory: stored.reviews } : {}),
    };
    const url = URL.createObjectURL(new Blob([JSON.stringify(payload, null, 2) + "\n"], { type: "application/json" }));
    const link = document.createElement("a");
    link.href = url;
    link.download = `dataset-qc-${candidateOnly ? "candidates" : "reviews"}.json`;
    link.click();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    setDialog(null);
    setNotice(`已导出 ${entries.length} 条回合记录。`);
  }

  const managedPage = sharedReview && sharedPages.some(item => item.id === page);
  const opsProps = {
    snapshot, sharedReview, state: ops, save: saveOperations, reviews, navigate,
    openEpisode: (id: number) => { clearFilters(); setQuery(episodeLabel(id)); setSelectedId(id); navigate("episodes"); },
    openBatch: (id: string) => {
      clearFilters(); setBatchId(id); setSelectedId(sorted.find((episode) => episode.batchId === id)?.id); navigate("episodes");
    },
  };

  return (
    <div className={archive ? "qc-workspace qc-workspace-shared" : "qc-workspace"}>
      <a className="qc-skip" href="#qc-main" onClick={(event) => {
        event.preventDefault();
        const content = document.getElementById("qc-main");
        content?.focus();
        content?.scrollIntoView();
      }}>跳到数据审查内容</a>
      {archive ? <WorkbenchSidebar page="batches" href={page => workbenchHref(page, undefined, "thor")} /> :
        <aside className="qc-sidebar">
        <WorkspaceBrand homeTo={homeTo} homeHref={homeHref} />
        <p className="qc-nav-caption">数据工作区</p>
        <nav className="qc-nav" aria-label="数据工作区">
          {navigation.map(({ id, label, icon }) => (
            <button key={id} type="button" aria-current={id === page ? "page" : undefined} onClick={() => navigate(id)}>
              <Icon name={icon} /><span>{label}</span>
              {id === "pool" && totals.pending > 0 && <span className="qc-nav-count">{totals.pending}</span>}
            </button>
          ))}
        </nav>
        <nav className="qc-nav qc-utility-nav" aria-label="管理与设置">
          {utilityNavigation.map(({id,label,icon}) => <button key={id} type="button"
            aria-current={id===page?"page":undefined} onClick={()=>navigate(id)}><Icon name={icon}/><span>{label}</span></button>)}
        </nav>
        <div className="qc-sidebar-footer">
          <div className="qc-sidebar-disk"><Icon name="database" /></div>
          <div><strong>数据源与存储</strong><span>{dataset.sample ? "示例数据" : ops.settings.source}</span></div>
        </div>
      </aside>}

      <div className="qc-content">
        <header className="qc-topbar">
          <div className="qc-breadcrumb">{homeHref ? <a href={homeHref}>Studio</a> : <span>Studio</span>}<Icon name="chevron" size={13}/><span>数据审查工作台</span></div>
          <div className="qc-topbar-actions">
            {headerExtra}
            {archive ? <>
              <span className="qc-local-label">历史初审 · 只读</span>
              <button type="button" className="qc-button" onClick={() => navigate(page === "records" ? "episodes" : "records")}>
                {page === "records" ? "批次回放" : "本机审核记录"}</button>
              <button type="button" className="qc-button" onClick={() => exportReview(false)}>导出初审记录</button>
            </> : <>
            {sharedReview && <a className="qc-button" href="./shared.html?view=frames">帧级诊断</a>}
            {sharedReview && page === "training" && <a className="qc-button" href="./index.html?view=training&mode=offline">查看离线初审候选</a>}
            <span className="qc-local-label"><i />{managedPage ? "共享质检" : dataset.sample ? "示例模式" : "离线快照"}</span>
            <button type="button" className="qc-button qc-top-secondary" onClick={() => navigate("issues")}>问题反馈</button>
            <button type="button" className="qc-button qc-top-secondary" onClick={() => navigate("dispatch")}>派发任务</button>
            <button type="button" className="qc-button" onClick={() => sharedReview ? navigate("training") : setDialog("export")}><Icon name="download" size={17}/>导出清单</button>
            </>}
          </div>
        </header>

        <main className="qc-main" id="qc-main" tabIndex={-1}>
          <div className="qc-page-heading">
            <div><h1>{archive && page === "episodes" ? "批次回放" : pageTitles[page]}</h1><p>{page === "overview" ? "示教数据的采集批次、录像终态与审核记录" : dataset.title}</p></div>
            <div className="qc-review-heading-actions">
              {dataset.dateLabel && <span className="qc-date"><Icon name="clock" size={16}/>{dataset.dateLabel}</span>}
              {captureLink}
            </div>
          </div>

          {banner}
          {stored.error && <div className="qc-alert" role="alert">本机审核记录无法读取。页面已加载数据快照，已有记录可在浏览器存储设置中检查。</div>}

          {page === "overview" && (
            <>
              <section className="qc-hero" aria-label="当前数据集">
                <div className="qc-hero-grid" aria-hidden="true" />
                <div className="qc-hero-content">
                  <div className="qc-hero-label"><Icon name="layers" size={15} />当前数据集</div>
                  <h2>{dataset.title}</h2>
                  <p>{dataset.platform} <i/> {batches.length} 个采集批次 <i/> {dataset.format}</p>
                  <div className="qc-hero-actions">
                    {totals.pending > 0 && <button type="button" className="qc-button qc-hero-button" onClick={showPending}>查看待确认</button>}
                    <button type="button" className="qc-button qc-hero-secondary" onClick={() => navigate("batches")}>浏览批次</button>
                  </div>
                </div>
                <div className="qc-hero-progress">
                  <div className="qc-ring" style={{ background: `conic-gradient(#a9e5bc ${rate}%, #3c5d54 0)` }}>
                    <div><strong>{rate.toFixed(1)}<small>%</small></strong><span>初审通过占比</span></div>
                  </div>
                  <div className="qc-progress-key">
                    <span><i />{totals.pass} 条通过</span>
                    <span><i />{totals.pending} 条待确认</span>
                  </div>
                </div>
              </section>
              <div className="qc-metrics" aria-label="质检统计">
                {([
                  ["采集回合", totals.all, "layers", "neutral", `${number.format(frames)} 帧记录`],
                  ["初审通过", totals.pass, "check", "pass", "录像判定通过"],
                  ["待确认", totals.pending, "clock", "pending", "需补充录像判定"],
                  ["录像失败", totals.fail, "x", "fail", "本批录像初审"],
                ] as const).map(([label, value, icon, tone, sub]) => (
                  <div className="qc-metric" key={label}>
                    <span className={`qc-metric-icon is-${tone}`}><Icon name={icon} size={19}/></span>
                    <div><div className="qc-metric-label">{label}</div><strong>{number.format(value)}</strong><small>{sub}</small></div>
                  </div>
                ))}
              </div>
            </>
          )}

          {page === "overview" && <div className="qc-dispatch-overview">
            <DispatchSummary {...opsProps} />
            <section className="qc-panel qc-ops-panel">
              <div className="qc-ops-heading"><h2>派发工作区</h2></div>
              <div className="qc-ops-body qc-ops-integration">
                <p><strong>{ops.tasks.filter((task) => task.assignedAt && new Date(task.assignedAt).toDateString() === new Date().toDateString()).length}</strong> 条今日派发</p>
                <p>{ops.tasks.filter((task) => task.status === "queued").length} 条待派发任务</p>
                <p>{ops.people.filter((person) => person.active && person.role === "审核员").length} 位可选审核员</p>
                <button type="button" className="qc-button qc-primary" onClick={()=>navigate("dispatch")}>配置派发</button>
              </div>
            </section>
          </div>}

          {(page === "overview" || page === "episodes") && (
            <div className="qc-workbench">
              <Queue episodes={filtered} totals={totals} batches={batches} filter={filter}
                setFilter={(value) => { setFilter(value); setPageNumber(1); }}
                batchId={batchId} setBatchId={(value) => { setBatchId(value); setPageNumber(1); }}
                query={query} setQuery={(value) => { setQuery(value); setPageNumber(1); }}
                selectedId={selectedId} setSelectedId={openEpisode} pageNumber={pageNumber} setPageNumber={setPageNumber}
                reviews={reviews} clear={clearFilters} />
              <EpisodeDetail key={selectedId} datasetId={dataset.id} episode={selected} batch={batches.find((batch) => batch.id === selected?.batchId)}
                review={selected ? reviews.get(selected.id) : undefined} playback={page === "episodes"} onReview={archive ? undefined : () => setDialog("review")} setNotice={setNotice} />
            </div>
          )}

          {page === "batches" && (
            <section className="qc-batch-grid" aria-label="采集批次清单">
              {batches.length ? batches.map((batch) => {
                const members = episodes.filter((episode) => episode.batchId === batch.id);
                const pass = members.filter((episode) => effectiveVerdict(episode, reviews) === "pass").length;
                return (
                  <article className="qc-panel qc-batch" key={batch.id}>
                    <span className="qc-metric-icon is-neutral"><Icon name="collection"/></span>
                    <h2>{batch.name}</h2><span className="qc-form-note">{batch.timeLabel}</span>
                    <p><strong>{members.length}</strong> 条回合 <span>·</span> {pass} 条通过</p>
                    <div className="qc-batch-track"><span style={{ width: `${members.length ? pass / members.length * 100 : 0}%` }}/></div>
                    <button type="button" className="qc-button" onClick={() => {
                      clearFilters(); setBatchId(batch.id);
                      const first = sorted.find((episode) => episode.batchId === batch.id);
                      setSelectedId(first?.id); navigate("episodes");
                    }}>查看该批回合</button>
                  </article>
                );
              }) : <div className="qc-panel qc-empty"><h2>暂无采集批次</h2></div>}
            </section>
          )}

          {page === "records" && (
            <section className="qc-panel qc-history" aria-label="本机审核记录">
              <div className="qc-queue-heading"><div><h2>本机审核记录</h2><p>此列表显示从当前浏览器保存的追加记录。</p></div></div>
              {stored.reviews.length ? [...stored.reviews].reverse().map((review, index) => (
                <article key={`${review.savedAt}-${index}`}>
                  <strong>{episodeLabel(review.episodeId)}</strong><Status verdict={review.verdict} />
                  <div><p>{review.note}</p><small>{review.reviewer} · {reviewDate.format(new Date(review.savedAt))}</small></div>
                </article>
              )) : <div className="qc-empty"><Icon name="clock" size={26}/><h3>还没有本机审核记录</h3>
                <button type="button" className="qc-button" onClick={() => navigate("episodes")}>打开回合审核</button></div>}
            </section>
          )}

          {page === "history" && !managedPage && <button className="qc-button qc-history-jump" onClick={()=>navigate("records")}>查看本机审核记录</button>}
          {page !== "overview" && page !== "episodes" && page !== "batches" && page !== "records" &&
            (managedPage ? <SharedReview page={page as SharedPage} preferredDataset={dataset.id} /> :
              <OperationsPanel key={page} page={page} {...opsProps} />)}

          <div className="qc-boundary">
            <Icon name="shield" size={17} />
            <span>训练资格 {dataset.training === "pending" ? "待核验" : "已核验"}</span>
            <span>录像判定与训练资格分别记录。</span>
          </div>
        </main>
      </div>

      {dialog === "review" && selected && <ReviewForm episode={selected} previous={reviews.get(selected.id)}
        reviewer={ops.tasks.find((task) => task.episode === selected.id && task.status === "active")?.reviewer}
        save={saveReview} close={() => setDialog(null)} />}
      {dialog === "export" && (
        <Dialog label="导出质检清单" close={() => setDialog(null)}>
          <p className="qc-export-desc">选择需要带走的 JSON 清单。清单包含判定和录像定位。</p>
          <div className="qc-export-options">
            <button type="button" onClick={() => exportReview(true)}>
              <Icon name="check" /><span><strong>初审通过候选</strong><small>结构检查和录像判定均通过的回合</small></span><Icon name="download" size={17}/>
            </button>
            <button type="button" onClick={() => exportReview(false)}>
              <Icon name="list" /><span><strong>完整审阅清单</strong><small>所有回合、初审意见和本机判定</small></span><Icon name="download" size={17}/>
            </button>
          </div>
        </Dialog>
      )}
      {notice && <div className="qc-toast" role="status">{notice}
        <button type="button" className="qc-icon-button" aria-label="关闭提示" onClick={() => setNotice("")}><Icon name="x" size={15}/></button>
      </div>}
    </div>
  );
}
