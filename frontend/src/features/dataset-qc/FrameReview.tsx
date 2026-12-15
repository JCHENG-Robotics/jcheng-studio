import { sharedApi } from "../../workbenchNavigation";
import { useEffect, useRef, useState } from "react";

const labels: Record<string, string> = {
  clockMissing: "缺相机到帧时间", captureGapMs: "采集间隔过长", cameraSkewMs: "相机到帧间隔差",
  cameraAgeMs: "使用较早到达的画面", commandGap: "反馈与返回目标差",
  targetStep: "返回目标突变", requestDifference: "请求与驱动返回不同",
};
const cameraLabel = (camera: string) => camera.endsWith("top") ? "俯视" : camera.endsWith("wrist") ? "腕部" : camera;
const channelLabel = (channel?: string) => channel?.startsWith("observation.images.") ? cameraLabel(channel) : channel?.replace(".pos", "") || "";
const units = (kind: string) => kind.endsWith("Ms") ? "ms" : "归一化点";
type Flag = { kind: string; start: number; end: number; peak: number; channel?: string };
export type FrameData = {
  fps: number; frames: number; names: string[]; captureMs: number[];
  cameraReadyMs: Record<string, Array<number | null>>;
  state: number[][]; requested: number[][]; target: number[][];
  anomalies: Flag[]; thresholds: Record<string, number>;
  views: Record<string, { first: number; frames: number }>;
};

// Iterate instead of Math.min(...allFrames): a 54k-frame episode would pass
// 162k arguments and throw RangeError before the view can render.
export function seriesRange(series: number[][][], joint: number): [number, number] {
  let low = Infinity, high = -Infinity;
  for (const rows of series) {
    for (const row of rows) {
      const value = row[joint];
      if (value < low) low = value;
      if (value > high) high = value;
    }
  }
  return [low, high];
}

function JointSeries({ data, frame, joint, seek }: { data: FrameData; frame: number; joint: number; seek: (frame: number) => void }) {
  const [feedback, request, returned] = [data.state, data.requested, data.target];
  const [low, high] = seriesRange([feedback, request, returned], joint);
  const min = low - 1, max = high + 1;
  const x = (i: number) => 12 + (i * 720) / Math.max(1, data.frames - 1);
  const line = (values: number[][]) => values.map((row, i) => `${x(i)},${126 - (row[joint]-min)/(max-min)*112}`).join(" ");
  return <svg viewBox="0 0 744 140" role="img" aria-label="反馈、请求、驱动返回目标曲线"
    onClick={event => {
      const rect = event.currentTarget.getBoundingClientRect();
      const width = Math.min(rect.width, rect.height * 744 / 140);
      const coordinate = (event.clientX - rect.left - (rect.width - width) / 2) * 744 / width;
      seek(Math.round((coordinate - 12) * (data.frames - 1) / 720));
    }}>
    <path d="M12 14V126H732M12 70H732" fill="none" stroke="#c8d8cf" />
    <polyline points={line(feedback)} fill="none" stroke="#155e46" strokeWidth="1.8" />
    <polyline points={line(request)} fill="none" stroke="#9a4510" strokeWidth="1.8" strokeDasharray="5 3" />
    <polyline points={line(returned)} fill="none" stroke="#234fb5" strokeWidth="1.8" />
    <line x1={x(frame)} x2={x(frame)} y1="6" y2="133" stroke="#101820" strokeWidth="1.5" />
  </svg>;
}

export function FrameReview({ data, mediaQuery }: { data: FrameData; mediaQuery: URLSearchParams }) {
  const [frame, setFrame] = useState(0);
  const [joint, setJoint] = useState(0);
  const [type, setType] = useState("");
  const [playing, setPlaying] = useState(false);
  const [observed, setObserved] = useState<Record<string, number>>({});
  const [errors, setErrors] = useState<string[]>([]);
  const [attempt, setAttempt] = useState(0);
  const video = useRef(new Map<string, HTMLVideoElement>());
  const playback = useRef(false);
  const cameras = Object.keys(data.views);
  const primary = cameras[0];

  function jump(next: number) {
    const index = Math.max(0, Math.min(data.frames - 1, Math.trunc(next)));
    playback.current = false;
    setPlaying(false);
    setFrame(index);
    video.current.forEach(element => {
      element.pause();
      if (element.readyState >= 1) element.currentTime = (index + 0.2) / data.fps;
    });
  }

  async function toggle() {
    if (playback.current) {
      jump(frame);
      return;
    }
    const videos = [...video.current.values()].filter(element => element.readyState >= 1);
    if (videos.length !== cameras.length) return;
    if (frame === data.frames-1) jump(0);
    playback.current = true;
    setPlaying(true);
    try { await Promise.all(videos.map(element => element.play())); }
    catch { jump(frame); }
  }

  useEffect(() => {
    const callbacks = new Map<HTMLVideoElement, number>();
    for (const [camera, element] of video.current.entries()) {
      if (!element.requestVideoFrameCallback) continue;
      const onFrame: VideoFrameRequestCallback = (_, meta) => {
        const shown = Math.round(meta.mediaTime * data.fps);
        setObserved(current => current[camera] === shown ? current : { ...current, [camera]: shown });
        if (camera === primary && playback.current) {
          setFrame(Math.max(0, Math.min(data.frames - 1, shown)));
          video.current.forEach((other, key) => {
            if (key !== primary && other.readyState >= 2 && !other.seeking
                && Math.abs(other.currentTime-element.currentTime) > 1.5/data.fps) {
              other.currentTime = element.currentTime;
            }
          });
        }
        callbacks.set(element, element.requestVideoFrameCallback(onFrame));
      };
      callbacks.set(element, element.requestVideoFrameCallback(onFrame));
    }
    return () => callbacks.forEach((id, element) => element.cancelVideoFrameCallback?.(id));
  }, [attempt, data.fps, data.frames, primary]);

  const currentFlag = data.anomalies.filter(row => frame >= row.start && frame <= row.end);
  const flags = data.anomalies.filter(row => !type || row.kind === type);
  return <div className="qc-frame-review">
    <div className="qc-shared-videos">
      {cameras.map(camera => <div key={`${camera}:${attempt}`} className="qc-frame-video">
        <strong>{cameraLabel(camera)}</strong>
        <video ref={element => { if (element) video.current.set(camera, element); else video.current.delete(camera); }}
          playsInline muted preload="auto" aria-label={`${cameraLabel(camera)}帧级录像`}
          onLoadedMetadata={event => { event.currentTarget.currentTime = (frame+0.2)/data.fps; }}
          onEnded={() => jump(data.frames-1)}
          onError={() => setErrors(current => [...new Set([...current,camera])])}
          src={`${sharedApi()}frame-media?${mediaQuery}&camera=${encodeURIComponent(camera)}`} />
        <small>{errors.includes(camera) ? "录像加载失败" : observed[camera] === undefined ? "正在读取画面" :
          `已显示 #${observed[camera]} · 原片 #${data.views[camera].first + observed[camera]}`}</small>
      </div>)}
    </div>
    {errors.length > 0 && <button type="button" className="qc-button" onClick={() => {
      jump(frame); setErrors([]); setObserved({}); setAttempt(value => value+1);
    }}>重试帧级录像</button>}
    <div className="qc-frame-controls">
      <button type="button" className="qc-button" disabled={frame === 0} onClick={() => jump(frame-1)}>上一帧</button>
      <button type="button" className="qc-button" disabled={cameras.some(key => observed[key] === undefined) || !!errors.length}
        onClick={() => void toggle()}>{playing ? "暂停" : "播放"}</button>
      <button type="button" className="qc-button" disabled={frame === data.frames-1} onClick={() => jump(frame+1)}>下一帧</button>
      <label><span>帧号</span><input type="range" min={0} max={data.frames-1} step={1} value={frame}
        onChange={event => jump(Number(event.target.value))} /></label>
      <output aria-label="当前帧">{`#${frame} / ${data.frames-1} · ${(frame/data.fps).toFixed(3)} s`}</output>
    </div>
    {!playing && cameras.every(camera => observed[camera] === frame) &&
      <p className="qc-frame-time" role="status">两路已定位到当前帧</p>}
    <div className="qc-frame-time">
      <span>采集主机时钟 +{data.captureMs[frame].toFixed(1)} ms</span>
      {cameras.map(key => {
        const time = data.cameraReadyMs[key][frame];
        return <span key={key}>{cameraLabel(key)}到帧 {time == null ? "缺记录" : `${time >= 0 ? "+" : ""}${time.toFixed(1)} ms`}</span>;
      })}
    </div>
    <section className="qc-frame-signals" aria-label="关节遥测">
      <label>关节<select value={joint} onChange={event => setJoint(Number(event.target.value))}>
        {data.names.map((name,index) => <option key={name} value={index}>{name.replace(".pos","")}</option>)}
      </select></label>
      <JointSeries data={data} frame={frame} joint={joint} seek={jump} />
      <div className="qc-frame-time">
        <span>反馈 <strong>{data.state[frame][joint].toFixed(3)}</strong></span>
        <span>请求 / Parquet action <strong>{data.requested[frame][joint].toFixed(3)}</strong></span>
        <span>驱动返回目标 <strong>{data.target[frame][joint].toFixed(3)}</strong></span>
        <span>归一化值</span>
      </div>
    </section>
    <section aria-label="异常定位">
      <div className="qc-frame-time">
        <strong>{data.anomalies.length} 段提示 · 本帧 {currentFlag.length} 项</strong>
        <label>异常类型<select value={type} onChange={event => setType(event.target.value)}>
          <option value="">全部</option>{Object.entries(labels).map(([key,label]) => <option key={key} value={key}>{label}</option>)}
        </select></label>
      </div>
      {flags.length ? <div className="qc-frame-flags">
        {flags.map(flag => <button className="qc-button" type="button" key={`${flag.kind}:${flag.start}:${flag.channel}`}
          aria-pressed={frame >= flag.start && frame <= flag.end} onClick={() => {
            const channel = data.names.indexOf(flag.channel ?? "");
            if (channel >= 0) setJoint(channel);
            jump(flag.start);
          }}>{labels[flag.kind]} {channelLabel(flag.channel)} · #{flag.start}–{flag.end} {flag.kind === "clockMissing" ? "" : `· ${flag.peak} ${units(flag.kind)}`}</button>)}
      </div> : <p>没有匹配的异常提示。</p>}
      <details><summary>诊断阈值与口径</summary>
        <p>到帧时间来自采集主机。标记用于人工定位，驱动返回目标与实际反馈分别记录。</p>
        <ul>{Object.entries(labels).filter(([key]) => key !== "clockMissing").map(([key,label]) => <li key={key}>{label}：超过 {data.thresholds[key]} {units(key)}
          {key === "commandGap" && `，持续至少 ${data.thresholds.minCommandGapFrames} 帧`}</li>)}</ul>
      </details>
    </section>
  </div>;
}
