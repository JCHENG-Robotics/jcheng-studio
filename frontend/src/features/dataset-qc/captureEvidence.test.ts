import { describe, expect, it } from "vitest";
import { sampleSnapshot } from "./fixture";
import { snapshotSchema } from "./model";

const hash = "sha256:" + "a".repeat(64);
const axes = {
  order: ["joint1", "joint2", "joint3", "joint4", "joint5", "joint6", "gripper"],
  units: ["rad", "rad", "rad", "rad", "rad", "rad", "m"],
  deg: [[-150, 150], [0, 180], [-170, 0], [-89, 89], [-89, 89], [-120, 120]],
  gripper_m: [0, 0.0995],
  sign: [1, 1, 1, 1, 1, 1],
  offset_rad: [0, 0, 0, 0, 0, 0],
};
const pilot = {
  schema: "studio.piper.diagnostic.v1", mode: "simulation", axes, evidence_sha256: hash,
  missing: ["controller_receipt"], training_authorized: false,
};
const native = { axes, mapping_sha256: hash, root_sha256: hash, training_authorized: false };

function snapshot(captureEvidence: object, sample = true, training = "pending") {
  return { ...sampleSnapshot, dataset: { ...sampleSnapshot.dataset, sample, training, captureEvidence } };
}

describe("PiPER capture evidence in review snapshots", () => {
  it("supports snapshots without capture evidence", () => {
    expect(snapshotSchema.parse(sampleSnapshot)).toEqual(sampleSnapshot);
  });

  it("preserves all fields when reading and serializing", () => {
    for (const item of [snapshot(pilot), snapshot({ ...pilot, mode: "capture" }, false), snapshot(native, false)]) {
      const parsed = snapshotSchema.parse(item);
      expect(JSON.parse(JSON.stringify(parsed)).dataset.captureEvidence).toEqual(item.dataset.captureEvidence);
    }
  });

  it("rejects promotion of diagnostic data or changes to the source type", () => {
    for (const bad of [
      snapshot(pilot, false), snapshot(native), snapshot({ ...pilot, mode: "capture" }),
      snapshot(native, false, "eligible"), snapshot(pilot, true, "eligible"),
      snapshot({ ...pilot, training_authorized: true }), snapshot({ ...native, training_authorized: true }, false),
    ]) expect(snapshotSchema.safeParse(bad).success).toBe(false);
  });

  it("rejects malformed or mixed evidence references", () => {
    for (const bad of [
      snapshot({ ...pilot, evidence_sha256: "unknown" }), snapshot({ ...native, root_sha256: null }, false),
      snapshot({ ...pilot, ...native }), snapshot({ ...pilot, mode: "reconstructed" }),
    ]) expect(snapshotSchema.safeParse(bad).success).toBe(false);
  });

  it("rejects mismatched axes, ranges, units, signs and offsets", () => {
    for (const change of [
      { order: [...axes.order].reverse() }, { units: axes.units.map(() => "deg") }, { sign: [1] },
      { deg: axes.deg.slice(0, 5) }, { deg: [...axes.deg.slice(0, 5), [120, -120]] },
      { gripper_m: [0, 99.5] }, { offset_rad: [0, 0, 0, 0, 0, 1] },
    ]) expect(snapshotSchema.safeParse(snapshot({ ...pilot, axes: { ...axes, ...change } })).success).toBe(false);
  });
});
