export type SnapshotEvidence = {
  status?: string;
  qualified?: boolean;
  result?: string | null;
  source_sha256?: string | null;
  report_sha256?: string | null;
};

export type SnapshotEpisode = {
  episode: number;
  source_batch: string;
  source_episode: string | number;
  fingerprint: string;
  frames: number | null;
  views: string[];
  review_task: number | null;
  review_version: number | null;
  verdict: string | null;
  status: string;
  reviewed_by: string | null;
  reviewed_at: string | null;
  exclusion_reason: string | null;
  exclusion_reasons: string[];
  evidence: SnapshotEvidence;
};

export type ReviewSnapshot = {
  schema: string;
  dataset: string;
  scenario?: string | null;
  task?: string | null;
  source?: string | null;
  source_batches: string[];
  catalog_revision: string | null;
  batch_id?: string | null;
  generated_at: string;
  generated_by: string;
  evidence: SnapshotEvidence;
  counts: {
    total: number;
    candidates: number;
    excluded: number;
    exclusions: Record<string, number>;
  };
  episodes: SnapshotEpisode[];
  candidates: unknown[];
  reconciliation: { entries: number; snapshot_candidates: number; consistent: boolean };
  snapshot_sha256: string;
};

export const snapshotExclusionLabels: Record<string, string> = {
  unreviewed: "未审核",
  source_changed: "源回合已变化",
  review_pending: "待审核",
  reconsideration_pending: "复审待处理",
  review_failed: "审核失败",
  verdict_pending: "结论待确认",
  technical_failed: "结构检查失败",
  technical_pending: "结构待核验",
  dataset_scenario_missing: "缺少场景分类",
  not_eligible: "不符合候选条件",
};

export const snapshotStatusLabels: Record<string, string> = {
  passed: "通过",
  failed: "失败",
  unreviewed: "未审核",
  source_changed: "版本已变化",
  queued: "待派发",
  assigned: "待认领",
  reconsideration_pending: "复审待处理",
  pending: "待确认",
  review_pending: "待审核",
};

export function snapshotBucket(row: SnapshotEpisode): string {
  return row.exclusion_reason ?? "candidate";
}

export function filterSnapshotEpisodes(
  episodes: SnapshotEpisode[],
  reason: string,
  query: string,
): SnapshotEpisode[] {
  const term = query.trim().toLowerCase();
  return episodes.filter(row => {
    if (reason !== "all" && snapshotBucket(row) !== reason) return false;
    if (!term) return true;
    const text = [
      row.episode, row.source_batch, row.source_episode, row.fingerprint,
      row.status, row.exclusion_reason ?? "",
    ].join(" ").toLowerCase();
    return text.includes(term);
  });
}

export function snapshotReasonBadges(snapshot: ReviewSnapshot): Array<{ reason: string; label: string; count: number }> {
  return Object.entries(snapshot.counts.exclusions)
    .sort(([left], [right]) => left.localeCompare(right))
    .map(([reason, count]) => ({
      reason,
      label: snapshotExclusionLabels[reason] ?? reason,
      count,
    }));
}
