import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { integrated } from "../workbenchNavigation";
import { WorkbenchSidebar, workbenchHref } from "../components/WorkbenchSidebar";
import { contextHeaders } from "../api/context";
import { WorkspaceBrand } from "../features/dataset-qc/WorkspaceBrand";
import "../features/dataset-qc/workspace.css";

type Episode = { index: number; task: string; frames: number; duration_s: number; saved_at: string; review: Review | null };
type Timeline = { episode: Episode; timeline_ms: number[] };
type Sample = { xyz: number[]; offset_ms: number };
type Frame = {
  frame: number;
  images: Record<string, string>;
  imu: { accel?: Sample; gyro?: Sample };
  joints_deg: number[];
  hand: {
    motors: { angle_deg: number; current_ma: number }[];
    touch: { normal_n: number; tangential_n: number }[];
  };
};
type Verdict = "pending" | "pass" | "fail";
type Review = { verdict: Verdict; note: string; revision: number };
const verdictLabels: Record<Verdict, string> = { pending: "待确认", pass: "通过", fail: "失败" };
const blankReview: Review = { verdict: "pending", note: "", revision: 0 };

const views = [["top", "俯视彩色"], ["hand", "手部彩色"], ["depth", "深度"], ["ir", "红外"]];
const labels = ["指 1", "指 2", "指 3", "旋转"];

async function read<T>(path: string, signal: AbortSignal): Promise<T> {
  const response = await fetch(`/api/ckw-review/episodes${path}`, { signal });
  if (!response.ok) throw new Error("读取回合失败，请刷新重试。");
  return response.json() as Promise<T>;
}

function axes(sample: Sample | undefined, unit: string) {
  return sample ? `${sample.xyz.map((value) => value.toFixed(3)).join(" / ")} ${unit}（${sample.offset_ms.toFixed(1)} ms）` : "本帧无配对采样";
}

function EpisodePlayer({ index, saved: expectedStamp, onReviewSaved }: { index: number; saved: string; onReviewSaved: () => void }) {
  const [timeline, setTimeline] = useState<Timeline>();
  const [frame, setFrame] = useState<Frame>();
  const [position, setPosition] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [error, setError] = useState("");
  const [review, setReview] = useState<Review>(blankReview);
  const [saving, setSaving] = useState(false);
  const [reviewError, setReviewError] = useState("");
  const [legacyDraft, setLegacyDraft] = useState(false);
  const [saved, setSaved] = useState(false);
  const times = timeline?.timeline_ms;
  const displayed = frame?.frame ?? 0;
  const reviewKey = timeline && `studio.ckw-review.${index}.${timeline.episode.saved_at}`;

  useEffect(() => {
    const request = new AbortController();
    void read<Timeline>(`/${index}`, request.signal).then(value => {
      if (value.episode.saved_at !== expectedStamp) setError("回合已更新，请重新选择。");
      else setTimeline(value);
    }).catch(() => {
      if (!request.signal.aborted) setError("无法读取回合时间轴。");
    });
    return () => request.abort();
  }, [index, expectedStamp]);

  useEffect(() => {
    if (!timeline || !reviewKey) return;
    const existing = timeline.episode.review;
    if (existing) {
      setReview(existing);
      return;
    }
    try {
      const stored = localStorage.getItem(reviewKey);
      if (stored) {
        const draft = JSON.parse(stored) as { verdict?: string; note?: string };
        if (draft.verdict === "pending" || draft.verdict === "pass" || draft.verdict === "fail") {
          setReview({ ...blankReview, verdict: draft.verdict, note: typeof draft.note === "string" ? draft.note.slice(0, 1000) : "" });
          setLegacyDraft(true);
        }
      }
    } catch {
      setReviewError("无法读取旧的浏览器审核草稿。");
    }
  }, [reviewKey, timeline]);

  async function saveReview() {
    if (!timeline || saving) return;
    setSaving(true);
    setReviewError("");
    setSaved(false);
    try {
      const response = await fetch(`/api/ckw-review/episodes/${index}/review`, {
        method: "PUT",
        headers: { "Content-Type": "application/json", ...contextHeaders() },
        body: JSON.stringify({ ...review, saved_at: timeline.episode.saved_at }),
      });
      if (!response.ok) {
        const failure = await response.json().catch(() => ({}));
        throw new Error(typeof failure.detail === "string" ? failure.detail : "无法保存审核，请刷新后重试。");
      }
      setReview(await response.json() as Review);
      setSaved(true);
      setLegacyDraft(false);
      onReviewSaved();
    } catch (error) {
      setReviewError(error instanceof Error ? error.message : "无法保存审核。");
    } finally {
      setSaving(false);
    }
  }

  useEffect(() => {
    if (!times?.length) return;
    const request = new AbortController();
    void read<Frame>(`/${index}/frames/${position}`, request.signal).then((next) => {
      setFrame(next);
      setError("");
    }).catch(() => {
      if (!request.signal.aborted) {
        setPlaying(false);
        setError("无法读取这一帧的画面与状态。");
      }
    });
    return () => request.abort();
  }, [index, position, times]);

  useEffect(() => {
    if (!playing || !times?.length || frame?.frame !== position) return;
    if (position === times.length - 1) {
      setPlaying(false);
      return;
    }
    const timer = window.setTimeout(() => setPosition(position + 1), Math.max(8, times[position + 1] - times[position]));
    return () => window.clearTimeout(timer);
  }, [playing, position, frame?.frame, times]);

  return <>
    {error && <p className="qc-alert" role="alert">{error}</p>}
    {timeline && <section className="qc-panel qc-ops-panel" aria-label="同步回放">
      <div className="qc-ops-heading">
        <h2>{timeline.episode.task}</h2>
        <span className="qc-form-note">回合 {index} · {timeline.episode.frames} 帧</span>
      </div>
      <div className="qc-ops-body">
        <div className="qc-capture-cameras">
          {views.map(([key, label]) => <div className="qc-camera" key={key}>
            <div className="qc-camera-view">
              {frame?.images[key] ? <img alt={label} src={frame.images[key]}
                className={key === "depth" ? "qc-depth-review-image" : undefined}/> : <span>此回合无{label}画面</span>}
            </div>
            <strong>{label}</strong>
          </div>)}
        </div>
        <div className="qc-review-playback">
          <button type="button" className="qc-button" disabled={!times?.length} onClick={() => {
            if (!playing && times && position === times.length - 1) setPosition(0);
            setPlaying(!playing);
          }}>{playing ? "暂停" : "播放"}</button>
          <input type="range" aria-label="回放时间轴" min={0} max={Math.max(0, (times?.length ?? 0) - 1)}
            value={position} onChange={(event) => { setPlaying(false); setPosition(Number(event.target.value)); }}/>
          <output>{((times?.[displayed] ?? 0) / 1000).toFixed(3)} 秒</output>
        </div>
        {frame && <div className="qc-ops-columns qc-review-telemetry">
          <section aria-label="机械臂状态">
            <h3>PiPER 六轴状态</h3>
            <p>{frame.joints_deg.map((value, i) => `J${i + 1} ${value.toFixed(2)}°`).join(" · ")}</p>
          </section>
          <section aria-label="IMU 状态">
            <h3>RealSense IMU</h3>
            <p>加速度 {axes(frame.imu.accel, "m/s²")}</p>
            <p>角速度 {axes(frame.imu.gyro, "rad/s")}</p>
          </section>
          <section aria-label="灵巧手状态">
            <h3>灵巧手</h3>
            <p>{frame.hand.motors.map((motor, i) => `${labels[i]} ${motor.angle_deg.toFixed(2)}° / ${motor.current_ma} mA`).join(" · ")}</p>
            <p>指尖法向力 {frame.hand.touch.map((pad) => pad.normal_n.toFixed(2)).join(" / ")} N</p>
          </section>
        </div>}
      </div>
    </section>}
    {reviewKey && <section className="qc-panel qc-ops-panel" aria-label="回合审核">
      <div className="qc-ops-heading"><h2>回合审核</h2></div>
      <form className="qc-ops-body qc-ops-form" onSubmit={(event) => {
        event.preventDefault();
        void saveReview();
      }}>
        {legacyDraft && <p className="qc-form-note">已载入此浏览器原有的审核草稿。点「保存审核」后，其他浏览器也能看到。</p>}
        {reviewError && <p className="qc-alert" role="alert">{reviewError}</p>}
        <label>审核结论<select value={review.verdict} disabled={saving} onChange={(event) => {
          setReview({ ...review, verdict: event.target.value as Verdict }); setSaved(false);
        }}>
          <option value="pending">待确认</option><option value="pass">通过</option><option value="fail">失败</option>
        </select></label>
        <label>审核备注<textarea maxLength={1000} value={review.note} disabled={saving} onChange={(event) => {
          setReview({ ...review, note: event.target.value }); setSaved(false);
        }}/></label>
        <div className="qc-collection-actions"><button className="qc-button qc-primary" type="submit" disabled={saving}>保存审核</button>
          {saved && <span role="status">审核已保存到服务端</span>}
        </div>
      </form>
    </section>}
  </>;
}

export function CkwReview() {
  const [params, setParams] = useSearchParams();
  const [episodes, setEpisodes] = useState<Episode[]>();
  const [error, setError] = useState("");
  const [reload, setReload] = useState(0);
  const filter = params.get("verdict") === "pass" ? "pass" : "all";
  const requested = params.get("episode");
  const saved = params.get("saved");
  const filtered = episodes?.filter((episode) => filter === "all" || episode.review?.verdict === "pass");
  const selected = requested === null ? filtered?.[0]?.index : /^\d+$/.test(requested) ? Number(requested) : undefined;
  const current = filtered?.find(row => row.index === selected && (saved === null || saved === row.saved_at));
  useEffect(() => {
    const request = new AbortController();
    const refresh = () => void read<Episode[]>("", request.signal).then((rows) => {
      setEpisodes(rows); setError("");
    }).catch(() => { if (!request.signal.aborted) setError("无法读取本机采集回合。"); });
    refresh();
    const timer = window.setInterval(refresh, 5000);
    return () => { window.clearInterval(timer); request.abort(); };
  }, [reload]);

  return <div className={integrated() ? "qc-workspace qc-workspace-shared" : "qc-workspace"}>
    {integrated() ? <WorkbenchSidebar page="batches" href={page => workbenchHref(page, undefined, "orin-ckw")} /> :
      <aside className="qc-sidebar"><WorkspaceBrand homeTo="/" /></aside>}
    <div className="qc-content">
      <header className="qc-topbar">
        <div className="qc-breadcrumb"><span>数据审查工作台</span></div>
        <nav className="qc-topbar-actions" aria-label="工作台导航">
          {integrated() ? <Link className="qc-button" to="/data-review?view=batches">返回采集批次</Link> :
            <Link className="qc-button" to="/data-review">审核总览</Link>}
          <Link className="qc-button qc-top-secondary" to="/capture-workbench?target=orin-ckw">采集工作台</Link>
        </nav>
      </header>
      <main className="qc-main">
        <div className="qc-page-heading"><h1>本机 · ckw 回合审核</h1></div>
        {integrated() && <p className="qc-form-note">这里的初审保存在 ckw 采集服务。正式质检与训练准入以共享数据总库为准。</p>}
        {error && <p className="qc-alert" role="alert">{error}</p>}
        <div className="qc-panel qc-ops-panel qc-ops-heading qc-ops-form">
          <label>筛选审核结论<select value={filter} onChange={(event) => {
            setParams(event.target.value === "pass" ? { verdict: "pass" } : {});
          }}>
            <option value="all">全部回合</option><option value="pass">仅看通过</option>
          </select></label>
          {filtered?.length ? <label>已保存回合<select value={current?.index ?? ""} onChange={(event) => {
            const row = filtered.find(item => String(item.index) === event.target.value);
            if (row) setParams({ episode: String(row.index), saved: row.saved_at, ...(filter === "pass" ? { verdict: "pass" } : {}) });
          }}>
            {!current && <option value="" disabled>请重新选择回合</option>}
            {filtered.map((episode) => <option key={episode.index} value={episode.index}>
              回合 {episode.index} · {episode.task} · {verdictLabels[episode.review?.verdict ?? "pending"]}
            </option>)}
          </select></label> : <p>{filtered ? filter === "pass" ? "暂无已通过回合。" : "暂无已保存回合。" : "正在读取回合…"}</p>}
        </div>
        {current &&
          <EpisodePlayer key={current.index + current.saved_at} index={current.index} saved={current.saved_at} onReviewSaved={() => setReload((value) => value + 1)}/>}
        {requested !== null && filtered && !current &&
          <p className="qc-alert" role="alert">指定回合已变化或不在当前列表中，请从列表选择或切换筛选。</p>}
      </main>
    </div>
  </div>;
}
