import { z } from "zod";

export const PCP_CAPTURE_PROFILE = "pcp-tray-source";
export const PCP_SOURCE_FPS = 30;
export const PCP_CAMERA_IDS = ["top", "left_wrist"] as const;
export const PCP_AUDIT_LIMIT = 256 * 1024;

const count = z.number().int().nonnegative();
const sha256 = z.string().regex(/^[a-f0-9]{64}$/);
export const pcpSourceAuditSchema = z.object({
  schema: z.literal("pcp.lab.source-audit.v1"),
  dataset: z.string().trim().min(1).max(240),
  raw_manifest_sha256: sha256,
  codebase_version: z.string(),
  episodes: count,
  indexed_rows: count,
  fps: z.number().int().positive(),
  video_features: z.array(z.string()).max(32),
  fully_decoded_files: count,
  structural_q0: z.record(z.string(), count),
  ok: z.boolean(),
});

export type PcpSourceAudit = z.infer<typeof pcpSourceAuditSchema>;

export function missingPcpCameras(cameras: readonly string[] = []) {
  return PCP_CAMERA_IDS.filter((camera) => !cameras.includes(camera));
}

export function pcpSourceChecks(audit: PcpSourceAudit) {
  const missingViews = PCP_CAMERA_IDS.filter((camera) => !audit.video_features.includes(`observation.images.${camera}`));
  const episodeChecks = Object.values(audit.structural_q0).reduce((total, checked) => total + checked, 0);
  return {
    layout: audit.codebase_version === "v3.0" && audit.episodes > 0 &&
      audit.indexed_rows >= audit.episodes && audit.ok && audit.structural_q0.PASS === audit.episodes &&
      episodeChecks === audit.episodes,
    cadence: audit.fps === PCP_SOURCE_FPS,
    cameras: missingViews.length === 0 && audit.fully_decoded_files >= PCP_CAMERA_IDS.length,
  };
}

const conversionMethod = z.enum(["r50", "r50_requested_targets", "synthetic"]);
export const pcpConversionReportSchema = z.object({
  status: z.literal("PASS"),
  mode: conversionMethod,
  method: z.object({
    mode: conversionMethod,
    source_action_provenance: z.enum(["issued_absolute_joint_target", "requested_absolute_joint_target"]),
  }),
  raw_manifest_sha256: sha256,
  split_sha256: sha256,
  config_sha256: sha256,
  source_fps: z.literal(PCP_SOURCE_FPS),
  target_fps: z.literal(15),
  episodes: z.number().int().positive(),
  frames: z.number().int().positive(),
  official_episodes_fully_read: z.number().int().positive(),
  official_loader_action_provenance_literal: z.literal("stored_target"),
  streams: z.array(z.string()).max(32),
}).refine((report) =>
  report.mode === report.method.mode &&
  report.official_episodes_fully_read === report.episodes &&
  report.frames >= report.episodes &&
  (report.mode === "synthetic" || report.episodes === 50) &&
  report.method.source_action_provenance ===
    (report.mode === "r50_requested_targets" ? "requested_absolute_joint_target" : "issued_absolute_joint_target") &&
  ["state", "action", "head_camera", "wrist_1_camera"].every((stream) => report.streams.includes(stream)),
);

export type PcpConversionReport = z.infer<typeof pcpConversionReportSchema>;
