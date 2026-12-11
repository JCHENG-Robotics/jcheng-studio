import { useState, type FormEvent } from "react";
import type { CaptureEpisode, CaptureStatus } from "../../api/types";
import { Icon } from "./Icons";

export interface CaptureActions {
  connect: () => void;
  disconnect: () => void;
  startTeaching: () => void;
  stopTeaching: () => void;
  start: (task: string) => void;
  stop: (save: boolean) => void;
  saveEpisode: (original: CaptureEpisode, patch: { task?: string; note?: string; excluded?: boolean }) => Promise<boolean>;
  convert: () => void;
  streamUrl: (camera: string) => string;
  refresh: () => void;
}

const cameraViews = [
  { id: "top", label: "俯视相机" },
  { id: "left_wrist", label: "左腕部相机" },
];

interface Props {
  heading?: string;
  detail?: string;
  status?: CaptureStatus;
  tasks?: string[];
  episodes?: CaptureEpisode[];
  actions?: CaptureActions;
  busy?: boolean;
  problem?: string;
  notice?: string;
}

function EpisodeRow({ episode, onSave, busy }: {
  episode: CaptureEpisode;
  onSave?: CaptureActions["saveEpisode"];
  busy: boolean;
}) {
  const [editing, setEditing] = useState(false);
  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const fields = new FormData(event.currentTarget);
    const task = String(fields.get("task") ?? "").trim();
    if (!task) return;
    if (await onSave?.(episode, { task, note: String(fields.get("note") ?? "").trim() })) setEditing(false);
  }
  return <>
    <tr>
      <th scope="row">回合 {episode.index}</th><td>{episode.task}</td><td>{episode.frames}</td>
      <td>{episode.duration_s != null ? `${episode.duration_s.toFixed(1)} 秒` : "—"}</td>
      <td>{episode.excluded ? "已排除" : "保留"}</td><td>{episode.note || "—"}</td>
      <td><div className="qc-inline-actions">
        <button type="button" className="qc-ops-link" disabled={busy || !onSave} onClick={() => setEditing(!editing)}>
          {editing ? "关闭编辑" : "编辑"}
        </button>
        <button type="button" className="qc-ops-link" disabled={busy || !onSave} onClick={() => {
          if (episode.excluded || window.confirm(`将回合 ${episode.index} 从下次转换中排除？`)) {
            void onSave?.(episode, { excluded: !episode.excluded });
          }
        }}>{episode.excluded ? "恢复" : "排除"}</button>
      </div></td>
    </tr>
    {editing && <tr><td colSpan={7}>
      <form className="qc-ops-form qc-capture-edit" onSubmit={(event) => void save(event)}>
        <label>回合任务<input name="task" defaultValue={episode.task} required maxLength={100} /></label>
        <label>回合备注<input name="note" defaultValue={episode.note ?? ""} maxLength={1000} /></label>
        <button className="qc-button qc-primary" type="submit" disabled={busy || !onSave}>保存回合</button>
      </form>
    </td></tr>}
  </>;
}

export function CaptureConsole({
  heading = "离线预览", detail, status, tasks = [], episodes, actions, busy = false, problem, notice,
}: Props) {
  const [task, setTask] = useState("");
  const [preview, setPreview] = useState(false);
  const online = status?.ok === true;
  const connected = status?.connected === true && online;
  const recording = status?.recording === true || status?.mode === "recording";
  const idle = status?.mode === "idle";
  const teaching = status?.mode === "teleop";
  const converting = status?.conversion?.state === "running";
  const finishing = status?.mode === "finalizing" || converting;
  const conversionDone = status?.conversion?.state === "done";
  const available = !!actions && !busy && online && !finishing && !conversionDone;
  const recordingReady = available && connected && !recording && (idle || teaching) && !!task.trim();
  const cameras = status?.cameras ?? [];
  const hasFeed = connected && cameras.some((camera) => cameraViews.some((view) => view.id === camera));
  const label = !online ? heading : finishing ? "正在收尾" : recording ? "录制中" : teaching ? "示教中" :
    connected ? "设备已连接" : "设备未连接";
  const canEdit = available && !recording && !teaching;
  const canConvert = canEdit && Boolean(episodes?.some((episode) => !episode.excluded)) && (idle || status?.mode === "disconnected" || !connected);

  return (
    <>
      <section className="qc-panel qc-ops-panel qc-capture-console" aria-label="采集控制">
        <div className="qc-ops-heading">
          <div><h2>采集控制</h2><p className="qc-form-note">{detail || "PiPER X · Orin 采集会话"}</p></div>
          <div className="qc-collection-actions">
            <span className="qc-info-chip" role="status">{label}</span>
            {actions && <button type="button" className="qc-button" disabled={busy} onClick={actions.refresh}>刷新状态</button>}
          </div>
        </div>
        {problem && <p className="qc-alert qc-capture-message" role="alert">{problem}</p>}
        {notice && <p className="qc-capture-message qc-collection-success" role="status">{notice}</p>}
        <div className="qc-ops-body qc-capture-work">
          <div>
            <div className="qc-capture-camera-head">
              <h3>双路相机</h3>
              <button type="button" className="qc-button" disabled={!hasFeed || !actions} onClick={() => setPreview(!preview)}>
                {preview && hasFeed ? "关闭预览" : "打开预览"}
              </button>
            </div>
            <div className="qc-capture-cameras">
              {cameraViews.map((camera) => {
                const streaming = actions && preview && connected && cameras.includes(camera.id);
                return <div className="qc-camera" key={camera.id}>
                  <div className="qc-camera-view">
                    {streaming ? <img src={actions.streamUrl(camera.id)} alt={`${camera.label}实时画面`}/> : <>
                      <Icon name="video" size={23}/><span>{!connected ? "等待设备连接" : cameras.includes(camera.id) ? "预览未开启" : "此视角暂不可用"}</span>
                    </>}
                  </div>
                  <strong>{camera.label}</strong>
                </div>;
              })}
            </div>
          </div>
          <div className="qc-ops-form qc-capture-commands">
            <h3>录制回合</h3>
            {status?.dataset && <p className="qc-form-note">当前数据集 · {status.dataset}</p>}
            {recording && <p className="qc-form-note">当前任务 · {status?.task || "—"} · {status?.frames ?? 0} 帧</p>}
            <label>本回合任务<input list="qc-capture-tasks" value={task} maxLength={100} disabled={recording || !actions}
              onChange={(event) => setTask(event.target.value)} placeholder="输入或选择任务"/></label>
            <datalist id="qc-capture-tasks">{[...new Set(tasks)].map((name) => <option key={name} value={name}/>)}</datalist>
            <div className="qc-collection-actions">
              <button type="button" className="qc-button" disabled={!available || connected} onClick={actions?.connect}>连接设备</button>
              <button type="button" className="qc-button" disabled={!available || !connected || !idle || recording} onClick={actions?.disconnect}>断开设备</button>
              <button type="button" className="qc-button" disabled={!available || !connected || recording || !idle} onClick={actions?.startTeaching}>开始示教</button>
              <button type="button" className="qc-button" disabled={!available || !teaching || recording} onClick={actions?.stopTeaching}>结束示教</button>
            </div>
            <div className="qc-collection-actions">
              <button type="button" className="qc-button qc-primary" disabled={!recordingReady} onClick={() => actions?.start(task.trim())}>开始录制</button>
              <button type="button" className="qc-button qc-primary" disabled={!available || !recording} onClick={() => actions?.stop(true)}>结束并保存</button>
              <button type="button" className="qc-button" disabled={!available || !recording} onClick={() => actions?.stop(false)}>丢弃本回合</button>
            </div>
          </div>
        </div>
      </section>

      <section className="qc-panel qc-ops-panel" aria-label="已录回合">
        <div className="qc-ops-heading">
          <div><h2>已录回合</h2><p className="qc-form-note">{episodes ? `${episodes.length} 条 · 回合编号以当前采集列表为准` : "采集服务提供回合列表和备注。"}</p></div>
          <button type="button" className="qc-button" disabled={!canConvert} onClick={actions?.convert}>转换数据集</button>
        </div>
        {status?.conversion?.state && <p className="qc-ops-note">
          转换状态 · {converting ? "进行中" : conversionDone ? "已完成" : status.conversion.state === "failed" ? "失败" : "未开始"}
          {typeof status.conversion.progress === "number" && converting ? ` · ${Math.round(status.conversion.progress * 100)}%` : ""}
        </p>}
        {episodes?.length ? <div className="qc-ops-table-wrap" tabIndex={0} role="region" aria-label="采集回合列表">
          <table className="qc-ops-table">
            <thead><tr>{["回合","任务","帧数","时长","转换选择","备注","操作"].map((field) => <th key={field} scope="col">{field}</th>)}</tr></thead>
            <tbody>{episodes.map((episode) => <EpisodeRow key={`${episode.index}:${episode.saved_at ?? ""}`} episode={episode}
              onSave={canEdit ? actions?.saveEpisode : undefined} busy={busy} />)}</tbody>
          </table>
        </div> : <p className="qc-ops-note">{episodes ? "当前采集会话暂无回合。" : "暂无已连接的采集会话记录。"}</p>}
      </section>
    </>
  );
}
