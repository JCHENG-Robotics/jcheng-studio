import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { captureApi, ApiError } from "../api/client";
import type { CaptureEpisode, CaptureEpisodesPayload, CaptureStatus } from "../api/types";
import { CaptureConsole } from "../features/dataset-qc/CaptureConsole";
import {
  canDisconnect, canEditCapture, canQuit, canRecord, episodeCount, isFinalizing, isIdle,
  isRecording, isTeaching,
} from "../features/dataset-qc/captureState";

interface PendingAction {
  expected: (state: CaptureStatus, before: CaptureStatus) => boolean;
  before: CaptureStatus;
  deadline: number;
  done: string;
}

function sameEpisode(left: CaptureEpisode, right: CaptureEpisode) {
  return left.index === right.index && left.saved_at === right.saved_at && left.frames === right.frames &&
    left.duration_s === right.duration_s && left.task === right.task && left.note === right.note && left.excluded === right.excluded;
}

function describeError(error: unknown) {
  return error instanceof ApiError ? `${error.code} · ${error.message}` :
    error instanceof Error ? error.message : "采集服务未返回可用结果。";
}

export function OrinCaptureSession({ target, label }: { target?: string; label?: string }) {
  const api = useMemo(() => captureApi(target), [target]);
  const [status, setStatus] = useState<CaptureStatus>();
  const [sessionEnded, setSessionEnded] = useState(false);
  const [episodes, setEpisodes] = useState<CaptureEpisodesPayload>();
  const [tasks, setTasks] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [pending, setPending] = useState(false);
  const [waiting, setWaiting] = useState(true);
  const [readProblem, setReadProblem] = useState("");
  const [listProblem, setListProblem] = useState("");
  const [actionProblem, setActionProblem] = useState("");
  const [notice, setNotice] = useState("");
  const mounted = useRef(false);
  const reading = useRef<Promise<CaptureStatus | undefined> | null>(null);
  const writing = useRef(false);
  const lastStatus = useRef<CaptureStatus>();
  const finalizedStatus = useRef<CaptureStatus>();
  const listRevision = useRef(0);
  const pendingAction = useRef<PendingAction>();
  const closing = useRef<"requested" | "finalized" | "offline">();
  const closeRequest = useRef<{ deadline: number; previousError?: string | null }>();

  const loadLists = useCallback(async () => {
    const revision = ++listRevision.current;
    const [taskList, episodeList] = await Promise.allSettled([api.captureTasks(), api.captureEpisodes(true)]);
    if (!mounted.current || revision !== listRevision.current) return;
    const validTasks = taskList.status === "fulfilled" && Array.isArray(taskList.value?.tasks);
    const validEpisodes = episodeList.status === "fulfilled" && episodeList.value?.ok === true &&
      Array.isArray(episodeList.value.episodes);
    setTasks(validTasks ? taskList.value.tasks : []);
    setEpisodes(validEpisodes ? episodeList.value : undefined);
    setListProblem(validTasks && validEpisodes ? "" : "部分任务或回合明细暂不可用，请刷新。");
  }, [api]);

  const fetchStatus = useCallback(async () => {
    if (reading.current) return reading.current;
    const request = (async () => {
      try {
        const health = await api.captureStatus();
        if (!mounted.current) return undefined;
        if (!health?.ok || typeof health.connected !== "boolean" || typeof health.mode !== "string") {
          throw new Error("采集服务状态格式无效。");
        }
        const previous = lastStatus.current;
        lastStatus.current = health;
        setStatus(health);
        setSessionEnded(false);
        setReadProblem("");
        if (closing.current === "offline") {
          closing.current = undefined;
          setNotice("");
        }
        if (closing.current === "requested" && health.mode === "disconnected" &&
            health.progress?.phase === "完成" && health.conversion?.state !== "running") {
          closing.current = "finalized";
          finalizedStatus.current = health;
          setNotice("收尾已完成，等待服务退出。");
        } else if (closing.current === "requested" && !isFinalizing(health) && closeRequest.current &&
            ((health.error && health.error !== closeRequest.current.previousError) ||
              Date.now() >= closeRequest.current.deadline)) {
          closing.current = undefined;
          setNotice("");
          if (!health.error) setActionProblem("服务尚未确认收尾结果，请核对当前状态。");
        }
        const action = pendingAction.current;
        if (action) {
          const changedError = health.error && health.error !== action.before.error;
          const completed = action.expected(health, action.before);
          if (changedError || completed || Date.now() >= action.deadline) {
            pendingAction.current = undefined;
            setPending(false);
            setNotice(completed && !changedError ? action.done : "");
            if (!completed && !changedError) setActionProblem("服务尚未确认操作结果，请核对当前状态。");
          }
        }
        if (!previous || previous.dataset !== health.dataset || episodeCount(previous) !== episodeCount(health)) {
          if (previous?.dataset !== health.dataset) setEpisodes(undefined);
          void loadLists();
        }
        return health;
      } catch (error) {
        if (mounted.current) {
          setStatus(undefined);
          if (closing.current === "finalized" || closing.current === "offline") {
            closing.current = "offline";
            lastStatus.current = undefined;
            setSessionEnded(true);
            setNotice("收尾已完成，采集服务已离线。");
          } else {
            ++listRevision.current;
            lastStatus.current = undefined;
            setEpisodes(undefined);
            setTasks([]);
            setListProblem("");
            const message = closing.current === "requested" ? "连接中断，收尾结果尚未确认。" :
              "采集服务当前不可用。检查所选主机的录制服务和 Studio 转发后刷新。";
            setReadProblem(`${message} ${describeError(error)}`);
          }
        }
        return undefined;
      } finally {
        if (mounted.current) setWaiting(false);
      }
    })().finally(() => { reading.current = null; });
    reading.current = request;
    return request;
  }, [api, loadLists]);

  useEffect(() => {
    mounted.current = true;
    void fetchStatus();
    const interval = window.setInterval(() => void fetchStatus(), 1000);
    return () => {
      mounted.current = false;
      window.clearInterval(interval);
    };
  }, [fetchStatus]);

  async function refresh() {
    setActionProblem("");
    if (await fetchStatus()) void loadLists();
  }

  async function send(
    action: () => Promise<unknown>,
    submitted: string,
    allowed: (state: CaptureStatus) => boolean,
    expected?: PendingAction["expected"],
    onAccepted?: (before: CaptureStatus) => void,
  ) {
    if (writing.current || pendingAction.current || closing.current || !status?.ok) return false;
    writing.current = true;
    setBusy(true);
    setActionProblem("");
    setNotice("");
    try {
      const before = await fetchStatus();
      if (!mounted.current) return false;
      if (!before || !allowed(before)) throw new Error("采集状态已变化，请查看最新状态后重试。");
      const response = await action();
      if (response && typeof response === "object" && "ok" in response && response.ok !== true) {
        throw new Error("error" in response && typeof response.error === "string" ?
          response.error : "采集服务拒绝了本次操作。");
      }
      if (!mounted.current) return false;
      onAccepted?.(before);
      if (expected) {
        pendingAction.current = { expected, before, deadline: Date.now() + (target === "titan-agx" ? 200000 : 30000), done: submitted };
        setPending(true);
        setNotice("请求已发送，等待采集服务确认。");
      } else {
        setNotice(submitted);
      }
      await fetchStatus();
      return true;
    } catch (error) {
      if (mounted.current) {
        setActionProblem(describeError(error));
        await fetchStatus();
      }
      return false;
    } finally {
      writing.current = false;
      if (mounted.current) setBusy(false);
    }
  }

  const observationOnly = target === "orin-ckw" || target === "titan-agx" || target === "orin-ti5robot";
  return <CaptureConsole ercsCapture={target === "titan-agx"} singleArmObservation={target === "orin-ti5robot"} singleWrist={target === "thor" || target === "orin-ti5robot"} handCamera={target === "orin-ckw"}
    detail={target === "orin-ckw" ? "本机 · ckw · PiPER 单臂 + 灵巧手" : label ? `采集主机 · ${label}` : undefined} heading={waiting ? "正在读取采集状态" :
    sessionEnded ? "收尾已完成" : "采集服务当前不可用"}
    status={sessionEnded ? finalizedStatus.current : status} ended={sessionEnded} tasks={tasks} episodes={episodes?.episodes} readOnly={episodes?.editable === false}
    busy={busy || pending || !!closing.current} problem={actionProblem || readProblem || status?.error || listProblem}
    notice={notice} actions={{
      refresh,
      connect: () => {
        if (observationOnly || window.confirm("连接设备会使能从臂并可能产生运动。确认本次采集已获现场授权、工作区清空后继续。")) {
          void send(api.captureConnect, "采集设备已连接。", (state) =>
            !state.connected && canEditCapture(state) && !state.problems?.length, isIdle);
        }
      },
      disconnect: () => {
        if (observationOnly || window.confirm("断开采集会话后，从臂可能仍保持力矩。确认断开？")) {
          void send(api.captureDisconnect, "采集设备已断开。", canDisconnect, (next) => !next.connected);
        }
      },
      startTeaching: () => {
        if (window.confirm("开始示教后从臂会跟随主臂。请确认现场允许本次操作。")) {
          void send(api.captureTeleopStart, "已开始示教。", (state) => isIdle(state) && canRecord(state), isTeaching);
        }
      },
      stopTeaching: () => void send(api.captureTeleopStop, "示教已结束。", isTeaching, isIdle),
      pause: () => void send(api.capturePause, "已暂停跟随。", (state) =>
        state.connected && (isRecording(state) || isTeaching(state)) && !isFinalizing(state), isIdle),
      start: (task, datasetKind) => {
        if (observationOnly || window.confirm("开始录制可能启动主从臂跟随。确认现场允许后继续。")) {
          void send(() => api.captureStartEpisode(task, datasetKind), "已开始录制。", (state) =>
            (isIdle(state) || isTeaching(state)) && canRecord(state) &&
            (datasetKind !== "dual" || state.teleop?.ready === true), isRecording);
        }
      },
      stop: (save) => {
        if (save || window.confirm("丢弃当前录制中的回合？")) {
          void send(() => api.captureStopEpisode(save), save ? "回合已保存。" : "本回合已丢弃。", isRecording,
            (next, before) => !isRecording(next) && next.mode !== "saving" &&
              (!save || episodeCount(before) == null || episodeCount(next) == null ||
                (episodeCount(next) ?? 0) > (episodeCount(before) ?? 0)));
        }
      },
      saveEpisode: (original, patch) => send(async () => {
        const latest = await api.captureEpisodes();
        if (!latest?.ok || latest.editable === false || !latest.episodes.some((episode) => sameEpisode(original, episode))) {
          throw new Error("回合列表已变化，请核对最新记录后重试。");
        }
        return api.capturePatchEpisode(original.index, patch);
      }, "回合已更新。", (state) => canEditCapture(state) && state.dataset === status?.dataset, undefined,
      () => void loadLists()),
      convert: () => {
        if (window.confirm(target === "thor" ? "转换会断开当前采集设备、编码所有已保存回合，并登记到数据总库。确认继续？" :
            "转换会收尾当前采集会话，并按排除标记生成训练数据集。确认继续？")) {
          void send(async () => {
            const latest = await api.captureEpisodes();
            if (!latest?.ok || (latest.editable === false && !status?.conversion_supported) ||
                !latest.episodes.some((episode) => !episode.excluded)) {
              throw new Error("没有可转换的回合，请刷新列表。");
            }
            return api.captureConvert();
          }, "转换请求已由服务处理。", (state) => canEditCapture(state) && state.dataset === status?.dataset,
          (next, before) => next.conversion?.state === "running" || next.conversion?.state === "done" ||
            (next.conversion?.state === "failed" && next.conversion?.message !== before.conversion?.message));
        }
      },
      quit: () => {
        if (window.confirm("收尾并停止当前主机的采集服务？服务会按启动配置处理素材，重新采集前需要重新启动服务。")) {
          void send(api.captureQuit, "正在等待收尾进度。", canQuit, undefined, (before) => {
            closing.current = "requested";
            closeRequest.current = { previousError: before.error, deadline: Date.now() + 30000 };
          });
        }
      },
      setPreview: (enabled) => void send(() => api.captureSetPreview(enabled),
        enabled ? "服务端预览已开启。" : "服务端预览已关闭。", (state) =>
          state.connected && typeof state.preview_enabled === "boolean" && !isFinalizing(state),
        (next) => next.preview_enabled === enabled),
      streamUrl: api.captureStreamUrl,
    }}/>
}
