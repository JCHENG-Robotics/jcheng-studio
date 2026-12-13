import type { CaptureStatus } from "../../api/types";

export const isRecording = (state: CaptureStatus) => state.recording === true || state.mode === "recording";
export const isIdle = (state: CaptureStatus) => state.connected && state.mode === "idle" && !isRecording(state);
export const isTeaching = (state: CaptureStatus) => state.connected && state.mode === "teleop" && !isRecording(state);
export const isFinalizing = (state: CaptureStatus) => state.mode === "finalizing" ||
  state.conversion?.state === "running" || (state.progress?.active === true && state.progress.phase !== "完成");
export const isQuiescent = (state: CaptureStatus) => isIdle(state) ||
  (!state.connected && state.mode === "disconnected" && !isRecording(state));
export const canEditCapture = (state: CaptureStatus) => isQuiescent(state) &&
  !isFinalizing(state) && (state.conversion?.state !== "done" || state.next_batch_ready === true);
export const canRecord = (state: CaptureStatus) => !isFinalizing(state) &&
  state.conversion?.state !== "failed" && (state.conversion?.state !== "done" || state.next_batch_ready === true);
export const canDisconnect = (state: CaptureStatus) => !isFinalizing(state) &&
  (isIdle(state) || (state.connected && state.mode === "converted"));
export const canQuit = (state: CaptureStatus) => !isFinalizing(state) &&
  (isQuiescent(state) || (state.mode === "converted" && !isRecording(state)));

export const episodeCount = (state: CaptureStatus) => state.episode_count ?? state.episode_index ??
  (Array.isArray(state.episodes) ? state.episodes.length : state.episodes);
