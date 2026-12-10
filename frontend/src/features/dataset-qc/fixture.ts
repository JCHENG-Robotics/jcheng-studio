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
    note: id === 7 ? "夹爪松开后托盘保持稳定。回合结束前有一只手进入画面，需确认是否属于下一回合复位。" : "抽帧可见托盘入槽并在松爪后留在夹具。",
    views: {},
  })),
};
