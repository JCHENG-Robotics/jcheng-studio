import { describe, expect, it } from "vitest";
import { filterSnapshotEpisodes, snapshotBucket, snapshotReasonBadges, type ReviewSnapshot, type SnapshotEpisode } from "./snapshotView";

function episode(overrides: Partial<SnapshotEpisode>): SnapshotEpisode {
  return {
    episode: 0,
    source_batch: "src-1",
    source_episode: 10,
    fingerprint: "a".repeat(64),
    frames: 4,
    views: ["observation.images.top"],
    review_task: 10,
    review_version: 1,
    verdict: "pass",
    status: "passed",
    reviewed_by: "审核甲",
    reviewed_at: "2026-12-19T00:00:00+00:00",
    exclusion_reason: null,
    exclusion_reasons: [],
    evidence: { status: "current", qualified: true },
    ...overrides,
  };
}

describe("snapshot view helpers", () => {
  const episodes = [
    episode({}),
    episode({ episode: 1, source_episode: 11, status: "failed", verdict: "fail", exclusion_reason: "review_failed" }),
    episode({ episode: 2, review_task: null, review_version: null, status: "unreviewed", verdict: null, reviewed_by: null,
      exclusion_reason: "unreviewed" }),
  ];

  it("classifies candidates and exclusions by primary reason", () => {
    expect(episodes.map(snapshotBucket)).toEqual(["candidate", "review_failed", "unreviewed"]);
    expect(filterSnapshotEpisodes(episodes, "candidate", "").map(row => row.episode)).toEqual([0]);
    expect(filterSnapshotEpisodes(episodes, "unreviewed", "").map(row => row.episode)).toEqual([2]);
  });

  it("filters by query across episode, source, fingerprint and status", () => {
    expect(filterSnapshotEpisodes(episodes, "all", "11").map(row => row.episode)).toEqual([1]);
    expect(filterSnapshotEpisodes(episodes, "all", "aaaaaaaa").map(row => row.episode)).toEqual([0, 1, 2]);
    expect(filterSnapshotEpisodes(episodes, "all", "review_failed").map(row => row.episode)).toEqual([1]);
  });

  it("returns sorted readable exclusion counts", () => {
    const snapshot = {
      counts: { total: 3, candidates: 1, excluded: 2, exclusions: { unreviewed: 1, review_failed: 1 } },
    } as unknown as ReviewSnapshot;
    expect(snapshotReasonBadges(snapshot)).toEqual([
      { reason: "review_failed", label: "审核失败", count: 1 },
      { reason: "unreviewed", label: "未审核", count: 1 },
    ]);
  });
});
