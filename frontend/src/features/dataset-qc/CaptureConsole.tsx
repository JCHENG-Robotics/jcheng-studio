import { useState, type FormEvent } from "react";
import { integrated } from "../../workbenchNavigation";
import { Link } from "react-router-dom";
import type { CaptureDatasetKind, CaptureEpisode, CaptureStatus } from "../../api/types";
import { Icon } from "./Icons";
import {
  canDisconnect, canEditCapture, canQuit, canRecord, episodeCount, isFinalizing, isIdle,
  isRecording, isTeaching,
} from "./captureState";

export interface CaptureActions {
  connect: () => void;
  disconnect: () => void;
  startTeaching: () => void;
  stopTeaching: () => void;
  pause: () => void;
  start: (task: string, datasetKind?: CaptureDatasetKind) => void;
  stop: (save: boolean) => void;
  saveEpisode: (original: CaptureEpisode, patch: { task?: string; note?: string; excluded?: boolean }) => Promise<boolean>;
  convert: () => void;
  quit: () => void;
  setPreview: (enabled: boolean) => void;
  streamUrl: (camera: string) => string;
  refresh: () => void;
}

const cameraViews = [
  { id: "top", label: "俯视相机" },
  { id: "left_wrist", label: "左腕部相机" },
];

interface Props {
  heading?: string;
  singleWrist?: boolean;
  singleArmObservation?: boolean;
  handCamera?: boolean;
  ercsCapture?: boolean;
  detail?: string;
  status?: CaptureStatus;
  tasks?: string[];
  episodes?: CaptureEpisode[];
  readOnly?: boolean;
  ended?: boolean;
  actions?: CaptureActions;
  busy?: boolean;
  problem?: string;
  notice?: string;
}

export function episodeQualityLabel(episode: CaptureEpisode): string {
  if (typeof episode.quality === "string") return episode.quality.trim() || "未评估";
  const status = episode.quality?.status?.trim();
  return status || "未评估";
}

function EpisodeRow({ episode, onSave, busy, readOnly, reviewLink }: {
  episode: CaptureEpisode;
  onSave?: CaptureActions["saveEpisode"];
  busy: boolean;
  readOnly: boolean;
  reviewLink?: string;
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
      <th scope="row">回合 {episode.index}</th><td>{reviewLink ? <Link to={reviewLink}>{episode.task} · {integrated() ? "采集初审" : "审核"}</Link> : episode.task}{episode.dataset_kind === "dual" && <div className="qc-form-note">
        {episode.accepted_teleop_events == null ? "动作未核验" :
          episode.accepted_teleop_events === 0 ? "无已接收的遥操作动作" : `已接收遥操作动作 · ${episode.accepted_teleop_events} 条`}
      </div>}
        <div className="qc-form-note">质量 · {episodeQualityLabel(episode)}{episode.export_manifest ? ` · 导出清单 ${episode.export_manifest}` : ""}</div>
      </td><td>{episode.frames}</td>
      <td>{episode.duration_s != null ? `${episode.duration_s.toFixed(1)} 秒` : "—"}</td>
      {!readOnly && <>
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
      </>}
    </tr>
    {editing && !readOnly && <tr><td colSpan={7}>
      <form className="qc-ops-form qc-capture-edit" onSubmit={(event) => void save(event)}>
        <label>回合任务<input name="task" defaultValue={episode.task} required maxLength={200} /></label>
        <label>回合备注<input name="note" defaultValue={episode.note ?? ""} maxLength={500} /></label>
        <button className="qc-button qc-primary" type="submit" disabled={busy || !onSave}>保存回合</button>
      </form>
    </td></tr>}
  </>;
}

export function CaptureConsole({
  heading = "离线预览", detail, status, tasks = [], episodes, readOnly = false, ended = false,
  actions, busy = false, problem, notice, singleWrist = false, singleArmObservation = false, handCamera = false, ercsCapture = false,
}: Props) {
  const [task, setTask] = useState("");
  const [datasetKind, setDatasetKind] = useState<CaptureDatasetKind>("observation");
  const [preview, setPreview] = useState(false);
  const online = status?.ok === true && !ended;
  const connected = status?.connected === true && online;
  const recording = !!status && isRecording(status);
  const idle = !!status && isIdle(status);
  const teaching = !!status && isTeaching(status);
  const converting = status?.conversion?.state === "running";
  const conversionDone = status?.conversion?.state === "done";
  const finishing = !!status && isFinalizing(status);
  const available = !!actions && !busy && online;
  const observationOnly = handCamera || ercsCapture || singleArmObservation;
  const teleopReady = status?.teleop?.ready === true;
  const requiresTeleop = ercsCapture && datasetKind === "dual";
  const recordingReady = available && !!status && canRecord(status) && (!observationOnly || !status.problems?.length);
  const cameras = status?.cameras ?? [];
  const wristIds = ["wrist", "left_wrist", "right_wrist"];
  const wristId = wristIds.find((id) => cameras.includes(id)) ?? "wrist";
  const views = ercsCapture ? [
    { id: "head", label: "头部相机" },
    { id: "left_wrist", label: "左腕部相机" },
    { id: "right_wrist", label: "右腕部相机" },
  ] : handCamera ? [
    cameraViews[0],
    { id: "hand", label: "手部相机" },
  ] : singleWrist ? [
    cameraViews[0],
    { id: wristId, label: "腕部相机" },
    ...cameras.filter((id) => id !== "top" && !wristIds.includes(id)).map((id) => ({ id, label: id })),
  ] : [...cameraViews, ...cameras.filter((id) => !cameraViews.some((camera) => camera.id === id))
    .map((id) => ({ id, label: id === "right_wrist" ? "右腕部相机" : id }))];
  const hasFeed = connected && views.some(({ id }) => cameras.includes(id)) && status?.preview_enabled !== false;
  const label = !online ? heading : finishing ? "正在收尾" : conversionDone ? "已转换" :
    status?.mode === "saving" ? "正在保存" : recording ? "录制中" : teaching ? "示教中" :
    connected ? "设备已连接" : "设备未连接";
  const canEdit = available && !!status && canEditCapture(status) && !readOnly;
  const canConvert = (canEdit || (available && !!status?.conversion_supported && canEditCapture(status))) &&
    Boolean(episodes?.some((episode) => !episode.excluded));
  const progress = status?.progress;
  const presets = [...new Set(tasks)];
  const conversion = status?.conversion;
  const conversionLabel = converting ? "进行中" : conversionDone ? "已完成" :
    conversion?.state === "failed" ? "失败" : "未开始";

  return (
    <>
      <section className="qc-panel qc-ops-panel qc-capture-console" aria-label="采集控制">
        <div className="qc-ops-heading">
          <div><h2>采集控制</h2><p className="qc-form-note">{detail || "PiPER X · Orin 采集会话"}</p></div>
          <div className="qc-collection-actions">
            <span className="qc-info-chip" role="status">{label}</span>
            {actions && <button type="button" className="qc-button" onClick={actions.refresh}>刷新状态</button>}
          </div>
        </div>
        {problem && <p className="qc-alert qc-capture-message" role="alert">{problem}</p>}
        {notice && <p className="qc-capture-message qc-collection-success" role="status">{notice}</p>}
        {!!status?.problems?.length && <div className="qc-alert qc-capture-message">
          <strong>启动体检</strong>
          <ul>{status.problems.map((issue) => <li key={issue}>{issue}</li>)}</ul>
        </div>}
        {status && <dl className="qc-capture-readouts" aria-label="实时采集指标">
          <div><dt>已录回合</dt><dd>{episodeCount(status) ?? episodes?.length ?? "—"}</dd></div>
          {recording && <div><dt>当前任务</dt><dd>{status.task || "—"}</dd></div>}
          <div><dt>本回合帧数</dt><dd>{status.frames ?? "—"}</dd></div>
          <div><dt>录制时长</dt><dd>{status.elapsed_s != null ? `${status.elapsed_s.toFixed(1)} 秒` : "—"}</dd></div>
          <div><dt>采集帧率</dt><dd>{status.fps ? `${status.fps.toFixed(1)} fps` : "—"}</dd></div>
          <div><dt>控制环频率</dt><dd>{(recording || teaching) && status.loop_hz ? `${status.loop_hz.toFixed(1)} Hz` : "—"}</dd></div>
          <div><dt>间隔抖动 / 最大间隔</dt><dd>{(recording || teaching) && status.loop_jitter_ms != null && status.loop_hz
            ? `${status.loop_jitter_ms.toFixed(1)} / ${status.loop_worst_ms?.toFixed(1) ?? "—"} ms` : "—"}</dd></div>
        </dl>}
        <div className="qc-ops-body qc-capture-work">
          <div className="qc-ops-form qc-capture-commands">
            <h3>录制回合</h3>
            {status?.dataset && <p className="qc-form-note qc-capture-path">当前数据集 · {status.dataset}</p>}
            {presets.length > 0 && <label><span id="qc-capture-preset-label">预置任务</span><select aria-labelledby="qc-capture-preset-label"
              value={presets.includes(task) ? task : ""}
              disabled={recording || !available} onChange={(event) => setTask(event.target.value)}>
              <option value="">选择预置任务</option>
              {presets.map((name) => <option key={name}>{name}</option>)}
            </select></label>}
            {ercsCapture && <label>采集模式
              <select value={datasetKind} disabled={recording || finishing || busy}
                onChange={(event) => setDatasetKind(event.target.value === "dual" ? "dual" : "observation")}>
                <option value="observation">观测采集</option>
                <option value="dual">遥操作采集</option>
              </select>
            </label>}
            {requiresTeleop && <p className="qc-form-note">{teleopReady
              ? "AGX 遥操作已就绪，将记录实际下发的动作。"
              : "请在 AGX 原操作台启动遥操作，等状态到 RUNNING 后再开始录制。"}</p>}
            <label>本回合任务<input value={task} maxLength={200} disabled={recording || !actions}
              onChange={(event) => setTask(event.target.value)} placeholder="输入或选择任务"/></label>
            <div className="qc-collection-actions">
              <button type="button" className="qc-button" disabled={!available || !status || connected ||
                !canEditCapture(status) || !!status.problems?.length} onClick={actions?.connect}>连接设备</button>
              <button type="button" className="qc-button" disabled={!available || !status || !canDisconnect(status)}
                onClick={actions?.disconnect}>断开设备</button>
              {!observationOnly && <><button type="button" className="qc-button" disabled={!recordingReady || !idle} onClick={actions?.startTeaching}>开始示教</button>
              <button type="button" className="qc-button" disabled={!available || !teaching || finishing} onClick={actions?.stopTeaching}>结束示教</button>
              {typeof status?.preview_enabled === "boolean" && <button type="button" className="qc-button qc-capture-pause"
                disabled={!available || finishing || !connected || (!recording && !teaching)}
                onClick={actions?.pause}>暂停跟随</button>}</>}
            </div>
            {!observationOnly && typeof status?.preview_enabled === "boolean" && <p className="qc-form-note">暂停跟随时，从臂保持力矩，当前录制由服务保存。</p>}
            <div className="qc-collection-actions">
              <button type="button" className="qc-button qc-primary" disabled={!recordingReady || !(idle || teaching) || !task.trim() || (requiresTeleop && !teleopReady)}
                onClick={() => actions?.start(task.trim(), ercsCapture ? datasetKind : undefined)}>开始录制</button>
              <button type="button" className="qc-button qc-primary" disabled={!available || !recording || finishing}
                onClick={() => actions?.stop(true)}>结束并保存</button>
              <button type="button" className="qc-button" disabled={!available || !recording || finishing}
                onClick={() => actions?.stop(false)}>丢弃本回合</button>
            </div>
          </div>
          <div>
            <div className="qc-capture-camera-head">
              <h3>相机预览</h3>
              <div className="qc-collection-actions">
                <button type="button" className="qc-button" disabled={!hasFeed || !actions} onClick={() => setPreview(!preview)}>
                  {preview && hasFeed ? "关闭预览" : "打开预览"}
                </button>
                {typeof status?.preview_enabled === "boolean" && <button type="button" className="qc-button"
                  disabled={!available || !connected || finishing} onClick={() => {
                    const enabled = !status.preview_enabled;
                    if (enabled || window.confirm("关闭服务端预览将影响所有查看此 Orin 的浏览器。确认继续？")) {
                      if (enabled) setPreview(true);
                      actions?.setPreview(enabled);
                    }
                  }}>{status.preview_enabled ? "关闭服务端预览" : "开启服务端预览"}</button>}
              </div>
            </div>
            {status?.imu && <p className="qc-form-note">IMU ·
              加速度 {status.imu.accel?.map((value) => value.toFixed(2)).join(" / ") ?? "等待反馈"} m/s² ·
              角速度 {status.imu.gyro?.map((value) => value.toFixed(3)).join(" / ") ?? "等待反馈"} rad/s
            </p>}
            <div className="qc-capture-cameras">
              {views.map((camera) => {
                const streaming = actions && preview && hasFeed && cameras.includes(camera.id);
                return <div className="qc-camera" key={camera.id}>
                  <div className="qc-camera-view">
                    {streaming ? <img src={actions.streamUrl(camera.id)} alt={`${camera.label}实时画面`}/> : <>
                      <Icon name="video" size={23}/><span>{!connected ? "等待设备连接" :
                        !cameras.includes(camera.id) ? "此视角暂不可用" :
                        status?.preview_enabled === false ? "服务端预览已关闭" : "本页预览未开启"}</span>
                    </>}
                  </div>
                  <strong>{camera.label}</strong>
                </div>;
              })}
            </div>
          </div>
        </div>
      </section>

      <section className="qc-panel qc-ops-panel" id="capture-episodes" aria-label="已录回合">
        <div className="qc-ops-heading">
          <div><h2>已录回合</h2><p className="qc-form-note">{episodes ? `${episodes.length} 条 · 回合编号以当前采集列表为准` : "采集服务提供回合列表和备注。"}</p></div>
          {actions && <button type="button" className="qc-button" onClick={actions.refresh}>刷新列表</button>}
        </div>
        {readOnly && <p className="qc-ops-note">{handCamera ? "每个已保存回合包含手部图像和同一时间轴上的单臂、灵巧手反馈。" : "当前入口提供只读回合列表。"}</p>}
        {episodes?.length ? <div className="qc-ops-table-wrap" tabIndex={0} role="region" aria-label="采集回合列表">
          <table className={readOnly ? "qc-ops-table qc-capture-readonly" : "qc-ops-table"}>
            <thead><tr>{["回合", "任务", "帧数", "时长", ...(readOnly ? [] : ["转换选择", "备注", "操作"])]
              .map((field) => <th key={field} scope="col">{field}</th>)}</tr></thead>
            <tbody>{episodes.map((episode) => <EpisodeRow key={JSON.stringify([status?.dataset, episode.index, episode.saved_at])}
              episode={episode} reviewLink={handCamera && actions ? "/data-review/ckw?" + new URLSearchParams({
                episode: String(episode.index), ...(episode.saved_at ? { saved: episode.saved_at } : {}),
              }) : undefined}
              onSave={canEdit ? actions?.saveEpisode : undefined} busy={busy} readOnly={readOnly} />)}</tbody>
          </table>
        </div> : <p className="qc-ops-note">{episodes ? "当前采集会话暂无回合。" : "暂无已连接的采集会话记录。"}</p>}
      </section>

      {!observationOnly && <section className="qc-panel qc-ops-panel" aria-label="转换和收尾">
        <div className="qc-ops-heading">
          <h2>转换和收尾</h2>
          <div className="qc-collection-actions">
            <button type="button" className="qc-button" disabled={!canConvert} onClick={actions?.convert}>转换数据集</button>
            {progress && <button type="button" className="qc-button" disabled={!available || !status || !canQuit(status)}
              onClick={actions?.quit}>收尾并退出</button>}
          </div>
        </div>
        <div className="qc-ops-body qc-capture-conversion">
          <p>转换状态 · {conversionLabel}{converting && typeof conversion?.progress === "number" ?
            ` · ${Math.round(conversion.progress * 100)}%` : ""}</p>
          {conversion?.message && <p className="qc-form-note">{conversion.message}</p>}
          {conversion?.output && <p className="qc-capture-path">转换输出 · {conversion.output}</p>}
          {conversionDone && status?.next_batch_ready && <p className="qc-form-note">
            {integrated() ? "采集端已完成转换，请核对共享入库状态。" : "已登记到数据总库。重新连接设备即可开始下一批。"}
            {conversion?.batch && <> <a href={`/#/data-review?batch=${encodeURIComponent(conversion.batch)}`}>{integrated() ? "查看本批与共享任务" : "打开本批审核"}</a></>}
          </p>}
          {conversionDone && !status?.next_batch_ready && <p className="qc-form-note">本次采集已收尾。重新录制前需要重启采集服务。</p>}
          {progress?.active && <div className="qc-capture-progress">
            <p>{progress.phase || "收尾处理中"}{progress.detail && ` · ${progress.detail}`}</p>
            <progress aria-label="采集收尾进度" max={Math.max(1, progress.total ?? 1)} value={progress.done}/>
            <p className="qc-form-note">{progress.done ?? 0} / {progress.total ?? 1}
              {progress.elapsed_s != null && ` · ${progress.elapsed_s.toFixed(1)} 秒`}</p>
          </div>}
        </div>
      </section>}
    </>
  );
}
