import { Link } from "react-router-dom";
import { useEffect, useState, type FormEvent, type ReactNode } from "react";
import { Icon } from "./Icons";
import { IntakeEpisodeReview } from "./IntakeEpisodeReview";
import ecosystemCatalog from "./ecosystem-catalog.json";
import { downloadJson, downloadText, localId, now, roles, shortDate, taskStatus, type Operations } from "./operations";
import { episodeLabel, effectiveVerdict, verdictLabels, type LocalReview, type QcSnapshot } from "./model";

export type OpsPage = "dispatch" | "database" | "types" | "pool" | "history" | "training" | "accounts" | "mine" | "approvals" | "issues" | "settings";
type Save = (next: Operations, event: string, detail?: string) => boolean;

type SharedProps = {
  snapshot: QcSnapshot;
  sharedReview?: boolean;
  state: Operations;
  save: Save;
  reviews: Map<number, LocalReview>;
  openEpisode: (id: number) => void;
  openBatch: (batch: string) => void;
  navigate: (page: OpsPage | "episodes") => void;
};

function Panel({ title, action, children }: {title: string; action?: ReactNode; children: ReactNode}) {
  return <section className="qc-panel qc-ops-panel">
    <div className="qc-ops-heading"><h2>{title}</h2>{action}</div>{children}
  </section>;
}

function Table({ columns, rows, empty = "暂无记录" }: { columns: string[]; rows: ReactNode[][]; empty?: string }) {
  return <div className="qc-ops-table-wrap" tabIndex={0} role="region" aria-label={`${columns[0]}记录表`}>
    <table className="qc-ops-table">
      <thead><tr>{columns.map((label) => <th scope="col" key={label}>{label}</th>)}</tr></thead>
      <tbody>{rows.length ? rows.map((cells, index) => <tr key={index}>
        {cells.map((cell, col) => <td key={columns[col]}>{cell}</td>)}
      </tr>) : <tr><td colSpan={columns.length} className="qc-ops-empty">{empty}</td></tr>}</tbody>
    </table>
  </div>;
}

function Action({ label, onClick }: {label: string; onClick: () => void}) {
  return <button type="button" className="qc-ops-link" onClick={onClick}>{label}</button>;
}

function Submit({ children, disabled }: {children: string; disabled?: boolean}) {
  return <button type="submit" className="qc-button qc-primary" disabled={disabled}>{children}</button>;
}

function form(event: FormEvent<HTMLFormElement>) {
  event.preventDefault();
  return new FormData(event.currentTarget);
}

function text(data: FormData, field: string) { return String(data.get(field) ?? "").trim(); }

function batchRows({ snapshot, state, reviews }: SharedProps) {
  return snapshot.batches.map((batch) => {
    const episodes = snapshot.episodes.filter((e) => e.batchId === batch.id);
    const tasks = state.tasks.filter((t) => t.batch === batch.id);
    const counts = { queued: 0, assigned: 0, active: 0, done: 0 };
    tasks.forEach((task) => counts[task.status]++);
    const pass = episodes.filter((e) => effectiveVerdict(e, reviews) === "pass");
    const fail = episodes.filter((e) => effectiveVerdict(e, reviews) === "fail");
    const duration = episodes.reduce((n, e) => n + (e.views.top ? e.views.top.end - e.views.top.start : 0), 0);
    const reasons = fail.map((episode) => reviews.get(episode.id)?.reason).filter(Boolean);
    return { batch, episodes, tasks, counts, pass, fail, duration, reason: reasons[0] ?? "—",
      type: state.types.find((item) => item.id === (state.links[batch.id] ?? "default"))?.name ?? "待分类" };
  });
}

export function DispatchSummary(props: SharedProps) {
  const { openBatch, navigate } = props;
  const rows = batchRows(props);
  return <Panel title="批次派发总览" action={<button className="qc-button" onClick={() => navigate("database")}>查看数据总库</button>}>
    <Table columns={["批次", "总量", "派发模式", "待派发", "已派发", "进行中", "已完成", "样本完成", "状态", "失败原因"]}
      rows={rows.map(({ batch, episodes, tasks, counts, reason }) => [
        <Action label={batch.name} onClick={() => openBatch(batch.id)}/>, episodes.length,
        tasks[0] ? (tasks.some((task) => task.mode === "full") ? "全量包含" : "抽检") : "未配置",
        counts.queued, counts.assigned, counts.active, counts.done, `${counts.done} / ${tasks.length}`,
        !tasks.length ? "未派发" : counts.done === tasks.length ? "已完成" : "处理中", reason,
      ])} />
  </Panel>;
}

const batchOptions = (snapshot: QcSnapshot) => snapshot.batches.map((batch) => <option key={batch.id} value={batch.id}>{batch.name}</option>);

function Dispatch({ snapshot, state, save, reviews, navigate }: SharedProps) {
  const [batch, setBatch] = useState(snapshot.batches[0]?.id ?? "");
  const reviewers = state.people.filter((p) => p.active && (p.role === "审核员" || p.role === "质检主管"));
  const queued = state.tasks.filter((t) => t.batch === batch && t.status === "queued");
  function plan(event: FormEvent<HTMLFormElement>) {
    const data = form(event);
    const full = text(data, "mode") === "full";
    const unchecked = text(data, "scope") === "pending";
    const existing = new Set(state.tasks.filter((task) => task.batch === batch && task.status !== "done").map((task) => task.episode));
    const eligible = snapshot.episodes.filter((e) => e.batchId === batch && !existing.has(e.id) &&
      (!unchecked || effectiveVerdict(e, reviews) === "pending")).sort((a,b) => a.id - b.id);
    const count = full ? eligible.length : Math.min(eligible.length, Number(data.get("count")));
    if (!count) { save(state, "未生成任务", "所选范围暂无可派发回合。"); return; }
    const selected = Array.from({length: count}, (_, i) => eligible[Math.floor((i + .5) * eligible.length / count)]);
    const version = state.tasks.reduce((latest, task) => Math.max(latest, task.version), 0) + 1;
    const tasks: Operations["tasks"] = selected.map((episode) => ({
      id: localId(), episode: episode.id, batch, type: state.links[batch] ?? "default",
      mode: full ? "full" : "sample", version, status: "queued", reviewer: "", note: "", created: now(),
    }));
    save({...state, tasks: [...state.tasks, ...tasks]}, "生成派发计划", `${tasks.length} 条 · 批次 ${batch}`);
  }
  function assign(event: FormEvent<HTMLFormElement>) {
    const data = form(event), reviewer = text(data, "reviewer");
    const chosen = reviewers.find((p) => p.name === reviewer);
    if (!queued.length || !chosen && reviewer !== "*") return;
    const assignments = new Map(queued.map((task, i) => [task.id, chosen?.name ?? reviewers[i % reviewers.length].name]));
    save({...state, tasks: state.tasks.map((task) => assignments.has(task.id)
      ? { ...task, status: "assigned", reviewer: assignments.get(task.id)!, assignedAt: now() } : task)}, "确认派发", `${queued.length} 条 · ${chosen?.name ?? "平均派发"}`);
  }
  return <Panel title="派发工作区" action={<button className="qc-button" onClick={() => navigate("pool")}>打开任务池</button>}>
    <div className="qc-ops-body">
      <label className="qc-ops-field">采集批次<select aria-label="采集批次" value={batch} onChange={(e) => setBatch(e.target.value)}>{batchOptions(snapshot)}</select></label>
      <div className="qc-ops-columns">
        <form className="qc-ops-form" onSubmit={plan}>
          <h3>生成待派发任务</h3>
          <label>派发模式<select aria-label="派发模式" name="mode"><option value="sample">抽样派发</option><option value="full">全量派发</option></select></label>
          <label>回合范围<select aria-label="回合范围" name="scope"><option value="pending">仅待确认回合</option><option value="all">批次全部回合</option></select></label>
          <label>抽样数量<input required name="count" type="number" min={1} max={5000} defaultValue={state.settings.sample}/></label>
          <Submit disabled={!batch}>生成待派发任务</Submit>
        </form>
        <form className="qc-ops-form" onSubmit={assign}>
          <h3>批量派发</h3><p>{queued.length} 条任务等待派发</p>
          <label>审核员<select aria-label="审核员" name="reviewer" required disabled={!reviewers.length}><option value="">请选择</option>
            <option value="*">平均派发</option>{reviewers.map((person) => <option key={person.name}>{person.name}</option>)}
          </select></label>
          {!reviewers.length && <Action label="在账号管理添加审核员" onClick={() => navigate("accounts")} />}
          <Submit disabled={!queued.length || !reviewers.length}>确认派发</Submit>
        </form>
      </div>
    </div>
  </Panel>;
}

const catalogScenarios = Object.keys(ecosystemCatalog.scenarios);
const catalogEntries = Object.entries(ecosystemCatalog.scenarios).flatMap(([scenario, tasks]) =>
  tasks.flatMap(({ name, datasets }) => datasets.map((dataset) => ({ scenario, task: name, dataset }))));
const pendingCatalogEntries = ecosystemCatalog.pending.map((dataset) => ({ scenario: "", task: dataset.task, dataset }));
const catalogNumber = new Intl.NumberFormat("zh-CN");

const scenarioNames: Record<string, string> = {
  retail: "零售", mining: "矿区", laboratory: "实验室",
  "实验室（laboratory）": "实验室", lab_tray_placement: "实验室", "实验室放置托盘": "实验室",
};

function reviewScenario(value: string | undefined) {
  if (!value) return "";
  if (catalogScenarios.includes(value)) return value;
  return scenarioNames[value] ?? "";
}

type IntakeGroup = {
  id: string;
  name: string;
  scenario: string;
  task: string;
  source: string;
  episodes: { id: number; frames: number; views: Record<string, {path: string; start: number; end: number}>; tasks: string[] }[];
};
type IntakeCatalog = {
  scannedAt: string;
  error: string | null;
  batches: { source: string; new: number; duplicate: number; held: number }[];
  waiting: { source: string; reason: string }[];
  groups: IntakeGroup[];
};

function useIntakeCatalog() {
  const [state, setState] = useState<IntakeCatalog>();
  useEffect(() => {
    if (!/^https?:$/.test(window.location.protocol)) return;
    const controller = new AbortController();
    const refresh = async () => {
      try {
        const response = await fetch("./catalog.json", { cache: "no-store", signal: controller.signal });
        if (!response.ok || !response.headers.get("content-type")?.includes("application/json")) return;
        const value = await response.json() as IntakeCatalog;
        if (!controller.signal.aborted && Array.isArray(value.groups) && Array.isArray(value.batches) && Array.isArray(value.waiting)) {
          setState(value);
        }
      } catch {
        // The previously loaded catalog is still usable during a temporary outage.
      }
    };
    void refresh();
    const timer = window.setInterval(() => { void refresh(); }, 30_000);
    return () => { controller.abort(); window.clearInterval(timer); };
  }, []);
  return state;
}

type ThorDataset = { id: string; title: string; taskTitle: string; episodeCount: number; format: string };

function useThorCatalog() {
  const [datasets, setDatasets] = useState<ThorDataset[]>([]);
  useEffect(() => {
    const controller = new AbortController();
    const refresh = async () => {
      try {
        const response = await fetch("/_studio-lan/thor-datasets", {
          cache: "no-store", signal: controller.signal,
        });
        if (response.ok && response.headers.get("content-type")?.includes("application/json")) {
          const value: unknown = await response.json();
          if (Array.isArray(value) && !controller.signal.aborted) setDatasets(value);
        }
      } catch {
        // Retain the last successful catalog while the service is unreachable.
      }
    };
    void refresh();
    const timer = window.setInterval(() => void refresh(), 15_000);
    return () => { controller.abort(); window.clearInterval(timer); };
  }, []);
  return datasets;
}

function Database(props: SharedProps) {
  const { snapshot, state, reviews, openEpisode, openBatch, save, navigate } = props;
  const intake = useIntakeCatalog();
  const [intakeNotice, setIntakeNotice] = useState("");
  const [reviewing, setReviewing] = useState<{ dataset: string; episode: number }>();
  async function rescan(source?: string) {
    try {
      const response = await fetch(source ? "./api/retry" : "./api/rescan", {method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({source})});
      setIntakeNotice(response.ok ? "扫描已请求，结果会自动刷新" : "请求失败，稍后重试");
    } catch { setIntakeNotice("扫描服务暂不可用"); }
  }
  const intakeGroups = intake?.groups ?? [];
  const thorDatasets = useThorCatalog();
  const movedTray = intakeGroups.find(group => group.source.endsWith("/piper_20261212_153553"))?.source;
  const showMovedTray = intakeGroups.some((group) => group.source === movedTray);
  const [scenario, setScenario] = useState("");
  const [taskChoice, setTask] = useState<string>();
  const [tab, setTab] = useState("回合资产");
  const [query, setQuery] = useState("");
  const [batch, setBatch] = useState("");
  const [verdict, setVerdict] = useState("");
  const [limit, setLimit] = useState(15);
  const allBatches = batchRows(props).map((row) => ({
    ...row,
    scenario: reviewScenario(row.batch.scenario ?? snapshot.dataset.scenarioId ?? snapshot.dataset.scenario),
  }));
  const unresolvedBatches = allBatches.filter((row) => !row.scenario);
  const sceneBatches = allBatches.filter((row) => row.scenario === scenario);
  const catalogTasks = Object.entries(ecosystemCatalog.scenarios).find(([name]) => name === scenario)?.[1] ?? [];
  const snapshotTasks = [...new Set(sceneBatches.map((row) => row.type))];
  const intakeTasks = intakeGroups.filter((group) => group.scenario === scenario).map((group) => group.task);
  const tasks = [...new Set([...catalogTasks.map((entry) => entry.name), ...snapshotTasks, ...intakeTasks])];
  const task = taskChoice ?? "";
  const entries = [
    ...catalogEntries,
    ...pendingCatalogEntries,
    ...thorDatasets.filter((dataset) => !showMovedTray || dataset.id !== "thor-tray-20261212").map((dataset) => ({
      scenario: "",
      task: dataset.taskTitle,
      dataset: { id: dataset.id, quantity: `${dataset.episodeCount} 条回合`, kind: dataset.format, labels: ["Thor"] },
    })),
    ...intakeGroups.map((group) => ({
      scenario: group.scenario,
      task: group.task,
      dataset: { id: group.id, quantity: `${group.episodes.length} 条回合`, kind: "LeRobot v3.0",
                 labels: [...new Set(group.episodes.flatMap((episode) => episode.tasks))] },
    })),
  ];
  const listed = (showMovedTray && snapshot.dataset.id === "thor-tray-20261212") ||
    entries.some(({ dataset }) => dataset.id === snapshot.dataset.id);
  if (!listed && !snapshot.dataset.sample) {
    entries.push({
      scenario: reviewScenario(snapshot.dataset.scenarioId ?? snapshot.dataset.scenario),
      task: snapshot.dataset.taskTitle ?? snapshot.dataset.title,
      dataset: {
        id: snapshot.dataset.id,
        quantity: `${snapshot.episodes.length} 条回合`,
        kind: snapshot.dataset.format,
        labels: [],
      },
    });
  }
  const visibleEntries = entries.filter((entry) =>
    (!scenario || entry.scenario === scenario) && (!task || entry.task === task));
  function volume(rows: typeof entries) {
    const totals = { episodes: 0, images: 0, playable: 0 };
    for (const { dataset } of new Map(rows.map((row) => [row.dataset.id, row])).values()) {
      const quantity = /^(\d+)\s*(条回合|张图像)$/.exec(dataset.quantity);
      if (quantity?.[2] === "条回合") totals.episodes += Number(quantity[1]);
      if (quantity?.[2] === "张图像") totals.images += Number(quantity[1]);
      totals.playable += dataset.id === snapshot.dataset.id
        ? snapshot.episodes.filter((episode) => Object.values(episode.views).some((view) => view?.preview)).length
        : intakeGroups.find((group) => group.id === dataset.id && group.source === movedTray)?.episodes.length ??
          thorDatasets.find((entry) => entry.id === dataset.id)?.episodeCount ??
          snapshot.reviewMedia?.[dataset.id]?.playableEpisodes ?? 0;
    }
    return totals;
  }
  const totals = volume(entries);
  const filteredTotals = volume(visibleEntries);
  const originalDedup = snapshot.catalogDedup;
  const countIntake = (scene?: string, task?: string) => intakeGroups.reduce((total, group) =>
    total + ((scene === undefined || (group.scenario || "归属待确认") === scene) &&
             (task === undefined || group.task === task) ? group.episodes.length : 0), 0);
  const addIntake = <T extends {registered: number; independent: number}>(counts: T, added: number): T =>
    ({ ...counts, registered: counts.registered + added, independent: counts.independent + added });
  const dedup = originalDedup && {
    totals: addIntake(originalDedup.totals, countIntake()),
    scenarios: originalDedup.scenarios.map((row) => addIntake(row, countIntake(row.scenario))),
    tasks: originalDedup.tasks.map((row) => addIntake(row, countIntake(row.scenario, row.task))),
  };
  const dedupScope = task
    ? dedup?.tasks.find((entry) => entry.scenario === scenario && entry.task === task)
    : dedup?.scenarios.find((entry) => entry.scenario === scenario);
  const batches = sceneBatches.filter((row) => row.type === task);
  const batchIds = new Set(batches.map((row) => row.batch.id));
  function resetData() {
    setBatch("");
    setLimit(15);
  }
  const episodes = snapshot.episodes.filter((e) => batchIds.has(e.batchId) && (!batch || e.batchId === batch) &&
    (!verdict || effectiveVerdict(e, reviews) === verdict) &&
    (!query.trim() || episodeLabel(e.id).includes(query.trim()) || e.note.includes(query.trim())));
  return <>
    <Panel title="全库数据量">
      <div className="qc-ops-toolbar" aria-label="全库数据量统计">
        <span className="qc-info-chip">{catalogNumber.format(new Set(entries.map(({ dataset }) => dataset.id)).size)} 个数据集</span>
        <span>登记回合 <strong>{catalogNumber.format(totals.episodes)}</strong></span>
        {dedup && <>
          <span className="qc-info-chip">已识别独立回合 {catalogNumber.format(dedup.totals.independent)}</span>
          <span>重复登记 <strong>{catalogNumber.format(dedup.totals.duplicates)}</strong></span>
          <span>去重待核实 <strong>{catalogNumber.format(dedup.totals.unresolved)}</strong></span>
        </>}
        <span>登记图像 <strong>{catalogNumber.format(totals.images)}</strong></span>
        <span>可播放回合 <strong>{catalogNumber.format(totals.playable)}</strong></span>
      </div>
      <p className="qc-ops-note">{dedup
        ? "独立回合按原始采集索引、数据指纹和合并记录核算。缺少逐回合证据的登记量列为去重待核实。图像按目录登记量统计。"
        : "登记量包含缺录像及归属待确认的数据。累计批次和子集可能重叠，回合数按目录登记量相加。"}</p>
    </Panel>
    {dedup && <Panel title="各场景与任务数据量">
      <Table columns={["场景", "任务", "登记回合", "独立回合", "重复登记", "去重待核实", "登记图像"]}
        rows={dedup.scenarios.flatMap((scene) => [
          [<strong>{scene.scenario}</strong>, "场景小计", ...[scene.registered, scene.independent, scene.duplicates, scene.unresolved, scene.images].map((n) => catalogNumber.format(n))],
          ...dedup.tasks.filter((entry) => entry.scenario === scene.scenario && entry.task !== scene.scenario).map((entry) => [
            entry.scenario, entry.task, ...[entry.registered, entry.independent, entry.duplicates, entry.unresolved, entry.images].map((n) => catalogNumber.format(n)),
          ]),
        ])} />
    </Panel>}
    {intake && <Panel title="共享目录扫描" action={<button className="qc-button" onClick={() => { void rescan(); }}>重新扫描共享目录</button>}>
      {intakeNotice && <p role="status" className="qc-ops-note">{intakeNotice}</p>}
      <p className="qc-ops-note">{props.sharedReview
        ? <button type="button" className="qc-button" onClick={() => navigate("training")}>打开共享训练候选交付</button>
        : <a className="qc-button" href={`./api/export${task ? `?task=${encodeURIComponent(task)}` : ""}`}>导出{task || "全部任务"}训练准入清单</a>}</p>
      <p className="qc-ops-note">最近扫描 {new Date(intake.scannedAt).toLocaleString("zh-CN")}{intake.error && ` · ${intake.error}`}</p>
      <details className="qc-ops-body">
        <summary>{intake.batches.length} 个批次 · {countIntake()} 条新增 · {intake.batches.reduce((n, b) => n + b.duplicate, 0)} 条重复 · {intake.batches.reduce((n, b) => n + b.held, 0)} 条历史排除 · {intake.waiting.length} 个等待</summary>
        <Table columns={["源批次", "新增", "重复", "历史排除", "状态", "操作"]} rows={[
          ...intake.batches.map((batch) => [batch.source, batch.new, batch.duplicate, batch.held, "已扫描", <Action label="重试该批" onClick={() => { void rescan(batch.source); }} />]),
          ...intake.waiting.map((batch) => [batch.source, "—", "—", "—", batch.reason, <Action label="重试该批" onClick={() => { void rescan(batch.source); }} />]),
        ]} />
      </details>
    </Panel>}
    <Panel title="数据入库与存储" action={<button className="qc-button" onClick={() => navigate("settings")}>查看存储设置</button>}>
      <div className="qc-ops-toolbar">
        <span className="qc-info-chip">{state.settings.source}</span><span>{snapshot.episodes.length} 条已载入</span>
        <button className="qc-button" onClick={() => save(state, "检查本地快照", `已核对 ${snapshot.batches.length} 个批次、${snapshot.episodes.length} 个回合的索引关系。`)}>检查当前快照</button>
      </div>
      <p className="qc-ops-note">扫描状态见「共享目录扫描」。此处检查已载入的快照索引。</p>
    </Panel>
    <Panel title="按场景与任务浏览">
      <div className="qc-ops-toolbar qc-ops-fields">
        <label>场景<select aria-label="场景" value={scenario} onChange={(event) => {
          setScenario(event.target.value); setTask(""); resetData();
        }}><option value="">全部场景</option>{catalogScenarios.map((name) => <option key={name}>{name}</option>)}</select></label>
        <label>任务<select aria-label="任务" value={task} disabled={!scenario} onChange={(event) => {
          setTask(event.target.value); resetData();
        }}><option value="">全部任务</option>{tasks.map((name) => <option key={name}>{name}</option>)}</select></label>
      </div>
    </Panel>
    <Panel title="数据集">
      {(scenario || task) && <p className="qc-ops-note">当前筛选 {visibleEntries.length} 个数据集 · {catalogNumber.format(filteredTotals.episodes)} 条回合 · {catalogNumber.format(filteredTotals.images)} 张图像 · {catalogNumber.format(filteredTotals.playable)} 条可播放{dedupScope && ` · ${catalogNumber.format(dedupScope.independent)} 条独立 · ${catalogNumber.format(dedupScope.unresolved)} 条去重待核实`}</p>}
      <Table columns={["数据集", "场景", "任务", "数据量", "类型", "原始标签", "审查状态"]}
        empty="当前筛选下暂无数据集。"
        rows={visibleEntries.map(({ dataset: item, scenario: itemScenario, task: itemTask }) => {
          const media = snapshot.reviewMedia?.[item.id];
          const thor = thorDatasets.find((dataset) => dataset.id === item.id);
          if (thor && snapshot.dataset.id !== item.id) return [
            thor.title, itemScenario || "待确认", itemTask, item.quantity, item.kind, "Thor",
            <Link className="qc-button" to={`/data-review?batch=${thor.id}`}>打开回合审查</Link>,
          ];
          const imported = intakeGroups.find((group) => group.id === item.id);
          if (imported) return [
            imported.source === movedTray ? "放置托盘 · Thor" : imported.name,
            itemScenario || "待确认", itemTask, item.quantity, item.kind, item.labels.join(" / ") || "—",
            <details>
              <summary>{itemScenario ? "待质检 · 查看原片位置" : "归属待确认 · 查看原片位置"}</summary>
              <p>{imported.source}</p>
              <ul>{imported.episodes.map((episode) => <li key={episode.id}>
                {episodeLabel(episode.id)} · {episode.frames} 帧
                <button className="qc-button" onClick={() => setReviewing({dataset: imported.id, episode:episode.id})}>打开回合审核</button>
                {reviewing?.dataset === imported.id && reviewing.episode === episode.id &&
                  <IntakeEpisodeReview key={episode.id} dataset={imported.id} id={episode.id} cameras={Object.keys(episode.views)} />}
                {imported.source === movedTray && <> <Link className="qc-button"
                  to={`/data-review?batch=thor-tray-20261212&episode=${episode.id}`}
                  aria-label={`审查回合 ${episodeLabel(episode.id)}`}>打开回合审查</Link></>}
                <ul>{Object.entries(episode.views).map(([camera, view]) => <li key={camera}>
                  {camera} · {view.path} · {view.start.toFixed(3)}–{view.end.toFixed(3)} 秒
                </li>)}</ul>
              </li>)}</ul>
            </details>,
          ];
          const active = snapshot.dataset.id === item.id;
          return [
            item.id, itemScenario || "待确认", itemTask, item.quantity, item.kind, item.labels.join(" / ") || "—",
            <div>
              <p>{media?.status ?? (active ? "已载入回合" :
                "intakeNote" in item && typeof item.intakeNote === "string" ? item.intakeNote : "目录记录")}</p>
              {active && snapshot.episodes.length > 0
                ? <Action label="打开回合审查" onClick={() => navigate("episodes")} />
                : media?.page && <a className="qc-button" href={`./${media.page}`}>打开回合审查</a>}
            </div>,
          ];
        })} />
    </Panel>
    {batches.length > 0 && <Panel title="资产明细">
      <p className="qc-ops-note">{scenario}{scenario === snapshot.dataset.scenario && snapshot.dataset.scenarioId ? `（${snapshot.dataset.scenarioId}）` : ""}
        {" / "}{task}{task === (snapshot.dataset.taskTitle ?? snapshot.dataset.title) && snapshot.dataset.taskId ? `（${snapshot.dataset.taskId}）` : ""}
        {" / "}{snapshot.dataset.id}</p>
      <div className="qc-ops-toolbar qc-filters">
        {["回合资产","批次资产","任务资产"].map((label) => <button key={label} aria-pressed={tab===label} onClick={() => setTab(label)}>{label}</button>)}
      </div>
      {tab === "回合资产" && <>
        <div className="qc-ops-toolbar qc-ops-fields">
          <input aria-label="搜索资产" placeholder="搜索回合或备注" value={query} onChange={(e) => {setQuery(e.target.value); setLimit(15);}}/>
          <select aria-label="资产批次" value={batch} onChange={(e) => {setBatch(e.target.value); setLimit(15);}}><option value="">全部批次</option>{batches.map(({batch}) => <option key={batch.id} value={batch.id}>{batch.name}</option>)}</select>
          <select aria-label="资产录像判定" value={verdict} onChange={(e) => {setVerdict(e.target.value); setLimit(15);}}><option value="">全部判定</option><option value="pass">通过</option><option value="pending">待确认</option><option value="fail">失败</option></select>
        </div>
        <Table columns={["回合","任务类型","批次","时长（秒）","帧数","最终状态","判定来源","人工质检","原因码","审核员","更新时间","操作"]}
          rows={episodes.slice(0,limit).map((e) => {
            const local = reviews.get(e.id);
            return [episodeLabel(e.id), batches.find((b) => b.batch.id === e.batchId)?.type, batches.find((b) => b.batch.id === e.batchId)?.batch.name,
              e.views.top ? (e.views.top.end-e.views.top.start).toFixed(1) : "—", e.frames,
              snapshot.dataset.training === "pending" ? "待核验" : "已核验", local ? "本机判定" : "录像快照",
              verdictLabels[effectiveVerdict(e,reviews)], local?.reason ?? "—", local?.reviewer ?? "—", local ? shortDate(local.savedAt) : "—",
              <Action label="审核详情" onClick={() => openEpisode(e.id)}/>];
          })}/>
        <div className="qc-ops-toolbar"><span>显示 {Math.min(limit,episodes.length)} / {episodes.length} 条</span>
          {limit < episodes.length && <button className="qc-button" onClick={() => setLimit(limit+15)}>加载更多</button>}</div>
      </>}
      {tab === "批次资产" && <Table columns={["批次","任务类型","回合数","总时长（秒）","总帧数","录像进度","最终判定","流程状态","操作"]}
        rows={batches.map(({batch, type, episodes, duration, pass, fail, counts}) => [batch.name,type,episodes.length,duration.toFixed(1),
          episodes.reduce((n,e)=>n+e.frames,0),`${pass.length+fail.length} / ${episodes.length}`,"待核验",counts.active ? "审核中" : "查看派发总览",<Action label="查看回合" onClick={()=>openBatch(batch.id)}/>])}/>}
      {tab === "任务资产" && <Table columns={["任务类型","批次数","回合数","初审通过","初审失败","待确认","最终可用","操作"]}
        rows={state.types.filter((type) => type.name === task).map((type) => {
          const matching=batches.filter(b=>b.type===type.name);
          const count=matching.reduce((n,b)=>n+b.episodes.length,0), ok=matching.reduce((n,b)=>n+b.pass.length,0), fail=matching.reduce((n,b)=>n+b.fail.length,0);
          return [type.name,matching.length,count,ok,fail,count-ok-fail,"待准入",<Action label="管理任务类型" onClick={()=>navigate("types")}/>];
        })}/>}
    </Panel>}
    <Panel title="归属待确认">
      <details className="qc-ops-body">
        <summary>{ecosystemCatalog.pending.length} 条目录数据集待确认{unresolvedBatches.length > 0 && ` · ${unresolvedBatches.length} 个本地批次待确认`}</summary>
        <Table columns={["待确认数据集", "原任务名", "数据量", "需确认内容"]}
          rows={[
            ...ecosystemCatalog.pending.map((item) => [item.id, item.task, item.quantity, item.reason]),
            ...unresolvedBatches.map((row) => [
              snapshot.dataset.id, row.type, `${row.episodes.length} 条回合`,
              <Action label={`${row.batch.name} · 查看回合`} onClick={() => openBatch(row.batch.id)} />,
            ]),
          ]} />
      </details>
    </Panel>
  </>;
}

function Types({ snapshot, state, save }: SharedProps) {
  const [editing,setEditing] = useState<string>();
  const item=state.types.find((type)=>type.id===editing);
  return <div className="qc-ops-columns">
    <Panel title="任务类型管理">
      <Table columns={["名称","手臂模式","状态","批次数","操作"]} rows={state.types.map((type)=>[type.name,type.arm,type.enabled?"启用":"停用",
        snapshot.batches.filter((b)=>(state.links[b.id]??"default")===type.id).length,
        <span className="qc-inline-actions"><Action label="编辑" onClick={()=>setEditing(type.id)}/>
          <Action label={type.enabled?"停用":"启用"} onClick={()=>save({...state, types:state.types.map(t=>t.id===type.id?{...t,enabled:!t.enabled}:t)},"修改任务类型状态",type.name)}/></span>])}/>
      <form className="qc-ops-form qc-ops-body" onSubmit={event=>{
        const d=form(event), batch=text(d,"batch"), type=text(d,"type");
        if (batch && type) save({...state,links:{...state.links,[batch]:type}},"绑定采集批次",batch);
      }}>
        <h3>批次归类</h3><label>采集批次<select aria-label="采集批次" name="batch" required>{batchOptions(snapshot)}</select></label>
        <label>任务类型<select aria-label="任务类型" name="type" required>{state.types.filter((type)=>type.enabled).map((type)=><option key={type.id} value={type.id}>{type.name}</option>)}</select></label>
        <Submit>保存归类</Submit>
      </form>
    </Panel>
    <Panel title={item ? "编辑任务类型" : "新增任务类型"}>
      <form key={editing ?? "new"} className="qc-ops-body qc-ops-form" onSubmit={event=>{
        const d=form(event), name=text(d,"name");
        if (!name || state.types.some(type=>type.name===name && type.id!==editing)) return;
        const next={id:item?.id??localId(),name,description:text(d,"description"),arm:text(d,"arm"),enabled:item?.enabled??true};
        if(save({...state,types:item?state.types.map(type=>type.id===item.id?next:type):[...state.types,next]},"保存任务类型",name)) {
          event.currentTarget.reset();setEditing(undefined);
        }
      }}>
        <label>名称<input name="name" required maxLength={60} defaultValue={item?.name}/></label>
        <label>描述<textarea name="description" rows={3} maxLength={600} defaultValue={item?.description}/></label>
        <label>手臂模式<select aria-label="手臂模式" name="arm" defaultValue={item?.arm??"单臂"}><option>单臂</option><option>双臂</option><option>其他</option></select></label>
        <Submit>保存任务类型</Submit>
        {item && <button type="button" className="qc-button" onClick={()=>setEditing(undefined)}>取消编辑</button>}
      </form>
    </Panel>
  </div>;
}

function Pool({ snapshot, state, save, openEpisode, navigate, mine }: SharedProps & {mine:boolean}) {
  const [person,setPerson]=useState("");
  const [filter,setFilter]=useState("");
  const visible=state.tasks.filter(task=>(!person || task.reviewer===person) && (!filter || task.status===filter));
  const start=(task:Operations["tasks"][number])=>{
    const reviewer=task.reviewer || person;
    if (!reviewer || !state.people.some(p=>p.name===reviewer && p.active)) return;
    if (save({...state,tasks:state.tasks.map(t=>t.id===task.id?{...t,reviewer,status:"active"}:t)},"认领回合",episodeLabel(task.episode))) openEpisode(task.episode);
  };
  return <Panel title={mine?"个人质检看板":"人工质检任务池"} action={<button type="button" className="qc-button" onClick={()=>navigate("episodes")}>打开回合审核</button>}>
    <div className="qc-ops-toolbar qc-ops-fields">
      <select aria-label="审核员视角" value={person} onChange={e=>setPerson(e.target.value)}><option value="">全部审核员</option>
        {state.people.filter(p=>p.active).map(p=><option key={p.name}>{p.name}</option>)}</select>
      <select aria-label="任务状态" value={filter} onChange={e=>setFilter(e.target.value)}><option value="">全部状态</option>
        {Object.entries(taskStatus).map(([key,label])=><option key={key} value={key}>{label}</option>)}</select>
      {mine && <span>{visible.filter(t=>t.status==="done").length} / {visible.length} 条已完成</span>}
    </div>
    <Table columns={["任务编号","回合","任务类型","批次","版本","派发模式","审核员","状态","审核锁","创建时间","操作"]} empty="暂无任务。可从派发工作区生成任务，也可直接查看回合。"
      rows={visible.map(task=>[
        task.id.slice(0,8), episodeLabel(task.episode), state.types.find(t=>t.id===task.type)?.name,
        snapshot.batches.find(b=>b.id===task.batch)?.name, `#${task.version}`, task.mode==="full"?"全量":"抽样",
        task.reviewer || "—", taskStatus[task.status], task.status==="active"?"本机认领":"—",shortDate(task.created),
        task.status==="assigned" || task.status==="queued" && person
          ? <Action label="认领并审核" onClick={()=>start(task)}/>
          : <Action label="打开回合" onClick={()=>openEpisode(task.episode)}/>,
      ])}/>
    <p className="qc-ops-note">认领记录保存在当前浏览器。多人锁定待接入 Studio 服务。</p>
  </Panel>;
}

function History(props: SharedProps) {
  const { state, reviews, snapshot, openEpisode, navigate }=props;
  const [batch,setBatch]=useState("");
  const summaries=batchRows(props).filter(r=>!batch || r.batch.id===batch);
  const reasons=new Map<string,number>();
  for (const review of reviews.values()) {
    if (review.verdict==="fail" && review.reason && (!batch || snapshot.episodes.some(e=>e.id===review.episodeId && e.batchId===batch))) reasons.set(review.reason,(reasons.get(review.reason)??0)+1);
  }
  const reviewerNames=Array.from(new Set([...reviews.values()].map(review=>review.reviewer)));
  return <>
    <Panel title="批次质检报告" action={<button className="qc-button" onClick={()=>downloadJson("qc-audit.json",{dataset:snapshot.dataset, events:state.audit, reviews:[...reviews.values()]})}>导出历史记录</button>}>
      <div className="qc-ops-toolbar qc-ops-fields"><select aria-label="审计批次" value={batch} onChange={e=>setBatch(e.target.value)}><option value="">全部批次</option>{batchOptions(snapshot)}</select></div>
      <Table columns={["批次","派发模式","总数","抽检任务","已完成","录像通过率","失败原因","审核人","最近活动"]}
        rows={summaries.map(r=>[r.batch.name,r.tasks[0]?.mode==="full"?"全量":r.tasks.length?"抽检":"—",r.episodes.length,r.tasks.length,r.counts.done,
          `${(r.pass.length/Math.max(1,r.episodes.length)*100).toFixed(1)}%`,r.reason,new Set(r.tasks.map(t=>t.reviewer).filter(Boolean)).size,
          r.tasks.length?shortDate(r.tasks.at(-1)!.created):"—"])}/>
    </Panel>
    <div className="qc-ops-columns">
      <Panel title="失败原因分布"><Table columns={["原因码","次数"]} rows={Array.from(reasons,([key,value])=>[key,value])}/></Panel>
      <Panel title="审核员统计"><Table columns={["审核人","已确认","录像通过"]} rows={reviewerNames.map(name=>{
        const own=[...reviews.values()].filter(r=>r.reviewer===name); return [name,own.length,own.filter(r=>r.verdict==="pass").length];
      })}/></Panel>
    </div>
    <Panel title="审核与操作日志" action={<button className="qc-button" onClick={()=>navigate("approvals")}>复审审批</button>}>
      <Table columns={["时间","操作","记录"]} rows={[...state.audit].reverse().map(event=>[shortDate(event.time),event.event,event.detail])}/>
      <Table columns={["回合","审核人","录像判定","原因码","备注"]} rows={[...reviews.values()].reverse().map(review=>[
        <Action label={episodeLabel(review.episodeId)} onClick={()=>openEpisode(review.episodeId)}/>,review.reviewer,verdictLabels[review.verdict],review.reason??"—",review.note,
      ])}/>
    </Panel>
  </>;
}

function Training(props: SharedProps) {
  const { snapshot, state, save, openBatch }=props;
  const [scope,setScope]=useState("");
  const all=batchRows(props).filter(r=>!scope || r.batch.id===scope);
  const cutoff=state.settings.threshold;
  const candidates=all.flatMap(r=>{
    const reviewed=r.pass.length+r.fail.length;
    if (!reviewed || r.fail.length*100>cutoff*reviewed) return [];
    return r.pass.filter(e=>e.technical==="pass").map(e=>e.id);
  });
  return <>
    <Panel title="训练数据候选">
      <div className="qc-ops-toolbar qc-ops-fields">
        <select aria-label="候选批次" value={scope} onChange={e=>setScope(e.target.value)}><option value="">全部批次</option>{batchOptions(snapshot)}</select>
        <span>{candidates.length} 条候选</span><span>训练准入 {snapshot.dataset.training==="pending"?"待核验":"已核验"}</span>
      </div>
      <Table columns={["批次","总数","抽检任务","已质检","录像失败","失败率","批次判定","可用候选","操作"]} rows={all.map(r=>{
        const reviewed=r.pass.length+r.fail.length, failPct=reviewed?r.fail.length*100/reviewed:0;
        return [r.batch.name,r.episodes.length,r.tasks.length,reviewed,r.fail.length,reviewed?`${failPct.toFixed(1)}%`:"—",
          !reviewed?"待判定":failPct>cutoff?"超失败阈值":"可选已通过回合",
          reviewed && failPct<=cutoff?r.pass.filter(e=>e.technical==="pass").length:0,
          <Action label="查看回合" onClick={()=>openBatch(r.batch.id)}/>];
      })}/>
      <p className="qc-ops-note">本地候选规则只纳入录像判定与结构检查均通过的回合。正式准入仍以 Learning 的检查为准。</p>
    </Panel>
    <Panel title="候选清单与导出记录">
      <form className="qc-ops-toolbar qc-ops-fields" onSubmit={event=>{
        const d=form(event),name=text(d,"name");if (!name || !candidates.length) return;
        const list={id:localId(),name,ids:candidates,time:now()};
        if (save({...state,exports:[...state.exports,list]},"创建候选清单",`${name} · ${candidates.length} 条`)) event.currentTarget.reset();
      }}>
        <input aria-label="清单名称" name="name" required maxLength={80} placeholder="候选清单名称"/>
        <Submit disabled={!candidates.length}>创建候选清单</Submit>
      </form>
      <Table columns={["清单名称","格式","回合数量","创建时间","操作"]} rows={[...state.exports].reverse().map(list=>[
        list.name,"JSON / CSV",list.ids.length,shortDate(list.time),
        <span className="qc-inline-actions">
          <Action label="下载清单" onClick={()=>{downloadJson("qc-candidate-list.json",{dataset:snapshot.dataset,scope:"visual-candidates",...list});save(state,"导出候选清单",list.name);}}/>
          <Action label="导出 CSV" onClick={()=>{
            const rows = list.ids.map((episodeId)=>`${episodeId},visual_candidate`);
            downloadText("qc-candidate-list.csv", "episode_id,scope\n" + rows.join("\n") + "\n", "text/csv;charset=utf-8");
            save(state,"导出 CSV 清单",list.name);
          }}/>
        </span>,
      ])}/>
    </Panel>
  </>;
}

function Accounts({state,save}:SharedProps) {
  return <div className="qc-ops-columns">
    <Panel title="本机人员名录">
      <Table columns={["审核人","角色","状态","操作"]} rows={state.people.map(person=>[
        person.name,person.role,person.active?"启用":"停用",
        <Action label={person.active?"停用":"启用"} onClick={()=>save({...state,people:state.people.map(p=>p.name===person.name?{...p,active:!p.active}:p)},"更新审核人员",person.name)}/>,
      ])}/>
      <p className="qc-ops-note">本地人员名录用于演示派发。登录、密码和服务端权限由 Studio 提供。</p>
    </Panel>
    <Panel title="添加审核人员">
      <form className="qc-ops-body qc-ops-form" onSubmit={event=>{
        const d=form(event),name=text(d,"name"),role=roles.find(r=>r===text(d,"role"));
        if (name && role && !state.people.some(p=>p.name===name) && save({...state,people:[...state.people,{name,role,active:true}]},"添加审核人员",name)) event.currentTarget.reset();
      }}>
        <label>账号或审核人标识<input name="name" required maxLength={80}/></label>
        <label>角色<select aria-label="角色" name="role" defaultValue="审核员">{roles.map(role=><option key={role}>{role}</option>)}</select></label>
        <Submit>添加审核人员</Submit>
      </form>
    </Panel>
  </div>;
}

function Approvals({snapshot,state,save,openEpisode}:SharedProps) {
  return <div className="qc-ops-columns">
    <Panel title="复审审批">
      <Table columns={["申请人","回合","申请原因","状态","申请时间","操作"]} rows={state.requests.map(request=>[
        request.requester,<Action label={episodeLabel(request.episode)} onClick={()=>openEpisode(request.episode)}/>,request.note,request.status,shortDate(request.time),
        request.status==="待审批" ? <span className="qc-inline-actions">{(["已同意","已驳回"] as const).map(status=><Action key={status} label={status==="已同意"?"同意":"驳回"} onClick={()=>{
          const episode=snapshot.episodes.find(e=>e.id===request.episode);
          const existing=state.tasks.some(t=>t.episode===request.episode && t.status!=="done");
          const next:Operations["tasks"]=status==="已同意" && episode && !existing?[...state.tasks,{
            id:localId(),episode:episode.id,batch:episode.batchId,type:state.links[episode.batchId]??"default",mode:"sample",
            version:state.tasks.reduce((n,t)=>Math.max(n,t.version),0)+1,status:"queued",reviewer:"",note:"复审申请",created:now(),
          }]:state.tasks;
          save({...state,tasks:next,requests:state.requests.map(r=>r.id===request.id?{...r,status}:r)},"处理复审申请",`${episodeLabel(request.episode)} · ${status}`);
        }}/>)}</span>:"—",
      ])}/>
    </Panel>
    <Panel title="申请重新质检">
      <form className="qc-ops-body qc-ops-form" onSubmit={event=>{
        const d=form(event),episode=Number(d.get("episode")),requester=text(d,"requester"),note=text(d,"note");
        if (snapshot.episodes.some(e=>e.id===episode) && requester && note && !state.requests.some(r=>r.episode===episode&&r.status==="待审批")
            && save({...state,requests:[...state.requests,{id:localId(),episode,requester,note,status:"待审批",time:now()}]},"提交复审申请",episodeLabel(episode))) event.currentTarget.reset();
      }}>
        <label>回合<select aria-label="回合" name="episode" required>{snapshot.episodes.map(e=><option key={e.id} value={e.id}>{episodeLabel(e.id)}</option>)}</select></label>
        <label>申请人<input name="requester" required maxLength={80}/></label>
        <label>申请原因<textarea name="note" required rows={3} maxLength={600}/></label>
        <Submit disabled={!snapshot.episodes.length}>提交申请</Submit>
      </form>
    </Panel>
  </div>;
}

function Issues({state,save}:SharedProps) {
  return <div className="qc-ops-columns">
    <Panel title="问题列表">
      <Table columns={["问题","描述","时间","状态","操作"]} rows={[...state.issues].reverse().map(issue=>[
        issue.title,issue.note,shortDate(issue.time),issue.status,
        <Action label={issue.status==="待处理"?"标记已处理":"重新打开"} onClick={()=>save({...state,issues:state.issues.map(t=>t.id===issue.id?{...t,status:t.status==="待处理"?"已处理":"待处理"}:t)},"更新问题状态",issue.title)}/>,
      ])}/>
    </Panel>
    <Panel title="记录问题">
      <form className="qc-ops-body qc-ops-form" onSubmit={event=>{
        const d=form(event),title=text(d,"title"),note=text(d,"note");
        if (title&&note&&save({...state,issues:[...state.issues,{id:localId(),title,note,status:"待处理",time:now()}]},"记录问题",title)) event.currentTarget.reset();
      }}>
        <label>标题<input name="title" required maxLength={100}/></label>
        <label>描述<textarea name="note" required rows={4} maxLength={1000}/></label>
        <Submit>保存到本机</Submit>
      </form>
    </Panel>
  </div>;
}

type DataConnections = {
  scanner: {sourceHost?: string; sourceRoot?: string; active: boolean; scannedAt: string | null; batches: number; waiting: number; error: string | null};
  learning: {available: boolean; job?: {state: string}; evidence: {
    dataset: string; checkedAt: string;
    summary: {result: string; checks: number; warnings: number; errors: number; skipped: number};
    findings: {id: string; status: string; message: string}[];
  } | null};
  media: {preview: boolean};
  minio: {state:"unconfigured" | "connected" | "error" | "pending_credentials"; endpoint?:string; bucket?:string; objects?:number; datasetManifests?:number; truncated?:boolean; message?:string};
};

function DataConnectionsPanel({snapshot}: {snapshot: QcSnapshot}) {
  const [data, setData] = useState<DataConnections>();
  const [notice, setNotice] = useState("");
  const [failed, setFailed] = useState(false);
  const dataset = snapshot.dataset.id;
  const url = `./api/data-connections?dataset=${encodeURIComponent(dataset)}`;
  useEffect(() => {
    if (!/^https?:$/.test(window.location.protocol)) return;
    const controller = new AbortController();
    async function refresh() {
      try {
        const response = await fetch(url, {cache:"no-store", signal:controller.signal});
        if (!response.ok || !response.headers.get("content-type")?.includes("application/json")) throw new Error();
        const result: DataConnections = await response.json();
        if (!controller.signal.aborted) {
          setData(result);
          setFailed(false);
        }
      } catch {
        if (!controller.signal.aborted) setFailed(true);
      }
    }
    void refresh();
    const timer = window.setInterval(() => { void refresh(); }, 5000);
    return () => { controller.abort(); window.clearInterval(timer); };
  }, [url]);

  async function recheck() {
    try {
      const response = await fetch("./api/learning-check", {
        method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify({dataset}),
      });
      setNotice(response.ok ? "核验已排队，完成后会更新报告时间。" : "无法启动核验，可能已有一项正在运行。");
    } catch { setNotice("无法连接核验服务。"); }
  }

  const scanner = data?.scanner;
  const evidence = data?.learning.evidence;
  const learningJob = data?.learning.job;
  const current = evidence?.summary;
  const previews = snapshot.episodes.filter((episode) => Object.values(episode.views).some((view) => view?.preview)).length;
  const resultLabel: Record<string,string> = {pass:"通过", fail:"失败", degraded:"有警告", inconclusive:"待核验"};
  return <Panel title="数据接入与指标">
    <div className="qc-ops-body qc-ops-integration">
      {!scanner?.sourceHost && <p><Icon name="database"/> 数据来源 · {snapshot.dataset.sample ? "示例数据" : dataset}</p>}
      {scanner?.sourceHost && <p>审核总库 · {scanner.sourceHost} · {scanner.sourceRoot}</p>}
      <p>共享源自动扫描 · {scanner?.active ? `运行中 · 已登记 ${scanner.batches} 批 · ${scanner.waiting} 批等待` : scanner ? "扫描异常或超时" : "等待服务状态"}</p>
      {scanner?.scannedAt && <p>最近扫描 · {new Date(scanner.scannedAt).toLocaleString("zh-CN")}</p>}
      {scanner?.error && <p role="alert">{scanner.error}</p>}
      {failed && <p role="status">工作台暂时无法读取服务状态。</p>}
      <p>MinIO · {data?.minio.state === "connected"
        ? `${data.minio.bucket} · ${data.minio.objects}${data.minio.truncated ? "+" : ""} 个对象 · ${data.minio.datasetManifests} 个 LeRobot 清单`
        : data?.minio.state === "pending_credentials" ? `${data.minio.endpoint} · 候选桶 ${data.minio.bucket} · 等待只读凭据`
        : data?.minio.state === "error" ? data.minio.message : data ? "等待配置服务地址与桶" : "等待服务状态"}</p>
      <p>Learning 结构核验 · {current ? resultLabel[current.result] ?? current.result :
        data?.learning.available ? "等待首份核验报告" : data ? "当前数据集待登记 Learning 原生路径" : "等待服务状态"}</p>
      {evidence && current && <>
        <p>{current.checks} 项检查 · {current.errors} 项错误 · {current.warnings} 项警告 · {current.skipped} 项跳过</p>
        <p>报告 · {evidence.dataset} · {new Date(evidence.checkedAt).toLocaleString("zh-CN")}</p>
        {evidence.findings.length > 0 && <details><summary>查看异常和跳过项</summary>
          <ul>{evidence.findings.map((item) => <li key={item.id}>{item.id} · {item.status} · {item.message}</li>)}</ul>
        </details>}
      </>}
      {learningJob?.state === "running" && <p role="status">Learning 正在核验当前数据集。</p>}
      {learningJob?.state === "error" && <p role="alert">最近一次 Learning 核验未生成报告，可重新运行。</p>}
      {data?.learning.available && <Action label="重新运行 Learning 核验" onClick={() => { void recheck(); }} />}
      {notice && <p role="status">{notice}</p>}
      <p>回合媒体 · 当前数据集 {previews} 条自带短片{data?.media.preview && " · 新回合支持按需生成多视角短片"}</p>
    </div>
  </Panel>;
}

function Settings({snapshot,state,save}:SharedProps) {
  return <div className="qc-ops-columns">
    <Panel title="通用设置">
      <form className="qc-ops-body qc-ops-form" onSubmit={event=>{
        const d=form(event),source=text(d,"source"),sample=Number(d.get("sample")),threshold=Number(d.get("threshold"));
        if (source && Number.isInteger(sample) && sample>0 && threshold>=0 && threshold<=100)
          save({...state,settings:{source,sample,threshold}},"保存工作台设置");
      }}>
        <label>存储显示名称<input name="source" required maxLength={80} defaultValue={state.settings.source}/></label>
        <label>默认抽样数量<input name="sample" type="number" required min={1} max={5000} defaultValue={state.settings.sample}/></label>
        <label>批次失败阈值（%）<input name="threshold" type="number" required min={0} max={100} step={0.1} defaultValue={state.settings.threshold}/></label>
        <Submit>保存设置</Submit>
      </form>
    </Panel>
    <DataConnectionsPanel snapshot={snapshot} />
  </div>;
}

export function OperationsPanel({page,...props}:SharedProps & {page:OpsPage}) {
  switch(page) {
    case "dispatch": return <><DispatchSummary {...props}/><Dispatch {...props}/></>;
    case "database": return <Database {...props}/>;
    case "types": return <Types {...props}/>;
    case "pool": return <Pool {...props} mine={false}/>;
    case "mine": return <Pool {...props} mine={true}/>;
    case "history": return <History {...props}/>;
    case "training": return <Training {...props}/>;
    case "accounts": return <Accounts {...props}/>;
    case "approvals": return <Approvals {...props}/>;
    case "issues": return <Issues {...props}/>;
    case "settings": return <Settings {...props}/>;
  }
}
