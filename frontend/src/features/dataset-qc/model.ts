import { z } from "zod";

export const verdictSchema = z.enum(["pass", "pending", "fail"]);
export type Verdict = z.infer<typeof verdictSchema>;

const videoSchema = z.object({
  path: z.string().min(1),
  start: z.number().finite().nonnegative(),
  end: z.number().finite().positive(),
  preview: z.string().regex(/^episode-media\/(?:[a-zA-Z0-9_-]+\/)?[0-9]+-(top|front|wrist|left-wrist|right-wrist)\.mp4$/).optional(),
}).refine((video) => video.start < video.end);

const episodeSchema = z.object({
  id: z.number().int().nonnegative(),
  batchId: z.string().min(1),
  sourceId: z.number().int().nonnegative(),
  frames: z.number().int().nonnegative(),
  technical: z.enum(["pass", "fail", "pending"]),
  verdict: verdictSchema,
  note: z.string(),
  views: z.object({
    top: videoSchema.optional(), wrist: videoSchema.optional(), front: videoSchema.optional(),
    leftWrist: videoSchema.optional(), rightWrist: videoSchema.optional(),
  }),
});

const dedupCountsSchema = z.object({
  registered: z.number().int().nonnegative(),
  independent: z.number().int().nonnegative(),
  duplicates: z.number().int().nonnegative(),
  unresolved: z.number().int().nonnegative(),
});

// Preserve the mapping on import and export. Hash syntax alone cannot verify a recording.
const sha256 = z.string().regex(/^sha256:[a-f0-9]{64}$/);
const angleRange = z.tuple([z.number(), z.number()]).refine(([lo, hi]) => lo < hi);
const axes = z.strictObject({
  order: z.array(z.string()).length(7).refine((names) =>
    names.every((name, i) => name === (i === 6 ? "gripper" : `joint${i + 1}`))),
  units: z.array(z.string()).length(7).refine((units) =>
    units.every((unit, i) => unit === (i === 6 ? "m" : "rad"))),
  deg: z.array(angleRange).length(6),
  gripper_m: z.tuple([z.literal(0), z.number().positive().max(0.1)]),
  sign: z.array(z.literal(1)).length(6),
  offset_rad: z.array(z.literal(0)).length(6),
});

const captureEvidence = z.union([
  z.strictObject({
    schema: z.literal("studio.piper.diagnostic.v1"),
    mode: z.enum(["simulation", "capture"]),
    axes,
    evidence_sha256: sha256,
    missing: z.array(z.string().min(1)),
    training_authorized: z.literal(false),
  }),
  z.strictObject({
    axes,
    mapping_sha256: sha256,
    root_sha256: sha256,
    training_authorized: z.literal(false),
  }),
]);

export const snapshotSchema = z.object({
  schema: z.literal("studio.dataset-qc-preview.v1"),
  dataset: z.object({
    id: z.string().min(1),
    revision: z.string().min(1),
    title: z.string().min(1),
    platform: z.string(),
    scenario: z.string().trim().min(1).optional(),
    scenarioId: z.string().trim().min(1).optional(),
    taskId: z.string().trim().min(1).optional(),
    taskTitle: z.string().trim().min(1).optional(),
    dateLabel: z.string(),
    format: z.string(),
    sample: z.boolean(),
    training: z.enum(["pending", "eligible"]),
    captureEvidence: captureEvidence.optional(),
  }),
  batches: z.array(z.object({ id: z.string().min(1), name: z.string().min(1), timeLabel: z.string(), scenario: z.string().trim().min(1).optional() })),
  episodes: z.array(episodeSchema),
  catalogDedup: z.object({
    totals: dedupCountsSchema,
    scenarios: z.array(dedupCountsSchema.extend({ scenario: z.string(), images: z.number().int().nonnegative() })),
    tasks: z.array(dedupCountsSchema.extend({ scenario: z.string(), task: z.string(), images: z.number().int().nonnegative() })),
  }).optional(),
  reviewMedia: z.record(z.string(), z.object({
    status: z.string(),
    playableEpisodes: z.number().int().nonnegative().optional(),
    page: z.string().regex(/^(index|[a-zA-Z0-9_-]+\.review)\.html$/).optional(),
  })).optional(),
}).superRefine(({ dataset, batches, episodes }, ctx) => {
  const evidence = dataset.captureEvidence;
  if (evidence && (dataset.training !== "pending" ||
      dataset.sample !== ("mode" in evidence && evidence.mode === "simulation"))) {
    ctx.addIssue({ code: z.ZodIssueCode.custom, path: ["dataset", "captureEvidence"],
      message: "采集证据与样例标记或训练资格不一致" });
  }
  const batchIds = new Set(batches.map((batch) => batch.id));
  const episodeIds = new Set(episodes.map((episode) => episode.id));
  if (batchIds.size !== batches.length || episodeIds.size !== episodes.length ||
      episodes.some((episode) => !batchIds.has(episode.batchId))) {
    ctx.addIssue({ code: z.ZodIssueCode.custom, message: "批次或回合编号不一致" });
  }
});

export type QcSnapshot = z.infer<typeof snapshotSchema>;
export type Episode = z.infer<typeof episodeSchema>;
export type VideoRef = z.infer<typeof videoSchema>;

export const localReviewSchema = z.object({
  episodeId: z.number().int().nonnegative(),
  verdict: verdictSchema,
  reviewer: z.string().trim().min(1).max(80),
  note: z.string().trim().min(1).max(1000),
  savedAt: z.string().datetime(),
  reason: z.string().max(80).optional(),
});

export type LocalReview = z.infer<typeof localReviewSchema>;
export const localReviewsSchema = z.array(localReviewSchema);

export const verdictLabels: Record<Verdict, string> = {
  pass: "初审通过", pending: "待确认", fail: "录像失败",
};

export function effectiveVerdict(episode: Episode, reviews: Map<number, LocalReview>) {
  return reviews.get(episode.id)?.verdict ?? episode.verdict;
}

export function episodeLabel(id: number) {
  return `#${String(id).padStart(3, "0")}`;
}

export function videoTime(seconds: number) {
  const millis = Math.round(seconds * 1000);
  const minutes = Math.floor(millis / 60000);
  const withinMinute = millis % 60000;
  return `${String(minutes).padStart(2, "0")}:${(withinMinute / 1000).toFixed(3).padStart(6, "0")}`;
}
