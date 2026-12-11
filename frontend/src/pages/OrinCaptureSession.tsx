import { useCallback, useEffect, useRef, useState } from "react";
import { api, ApiError } from "../api/client";
import type { CaptureEpisode, CaptureStatus } from "../api/types";
import { CaptureConsole } from "../features/dataset-qc/CaptureConsole";

const isRecording = (state: CaptureStatus) => state.recording === true || state.mode === "recording";
const isIdle = (state: CaptureStatus) => state.connected && state.mode === "idle" && !isRecording(state);
const isTeaching = (state: CaptureStatus) => state.connected && state.mode === "teleop" && !isRecording(state);
const canFinalize = (state: CaptureStatus) => (isIdle(state) || !state.connected && !isRecording(state)) &&
  state.mode !== "finalizing" && state.conversion?.state !== "running" && state.conversion?.state !== "done";

function sameEpisode(left: CaptureEpisode, right: CaptureEpisode) {
  return left.index === right.index && left.saved_at === right.saved_at && left.frames === right.frames &&
    left.task === right.task && left.note === right.note && left.excluded === right.excluded;
}

function describeError(error: unknown) {
  return error instanceof ApiError ? `${error.code} · ${error.message}` :
    error instanceof Error ? error.message : "采集服务未返回可用结果。";
}

export function OrinCaptureSession() {
  const [status, setStatus] = useState<CaptureStatus>();
  const [episodes, setEpisodes] = useState<CaptureEpisode[]>();
  const [tasks, setTasks] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [pending, setPending] = useState(false);
  const [waiting, setWaiting] = useState(true);
  const [readProblem, setReadProblem] = useState("");
  const [actionProblem, setActionProblem] = useState("");
  const [notice, setNotice] = useState("");
  const mounted = useRef(false);
  const reading = useRef<Promise<CaptureStatus | undefined> | null>(null);
  const writing = useRef(false);
  const pendingStatus = useRef<((state: CaptureStatus) => boolean) | null>(null);

  const fetchCapture = useCallback(async () => {
    if (reading.current) return reading.current;
    const request = Promise.allSettled([api.captureStatus(), api.captureTasks(), api.captureEpisodes()])
      .then(([current, taskList, episodeList]) => {
        if (!mounted.current) return undefined;
        const health = current.status === "fulfilled" && current.value?.ok === true ? current.value : undefined;
        setWaiting(false);
        setStatus(health);
        if (health && pendingStatus.current?.(health)) {
          pendingStatus.current = null;
          setPending(false);
          setNotice("采集状态已更新。");
        }
        if (!health) {
          setEpisodes(undefined);
          setTasks([]);
          setReadProblem("采集服务当前不可用。检查 Orin 服务和 Studio 转发后刷新。");
          return undefined;
        }
        const validTasks = taskList.status === "fulfilled" && Array.isArray(taskList.value?.tasks);
        const validEpisodes = episodeList.status === "fulfilled" && Array.isArray(episodeList.value?.episodes);
        setTasks(validTasks ? taskList.value.tasks : []);
        setEpisodes(validEpisodes ? episodeList.value.episodes : undefined);
        setReadProblem(validTasks && validEpisodes ? "" : "部分任务或回合明细暂不可用。");
        return health;
      }).finally(() => { reading.current = null; });
    reading.current = request;
    return request;
  }, []);

  useEffect(() => {
    mounted.current = true;
    void fetchCapture();
    const interval = window.setInterval(() => {
      if (!writing.current) void fetchCapture();
    }, 3000);
    return () => {
      mounted.current = false;
      window.clearInterval(interval);
    };
  }, [fetchCapture]);

  async function send(
    action: () => Promise<unknown>,
    submitted: string,
    allowed: (state: CaptureStatus) => boolean,
    expected?: (state: CaptureStatus) => boolean,
  ) {
    if (writing.current || pendingStatus.current || !status?.ok) return false;
    writing.current = true;
    setBusy(true); setActionProblem(""); setNotice("");
    try {
      const before = await fetchCapture();
      if (!mounted.current) return false;
      if (!before || !allowed(before)) throw new Error("采集状态已变化，请查看最新状态后重试。");
      const response = await action();
      if (response && typeof response === "object" && "ok" in response && response.ok === false) {
        throw new Error("采集服务拒绝了本次操作。");
      }
      let next = await fetchCapture();
      for (let i = 0; expected && next && !expected(next) && mounted.current && i < 7; i++) {
        await new Promise<void>((resolve) => window.setTimeout(resolve, 900));
        if (mounted.current) next = await fetchCapture();
      }
      if (!mounted.current) return false;
      if (expected && (!next || !expected(next))) {
        pendingStatus.current = expected;
        setPending(true);
        setNotice(`${submitted}，等待采集服务更新状态。`);
      } else setNotice(submitted);
      return true;
    } catch (error) {
      if (mounted.current) {
        setActionProblem(describeError(error));
        await fetchCapture();
      }
      return false;
    } finally {
      writing.current = false;
      if (mounted.current) setBusy(false);
    }
  }

  function connect() {
    if (window.confirm("连接设备会使能从臂并可能产生运动。确认本次采集已获现场授权、工作区清空后继续。")) {
      void send(api.captureConnect, "连接请求已提交", (state) => !state.connected && canFinalize(state), (next) => next.connected);
    }
  }

  function startTeaching() {
    if (window.confirm("开始示教后从臂会跟随主臂。请确认现场允许本次操作。")) {
      void send(api.captureTeleopStart, "示教请求已提交", isIdle, (next) => next.mode === "teleop");
    }
  }

  function start(task: string) {
    if (window.confirm("开始录制可能启动主从臂跟随。确认现场允许后继续。")) {
      void send(() => api.captureStartEpisode(task), "录制请求已提交", (state) => isIdle(state) || isTeaching(state), isRecording);
    }
  }

  return <CaptureConsole heading={waiting ? "正在读取 Orin 采集状态" : "采集服务当前不可用"}
    status={status} tasks={tasks} episodes={episodes} busy={busy || pending}
    problem={actionProblem || readProblem} notice={notice}
    actions={{
      connect,
      disconnect: () => {
        if (window.confirm("断开采集会话后，从臂可能仍保持力矩。确认断开？")) {
          void send(api.captureDisconnect, "断开请求已提交", isIdle, (next) => !next.connected);
        }
      },
      startTeaching,
      stopTeaching: () => void send(api.captureTeleopStop, "示教结束请求已提交", isTeaching, (next) => next.mode !== "teleop" && !isRecording(next)),
      start,
      stop: (save) => {
        if (save || window.confirm("丢弃当前录制中的回合？")) {
          void send(() => api.captureStopEpisode(save), save ? "保存请求已提交" : "丢弃请求已提交", isRecording, (next) => !isRecording(next));
        }
      },
      saveEpisode: (original, patch) => send(async () => {
        const latest = await api.captureEpisodes();
        if (!latest?.episodes?.some((episode) => sameEpisode(original, episode))) {
          throw new Error("回合列表已变化，请核对最新记录后重试。");
        }
        return api.capturePatchEpisode(original.index, patch);
      }, "修改请求已提交", canFinalize),
      convert: () => {
        if (window.confirm("转换会收尾当前采集会话，并按排除标记生成训练数据集。确认继续？")) {
          void send(api.captureConvert, "转换请求已提交", canFinalize, (next) =>
            next.conversion?.state === "running" || next.conversion?.state === "done" || next.conversion?.state === "failed");
        }
      },
      streamUrl: api.captureStreamUrl,
      refresh: () => { setActionProblem(""); void fetchCapture(); },
    }}/>
}
