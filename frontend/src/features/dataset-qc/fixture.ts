import type { QcSnapshot } from "./model";

const batches = [
  { id: "sample-a", name: "采集批次 A", timeLabel: "09:30" },
  { id: "sample-b", name: "采集批次 B", timeLabel: "10:15" },
];

export const sampleSnapshot: QcSnapshot = {
  schema: "studio.dataset-qc-preview.v1",
  dataset: {
    id: "sample-tray-insertion",
    revision: "sample-v1",
    title: "托盘插入示教",
    platform: "PiPER X",
    dateLabel: "示例采集",
    format: "LeRobot v3",
    sample: true,
    training: "pending",
  },
  batches,
  episodes: Array.from({ length: 12 }, (_, id) => ({
    id,
    batchId: batches[id < 6 ? 0 : 1].id,
    sourceId: id % 6,
    frames: 450 + id * 27,
    technical: "pass",
    verdict: id === 7 ? "pending" : "pass",
    note: id === 7 ? "示例回合缺少终态画面，待确认录像判定。" : "示例回合的终态画面可见。",
    views: {},
  })),
};
