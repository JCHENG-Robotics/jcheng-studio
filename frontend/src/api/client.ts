import { z } from "zod";
import { contextHeaders, contextQuery, isAbortError, readSignal } from "./context";
import type {
  ActiveDeviceResult,
  AuthStatus,
  BuildInfo,
  CameraReference,
  CameraReferenceList,
  CapabilitiesPayload,
  CaptureDatasetKind,
  CaptureEpisodePayload,
  CaptureEpisodesPayload,
  CaptureStatus,
  CaptureTasks,
  CommandRecord,
  ConsoleCatalogPayload,
  PiperOperation,
  PiperOperationList,
  PiperReplayExecuteResult,
  PiperReplayStatus,
  PiperReplayTrajectories,
  PiperReplayTrajectorySummary,
  PiperReplayValidation,
  ConnectionReport,
  DeviceCatalogPayload,
  DeviceDetailPayload,
  DataCollectionPayload,
  Diagnostics,
  EventRecord,
  EventsPayload,
  ExperimentDetail,
  ExperimentList,
  GatewayV1Status,
  GatewayV1StreamStatus,
  Lease,
  MotionPresetList,
  Peripherals,
  PreviewProfile,
  PreviewResult,
  ProbeResult,
  RobotState,
  SafetyReport,
  SessionAnalysis,
  SessionAnalysisExport,
  SessionExport,
  SessionIntentResult,
  SessionRecord,
  SessionSummary,
  StopResult,
  SystemStopResult,
  TargetPayload,
  TaskPlan,
  TaskVerify,
  TeleopStatusProbe,
  TrajectoryList,
  TrajectoryRecord,
  TrajectoryRecompute,
  VisualSnapshot,
} from "./types";

const API_BASE = (import.meta.env.VITE_API_BASE ?? "").replace(/\/$/, "");

export class ApiError extends Error {
  code: string;
  status: number;
  details: Record<string, unknown>;

  constructor(code: string, message: string, status = 0, details: Record<string, unknown> = {}) {
    super(message);
    this.name = "ApiError";
    this.code = code;
    this.status = status;
    this.details = details;
  }
}

const JointSchema = z
  .object({
    name: z.string(),
    truth: z.string(),
    validity: z.string(),
    target_rad: z.number().nullable(),
    position_rad: z.number().nullable(),
  })
  .passthrough();

const RobotStateSchema = z
  .object({
    robot_id: z.string(),
    mode: z.enum(["mock", "hardware"]),
    connection_state: z.string(),
    source_label: z.enum(["LIVE", "SIMULATION", "REPLAY"]),
    joints: z.array(JointSchema),
    faults: z.array(z.object({ level: z.string(), code: z.string() }).passthrough()),
    capabilities: z.object({ hardware_motion: z.boolean() }).passthrough(),
    mapping_version: z.string(),
  })
  .passthrough();

const EventSchema = z
  .object({
    seq: z.number(),
    event_id: z.string(),
    stage: z.string(),
    wall_time: z.string(),
    source: z.string(),
    result: z.string(),
  })
  .passthrough();

const EventsPayloadSchema = z
  .object({
    items: z.array(EventSchema),
    last_seq: z.number(),
  })
  .passthrough();

const ErrorEnvelopeSchema = z
  .object({
    error: z.object({
      code: z.string(),
      message: z.string(),
      details: z.record(z.string(), z.unknown()).optional(),
    }),
  })
  .passthrough();

async function request<T>(path: string, init: RequestInit = {}, deviceScoped = true): Promise<T> {
  const headers = new Headers(init.headers);
  if (init.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  for (const [name, value] of Object.entries(deviceScoped ? contextHeaders() : {})) {
    if (!headers.has(name)) {
      headers.set(name, value);
    }
  }
  const method = (init.method ?? "GET").toUpperCase();
  const signal = init.signal ?? (deviceScoped && method === "GET" ? readSignal() : undefined);
  const response = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers,
    signal,
    credentials: "same-origin",
  });
  const text = await response.text();
  let payload: unknown = null;
  if (text) {
    try {
      payload = JSON.parse(text);
    } catch {
      payload = text;
    }
  }
  if (!response.ok) {
    const parsed = ErrorEnvelopeSchema.safeParse(payload);
    if (parsed.success) {
      const code = parsed.data.error.code;
      if (response.status === 401) {
        window.dispatchEvent(new CustomEvent("studio:auth-required"));
      }
      if (code === "DEVICE_CONTEXT_CHANGED" || code === "DEVICE_CONTEXT_REQUIRED") {
        window.dispatchEvent(
          new CustomEvent("studio:device-context-rejected", {
            detail: parsed.data.error.details ?? {},
          }),
        );
      }
      throw new ApiError(
        code,
        parsed.data.error.message,
        response.status,
        parsed.data.error.details ?? {},
      );
    }
    throw new ApiError("HTTP_ERROR", `request failed with HTTP ${response.status}`, response.status, {
      body: payload,
    });
  }
  return payload as T;
}

function parseRobotState(payload: unknown): RobotState {
  const parsed = RobotStateSchema.safeParse(payload);
  if (!parsed.success) {
    throw new ApiError("CONTRACT_ERROR", "robot state failed schema validation", 0, {
      issues: parsed.error.issues,
    });
  }
  return parsed.data as unknown as RobotState;
}

function parseEvents(payload: unknown): EventsPayload {
  const parsed = EventsPayloadSchema.safeParse(payload);
  if (!parsed.success) {
    throw new ApiError("CONTRACT_ERROR", "events payload failed schema validation", 0, {
      issues: parsed.error.issues,
    });
  }
  return parsed.data as unknown as EventsPayload;
}

function parseEvent(payload: unknown): EventRecord {
  const parsed = EventSchema.safeParse(payload);
  if (!parsed.success) {
    throw new ApiError("CONTRACT_ERROR", "event failed schema validation", 0, {
      issues: parsed.error.issues,
    });
  }
  return parsed.data as unknown as EventRecord;
}

export type AgxReadout = "tasks" | "jobs" | "weights" | "business" | "diagnostics" | "settings";

export interface AgxReadoutData {
  records?: { task_id?: string; job_id?: string; kind?: string; state?: string; updated_at?: string }[];
  fields?: Record<string, string | number | boolean | null>;
  diagnostics?: string[];
}

export type AgxAction = "claim" | "heartbeat" | "release" | "stop"
  | "arm" | "gripper" | "body" | "neck" | "base-translate" | "base-rotate" | "base-stop";

export interface AgxWorkbenchStatus {
  enabled: boolean;
  local_owner: boolean;
  ready: boolean;
  blocking_codes: string[];
  lease_active: boolean | null;
  lease_owned: boolean;
  software_estop: string | null;
  physical_estop: boolean | null;
  domains: Record<string, { level: string; feedback_age_ns: number | null }>;
  joints_rad: Record<string, (number | null)[] | null>;
}

const ThorLinkSchema = z.object({
  state: z.enum(["UP", "DOWN", "UNKNOWN"]),
  rx_packets: z.number().nullable(),
  tx_packets: z.number().nullable(),
  rx_errors: z.number().nullable(),
  tx_errors: z.number().nullable(),
});

const ThorLinksSchema = z.object({
  observed_at: z.string().datetime({ offset: true }),
  links: z.object({
    can_leader1: ThorLinkSchema.optional(),
    can_follower1: ThorLinkSchema.optional(),
  }),
});

export const api = {
  async thorArmLinks() {
    return ThorLinksSchema.parse(await request("/_studio-lan/thor-arm-links", {}, false));
  },
  async state(): Promise<RobotState> {
    return parseRobotState(await request("/api/state"));
  },
  async connection(): Promise<ConnectionReport> {
    return request<ConnectionReport>("/api/connection");
  },
  async safety(params?: { leaseId?: string; sessionId?: string }): Promise<SafetyReport> {
    const query = new URLSearchParams();
    if (params?.leaseId) query.set("lease_id", params.leaseId);
    if (params?.sessionId) query.set("session_id", params.sessionId);
    query.set("require_lease", params?.leaseId ? "true" : "false");
    return request<SafetyReport>(`/api/safety?${query.toString()}`);
  },
  async diagnostics(): Promise<Diagnostics> {
    return request<Diagnostics>("/api/diagnostics");
  },
  async capabilities(): Promise<CapabilitiesPayload> {
    return request<CapabilitiesPayload>("/api/capabilities");
  },
  async devices(): Promise<DeviceCatalogPayload> {
    return request<DeviceCatalogPayload>("/api/devices");
  },
  async dataCollection(): Promise<DataCollectionPayload> {
    return request<DataCollectionPayload>("/api/data-collection");
  },
  async device(deviceId: string): Promise<DeviceDetailPayload> {
    return request<DeviceDetailPayload>(`/api/devices/${encodeURIComponent(deviceId)}`);
  },
  async consoles(): Promise<ConsoleCatalogPayload | null> {
    try {
      return await request<ConsoleCatalogPayload>("/api/consoles");
    } catch (error) {
      if (error instanceof ApiError && error.status === 404) {
        return null;
      }
      throw error;
    }
  },
  async activateDevice(
    deviceId: string,
    confirm = true,
  ): Promise<ActiveDeviceResult> {
    return request<ActiveDeviceResult>("/api/active-device", {
      method: "POST",
      body: JSON.stringify({ device_id: deviceId, confirm }),
    });
  },
  async gatewayV1Status(): Promise<GatewayV1Status> {
    return request<GatewayV1Status>("/api/gateway/v1/status");
  },
  async gatewayV1Stream(): Promise<GatewayV1StreamStatus> {
    return request<GatewayV1StreamStatus>("/api/gateway/v1/stream");
  },
  async sessionCurrent(): Promise<{ session: SessionRecord | null }> {
    return request<{ session: SessionRecord | null }>("/api/session/current");
  },
  async sessionOpen(
    operator: string,
    purpose: string,
  ): Promise<{ session: SessionRecord }> {
    return request<{ session: SessionRecord }>("/api/session/open", {
      method: "POST",
      body: JSON.stringify({ operator, purpose }),
    });
  },
  async sessionAuthorize(
    sessionId: string,
  ): Promise<{ session: SessionRecord }> {
    return request<{ session: SessionRecord }>("/api/session/authorize", {
      method: "POST",
      body: JSON.stringify({ session_id: sessionId }),
    });
  },
  async sessionDegrade(
    sessionId: string,
    reason: string,
  ): Promise<{ session: SessionRecord }> {
    return request<{ session: SessionRecord }>("/api/session/degrade", {
      method: "POST",
      body: JSON.stringify({ session_id: sessionId, reason }),
    });
  },
  async sessionClose(
    sessionId: string,
    reason: string,
  ): Promise<{ session: SessionRecord }> {
    return request<{ session: SessionRecord }>("/api/session/close", {
      method: "POST",
      body: JSON.stringify({ session_id: sessionId, reason }),
    });
  },
  async sessionExport(sessionId: string): Promise<SessionExport> {
    return request<SessionExport>(`/api/session/${sessionId}/export`);
  },
  async sessionList(limit = 20): Promise<{ sessions: SessionSummary[] }> {
    return request<{ sessions: SessionSummary[] }>(
      `/api/session/list?limit=${limit}`,
    );
  },
  async sessionAnalysis(
    sessionId: string,
  ): Promise<{ analysis: SessionAnalysis }> {
    return request<{ analysis: SessionAnalysis }>(
      `/api/session/${sessionId}/analysis`,
    );
  },
  async sessionAnalysisExport(
    sessionId: string,
  ): Promise<SessionAnalysisExport> {
    return request<SessionAnalysisExport>(
      `/api/session/${sessionId}/analysis/export`,
    );
  },
  async sessionIntentJoint(input: {
    session_id: string;
    lease_id?: string;
    holder?: string;
    joint: string;
    target_rad: number;
    duration_s: number;
    max_velocity_rad_s: number;
  }): Promise<SessionIntentResult> {
    return request<SessionIntentResult>("/api/session/intent/joint", {
      method: "POST",
      body: JSON.stringify(input),
    });
  },
  async sessionIntentGripper(input: {
    session_id: string;
    lease_id?: string;
    holder?: string;
    position_rad: number;
    duration_s: number;
    max_velocity_rad_s: number;
  }): Promise<SessionIntentResult> {
    return request<SessionIntentResult>("/api/session/intent/gripper", {
      method: "POST",
      body: JSON.stringify(input),
    });
  },
  async peripherals(): Promise<Peripherals> {
    return request<Peripherals>("/api/peripherals");
  },
  cameraSnapshotUrl(tick: number): string {
    return `${API_BASE}/api/peripherals/camera/snapshot?t=${tick}`;
  },
  auxCameraSnapshotUrl(tick: number): string {
    return `${API_BASE}/api/peripherals/aux-camera/snapshot?t=${tick}`;
  },
  async probe(): Promise<ProbeResult> {
    return request<ProbeResult>("/api/diagnostics/probe", { method: "POST" });
  },
  async acquire(sessionId: string, ttlS?: number): Promise<Lease> {
    return request<Lease>("/api/control/acquire", {
      method: "POST",
      body: JSON.stringify({ session_id: sessionId, ttl_s: ttlS }),
    });
  },
  async heartbeat(leaseId: string, sessionId: string): Promise<Lease> {
    return request<Lease>("/api/control/heartbeat", {
      method: "POST",
      body: JSON.stringify({ lease_id: leaseId, session_id: sessionId }),
    });
  },
  async release(leaseId: string, sessionId: string): Promise<{ released: boolean }> {
    return request<{ released: boolean }>("/api/control/release", {
      method: "POST",
      body: JSON.stringify({ lease_id: leaseId, session_id: sessionId }),
    });
  },
  async preview(
    sessionId: string,
    targets: TargetPayload[],
    options?: { profile?: PreviewProfile; fast?: boolean },
  ): Promise<PreviewResult> {
    return request<PreviewResult>("/api/motion/preview", {
      method: "POST",
      body: JSON.stringify({
        session_id: sessionId,
        targets,
        profile: options?.profile ?? null,
        fast: options?.fast ?? false,
      }),
    });
  },
  async motionPresets(): Promise<MotionPresetList> {
    return request<MotionPresetList>("/api/motion/presets");
  },
  async taskPlan(form?: string | null): Promise<TaskPlan> {
    return request<TaskPlan>("/api/task/plan", {
      method: "POST",
      body: JSON.stringify({ form: form ?? null }),
    });
  },
  async chassisPulse(input: {
    sessionId: string;
    leaseId: string;
    vx: number;
    vy: number;
    duty: number;
    durationS: number;
  }): Promise<{ status: string; verification?: string }> {
    return request("/api/chassis/pulse", {
      method: "POST",
      body: JSON.stringify({
        session_id: input.sessionId,
        lease_id: input.leaseId,
        vx: input.vx,
        vy: input.vy,
        duty: input.duty,
        duration_s: input.durationS,
      }),
    });
  },
  async taskVerify(planId?: string | null): Promise<TaskVerify> {
    return request<TaskVerify>("/api/task/verify", {
      method: "POST",
      body: JSON.stringify({ plan_id: planId ?? null }),
    });
  },
  async execute(input: {
    sessionId: string;
    leaseId: string;
    previewToken: string;
    commandId: string;
    targets: TargetPayload[];
    idempotencyKey: string;
    profile?: PreviewProfile;
    fast?: boolean;
  }): Promise<CommandRecord> {
    return request<CommandRecord>("/api/motion/execute", {
      method: "POST",
      headers: { "Idempotency-Key": input.idempotencyKey },
      body: JSON.stringify({
        session_id: input.sessionId,
        lease_id: input.leaseId,
        preview_token: input.previewToken,
        command_id: input.commandId,
        targets: input.targets,
        profile: input.profile ?? null,
        fast: input.fast ?? false,
      }),
    });
  },
  async stop(input: { sessionId: string; leaseId?: string; commandId?: string }): Promise<StopResult> {
    return request<StopResult>("/api/motion/stop", {
      method: "POST",
      body: JSON.stringify({
        session_id: input.sessionId,
        lease_id: input.leaseId,
        command_id: input.commandId,
      }),
    });
  },
  async teleopStatus(): Promise<TeleopStatusProbe> {
    return request<TeleopStatusProbe>("/api/teleop/status");
  },
  async systemStop(input: {
    operatorId: string;
    reason?: string;
    deviceId?: string;
  }): Promise<SystemStopResult> {
    const path = input.deviceId
      ? `/api/devices/${encodeURIComponent(input.deviceId)}/stop`
      : "/api/teleop/stop";
    return request<SystemStopResult>(path, {
      method: "POST",
      body: JSON.stringify({
        operator_id: input.operatorId,
        reason: input.reason ?? "operator stop from the console",
      }),
    });
  },
  async events(params?: { limit?: number; stage?: string; source?: string; commandId?: string }): Promise<EventsPayload> {
    const query = new URLSearchParams();
    if (params?.limit) query.set("limit", String(params.limit));
    if (params?.stage) query.set("stage", params.stage);
    if (params?.source) query.set("source", params.source);
    if (params?.commandId) query.set("command_id", params.commandId);
    return parseEvents(await request(`/api/events?${query.toString()}`));
  },
  async injectFault(kind: string, joint?: string): Promise<Record<string, unknown>> {
    return request("/api/mock/faults", {
      method: "POST",
      body: JSON.stringify({ kind, joint }),
    });
  },
  async resetMock(): Promise<Record<string, unknown>> {
    return request("/api/mock/reset", { method: "POST" });
  },
  async trajectories(): Promise<TrajectoryList> {
    return request<TrajectoryList>("/api/trajectories");
  },
  async trajectory(id: string): Promise<TrajectoryRecord> {
    return request<TrajectoryRecord>(`/api/trajectories/${encodeURIComponent(id)}`);
  },
  async importTrajectory(dataset: unknown): Promise<TrajectoryRecord> {
    return request<TrajectoryRecord>("/api/trajectories", {
      method: "POST",
      body: JSON.stringify(dataset),
    });
  },
  async demoTrajectory(): Promise<TrajectoryRecord> {
    return request<TrajectoryRecord>("/api/trajectories/demo", { method: "POST" });
  },
  async recomputeTrajectory(id: string): Promise<TrajectoryRecompute> {
    return request<TrajectoryRecompute>(
      `/api/trajectories/${encodeURIComponent(id)}/recompute`,
      { method: "POST" },
    );
  },
  trajectoryExportUrl(id: string, format: "csv" | "json", sample = "feedback"): string {
    const suffix = format === "csv" ? `export.csv?sample=${sample}` : "export.json";
    return `${API_BASE}/api/trajectories/${encodeURIComponent(id)}/${suffix}`;
  },
  async experiments(): Promise<ExperimentList> {
    return request<ExperimentList>("/api/experiments");
  },
  async experiment(id: string): Promise<ExperimentDetail> {
    return request<ExperimentDetail>(`/api/experiments/${encodeURIComponent(id)}`);
  },
  async createExperiment(payload: Record<string, unknown>): Promise<ExperimentDetail> {
    return request<ExperimentDetail>("/api/experiments", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },
  async demoExperiment(): Promise<ExperimentDetail> {
    return request<ExperimentDetail>("/api/experiments/demo", { method: "POST" });
  },
  async recordTrial(
    experimentId: string,
    payload: Record<string, unknown>,
  ): Promise<Record<string, unknown>> {
    return request(`/api/experiments/${encodeURIComponent(experimentId)}/trials`, {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },
  experimentExportUrl(id: string, format: "csv" | "json"): string {
    return `${API_BASE}/api/experiments/${encodeURIComponent(id)}/export.${format}`;
  },
  async visual(): Promise<VisualSnapshot> {
    return request<VisualSnapshot>("/api/visual");
  },
  async cameraReferences(limit = 50): Promise<CameraReferenceList> {
    return request<CameraReferenceList>(`/api/visual/camera-references?limit=${limit}`);
  },
  async saveCameraReference(note: string): Promise<CameraReference> {
    return request<CameraReference>("/api/visual/camera-references", {
      method: "POST",
      body: JSON.stringify({ note }),
    });
  },
  async piperObserverStatus(signal: AbortSignal) {
    return request<import("./types").PiperFeedback>("/api/piper/observer-status", { signal });
  },

  agxReadout(section: AgxReadout, signal: AbortSignal) {
    return request<AgxReadoutData>(`/api/agx/workbench/readouts/${section}`, { signal });
  },

  agxWorkbenchStatus(ui: string, signal: AbortSignal) {
    return request<AgxWorkbenchStatus>("/api/agx/workbench/status", { headers: { "X-ERCS-UI-SESSION": ui }, signal });
  },

  agxWorkbenchAction(action: AgxAction, ui: string, body: Record<string, unknown>, keepalive = false) {
    return request<{ ok: boolean; no_op?: boolean }>(`/api/agx/workbench/actions/${action}`, {
      method: "POST", headers: { "X-ERCS-UI-SESSION": ui }, body: JSON.stringify(body), keepalive,
    });
  },

  async agxOperatorStatus() {
    return request<import("./types").AgxOperatorStatus>("/api/agx/operator-status");
  },

  async agxNrpStatus() {
    return request<import("./types").AgxNrpStatus>("/api/agx/nrp-status");
  },

  async captureTargets() {
    return request<{ targets: { id: string; label: string; configured: boolean }[] }>("/api/capture/targets", {}, false);
  },
  ...captureApi(),
  // PiPER X replay: validate/execute intents forwarded to the system gateway.
  async piperReplayStatus(): Promise<PiperReplayStatus> {
    return request<PiperReplayStatus>("/api/piper/replay/status");
  },
  async piperReplayTrajectories(): Promise<PiperReplayTrajectories> {
    return request<PiperReplayTrajectories>("/api/piper/replay/trajectories");
  },
  async piperReplayImport(document: Record<string, unknown>): Promise<PiperReplayTrajectorySummary> {
    return request<PiperReplayTrajectorySummary>("/api/piper/replay/trajectories", {
      method: "POST",
      body: JSON.stringify(document),
    });
  },
  async piperReplaySmoke(): Promise<PiperReplayTrajectorySummary> {
    return request<PiperReplayTrajectorySummary>("/api/piper/replay/smoke", {
      method: "POST",
    });
  },
  async piperReplayPosePlan(poseId: string): Promise<PiperReplayTrajectorySummary> {
    return request<PiperReplayTrajectorySummary>(
      `/api/piper/replay/poses/${encodeURIComponent(poseId)}/plan`,
      { method: "POST" },
    );
  },
  // The lease pair is optional: without it the backend requests a short-lived
  // system lease for the call. Headless tools may still pass an explicit one.
  async piperReplayValidate(input: {
    trajectoryId: string;
    leaseId?: string;
    holder?: string;
  }): Promise<PiperReplayValidation> {
    return request<PiperReplayValidation>("/api/piper/replay/validate", {
      method: "POST",
      body: JSON.stringify({
        trajectory_id: input.trajectoryId,
        lease_id: input.leaseId ?? "",
        holder: input.holder ?? "",
      }),
    });
  },
  async piperReplayExecute(input: {
    trajectoryId: string;
    leaseId?: string;
    holder?: string;
    previewToken: string;
    confirm: string;
  }): Promise<PiperReplayExecuteResult> {
    return request<PiperReplayExecuteResult>("/api/piper/replay/execute", {
      method: "POST",
      body: JSON.stringify({
        trajectory_id: input.trajectoryId,
        lease_id: input.leaseId ?? "",
        holder: input.holder ?? "",
        preview_token: input.previewToken,
        confirm: input.confirm,
      }),
    });
  },
  async piperReplayOperations(limit = 50): Promise<PiperOperationList> {
    return request<PiperOperationList>(`/api/piper/replay/operations?limit=${limit}`);
  },
  async piperReplayRecover(
    operationId: string,
    input: {
      operator: string;
      note: string;
      evidence: string;
      resolution: "NO_MOTION_OBSERVED" | "MOTION_VERIFIED" | "UNKNOWN_ACCEPTED";
    },
  ): Promise<PiperOperation> {
    return request<PiperOperation>(
      `/api/piper/replay/operations/${encodeURIComponent(operationId)}/recover`,
      { method: "POST", body: JSON.stringify(input) },
    );
  },
  async piperReplayReleaseLease(
    operationId: string,
  ): Promise<{ operation_id: string; released: boolean; reason: string }> {
    return request(
      `/api/piper/replay/operations/${encodeURIComponent(operationId)}/release-lease`,
      { method: "POST" },
    );
  },
  async authStatus(): Promise<AuthStatus> {
    return request<AuthStatus>("/api/auth/status");
  },
  async buildInfo(): Promise<BuildInfo> {
    return request<BuildInfo>("/api/build-info");
  },
  async login(token: string): Promise<{ authenticated: boolean; required?: boolean }> {
    return request("/api/auth/session", {
      method: "POST",
      body: JSON.stringify({ token }),
    });
  },
  async logout(): Promise<{ authenticated: boolean }> {
    return request("/api/auth/logout", { method: "POST" });
  },

  wsUrl(path: string): string {
    const base = API_BASE || window.location.origin;
    const query = contextQuery();
    if (!query) {
      return `${base.replace(/^http/, "ws")}${path}`;
    }
    const separator = path.includes("?") ? "&" : "?";
    return `${base.replace(/^http/, "ws")}${path}${separator}${query}`;
  },
  exportUrl(): string {
    return `${API_BASE}/api/events/export.csv`;
  },
  parseState: parseRobotState,
  parseEvent,
  isAbortError,
};

/** Bind recording reads, writes and video to one capture host. */
export function captureApi(target?: string) {
  const targetPath = (path: string) => target
    ? `${path}${path.includes("?") ? "&" : "?"}target=${encodeURIComponent(target)}`
    : path;
  const captureRequest = <T>(path: string, options?: RequestInit) => request<T>(targetPath(path), options, false);

  return {
    // PiPER capture service (operator side, HTTP only). The Studio relays.
    async captureStatus(): Promise<CaptureStatus> {
      return captureRequest<CaptureStatus>("/api/capture/status");
    },
    async captureTasks(): Promise<CaptureTasks> {
      return captureRequest<CaptureTasks>("/api/capture/tasks");
    },
    async captureEpisodes(allowLegacyStatus = false): Promise<CaptureEpisodesPayload> {
      const query = allowLegacyStatus ? "?allow_legacy_status=true" : "";
      return captureRequest<CaptureEpisodesPayload>(`/api/capture/episodes${query}`);
    },
    async capturePatchEpisode(
      index: number,
      payload: { task?: string; note?: string; excluded?: boolean },
      revision: string,
    ): Promise<CaptureEpisodePayload> {
      return captureRequest<CaptureEpisodePayload>(`/api/capture/episodes/${index}`, {
        method: "PATCH",
        headers: { "If-Match": revision },
        body: JSON.stringify(payload),
      });
    },
    async captureDeleteEpisode(index: number, revision: string): Promise<Record<string, unknown>> {
      return captureRequest(`/api/capture/episodes/${index}`, {
        method: "DELETE",
        headers: { "If-Match": revision },
      });
    },
    async captureStartEpisode(task: string, datasetKind?: CaptureDatasetKind): Promise<Record<string, unknown>> {
      return captureRequest("/api/capture/episode/start", {
        method: "POST",
        body: JSON.stringify({ task, dataset_kind: datasetKind }),
      });
    },
    async captureConnect(): Promise<Record<string, unknown>> {
      return captureRequest("/api/capture/connect", { method: "POST" });
    },
    async captureDisconnect(): Promise<Record<string, unknown>> {
      return captureRequest("/api/capture/disconnect", { method: "POST" });
    },
    async captureStopEpisode(save: boolean): Promise<Record<string, unknown>> {
      return captureRequest("/api/capture/episode/stop", {
        method: "POST",
        body: JSON.stringify({ save }),
      });
    },
    async captureTeleopStart(): Promise<Record<string, unknown>> {
      return captureRequest("/api/capture/teleop/start", { method: "POST" });
    },
    async captureTeleopStop(): Promise<Record<string, unknown>> {
      return captureRequest("/api/capture/teleop/stop", { method: "POST" });
    },
    async captureSetPreview(enabled: boolean): Promise<Record<string, unknown>> {
      return captureRequest("/api/capture/preview", {
        method: "POST",
        body: JSON.stringify({ enabled }),
      });
    },
    async capturePause(): Promise<Record<string, unknown>> {
      return captureRequest("/api/capture/pause", { method: "POST" });
    },
    async captureQuit(): Promise<Record<string, unknown>> {
      return captureRequest("/api/capture/quit", { method: "POST" });
    },
    async captureConvert(): Promise<Record<string, unknown>> {
      return captureRequest("/api/capture/convert", { method: "POST" });
    },
    captureStreamUrl(camera: string): string {
      return `${API_BASE}${targetPath(`/api/capture/stream/${encodeURIComponent(camera)}`)}`;
    },
  };
}
