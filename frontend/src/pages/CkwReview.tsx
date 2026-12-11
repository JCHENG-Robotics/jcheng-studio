import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { WorkspaceBrand } from "../features/dataset-qc/WorkspaceBrand";
import "../features/dataset-qc/workspace.css";

type Episode = { index: number; task: string; frames: number; duration_s: number; saved_at: string };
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
type Review = { verdict: string; note: string };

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

function EpisodePlayer({ index }: { index: number }) {
  const [timeline, setTimeline] = useState<Timeline>();
  const [frame, setFrame] = useState<Frame>();
  const [position, setPosition] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [error, setError] = useState("");
  const [review, setReview] = useState<Review>({ verdict: "pending", note: "" });
  const [saved, setSaved] = useState(false);
  const times = timeline?.timeline_ms;
  const displayed = frame?.frame ?? 0;
  const reviewKey = timeline && `studio.ckw-review.${index}.${timeline.episode.saved_at}`;

  useEffect(() => {
    const request = new AbortController();
    void read<Timeline>(`/${index}`, request.signal).then(setTimeline).catch(() => {
      if (!request.signal.aborted) setError("无法读取回合时间轴。");
    });
    return () => request.abort();
  }, [index]);

  useEffect(() => {
    if (!reviewKey) return;
    try {
      const stored = localStorage.getItem(reviewKey);
      if (stored) setReview(JSON.parse(stored) as Review);
    } catch {
      setError("无法读取本机审核记录。");
    }
  }, [reviewKey]);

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
        try {
          localStorage.setItem(reviewKey, JSON.stringify(review));
          setSaved(true);
        } catch {
          setError("浏览器无法保存审核记录。");
        }
      }}>
        <label>审核结论<select value={review.verdict} onChange={(event) => {
          setReview({ ...review, verdict: event.target.value }); setSaved(false);
        }}>
          <option value="pending">待确认</option><option value="pass">通过</option><option value="fail">失败</option>
        </select></label>
        <label>审核备注<textarea maxLength={1000} value={review.note} onChange={(event) => {
          setReview({ ...review, note: event.target.value }); setSaved(false);
        }}/></label>
        <div className="qc-collection-actions"><button className="qc-button qc-primary" type="submit">保存审核</button>
          {saved && <span role="status">已保存在此浏览器</span>}
        </div>
      </form>
    </section>}
  </>;
}

export function CkwReview() {
  const [params, setParams] = useSearchParams();
  const [episodes, setEpisodes] = useState<Episode[]>();
  const [error, setError] = useState("");
  const requested = params.get("episode");
  const selected = requested === null ? episodes?.[0]?.index : Number(requested);
  useEffect(() => {
    const request = new AbortController();
    const refresh = () => void read<Episode[]>("", request.signal).then((rows) => {
      setEpisodes(rows); setError("");
    }).catch(() => { if (!request.signal.aborted) setError("无法读取本机采集回合。"); });
    refresh();
    const timer = window.setInterval(refresh, 5000);
    return () => { window.clearInterval(timer); request.abort(); };
  }, []);

  return <div className="qc-workspace">
    <aside className="qc-sidebar"><WorkspaceBrand homeTo="/" /></aside>
    <div className="qc-content">
      <header className="qc-topbar">
        <div className="qc-breadcrumb"><span>数据审查工作台</span></div>
        <nav className="qc-topbar-actions" aria-label="工作台导航">
          <Link className="qc-button" to="/data-review">审核总览</Link>
          <Link className="qc-button qc-top-secondary" to="/capture-workbench">采集工作台</Link>
        </nav>
      </header>
      <main className="qc-main">
        <div className="qc-page-heading"><h1>本机 · ckw 回合审核</h1></div>
        {error && <p className="qc-alert" role="alert">{error}</p>}
        {episodes?.length ? <div className="qc-panel qc-ops-panel qc-ops-heading qc-ops-form">
          <label>已保存回合<select value={selected ?? ""} onChange={(event) => setParams({ episode: event.target.value })}>
            {episodes.map((episode) => <option key={episode.index} value={episode.index}>回合 {episode.index} · {episode.task}</option>)}
          </select></label>
        </div> : <p>{episodes ? "暂无已保存回合。" : "正在读取回合…"}</p>}
        {selected != null && episodes?.some((episode) => episode.index === selected) &&
          <EpisodePlayer key={selected} index={selected}/>}
        {requested !== null && episodes && !episodes.some((episode) => episode.index === selected) &&
          <p className="qc-alert" role="alert">找不到指定回合，请从列表选择。</p>}
      </main>
    </div>
  </div>;
}
