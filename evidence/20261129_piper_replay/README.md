# PiPER X replay — verification record (2026-11-29)

> Status: **Partially verified**. The Studio relay, local trajectory store,
> preview token and confirmation phrase are verified against a loopback mock
> gateway and the backend/frontend suites. A first supervised hardware replay
> was run through the Studio on 2026-11-29: one 8 s smoke replay completed with
> a bus-confirmed pose, and one controlled stop test aborted an in-flight
> replay and latched the system stop. The **physical stop is unverified**, and
> after the stop the follower sagged **outside the firmware command envelope**
> (j2 -2.04 deg, j3 +1.80 deg). Do not send another CAN move until the arm is
> physically supported and repositioned.

## Hardware session

- System evidence: [`jcheng-system/e2e/reports/20261129_piper_replay/`](https://github.com/JCHENG-Robotics/jcheng-system/blob/feat/piper-replay-evidence-20261129/e2e/reports/20261129_piper_replay/README.md)
  (the PiPER gateway/executor live in `jcheng-system`, PRs #48/#49/#51/#52/#53).
- Host: AGX Orin, `can_follower1` / `can_leader1` 1 Mbps; gateway
  `127.0.0.1:8768`, contract v0.3.0 `sha256:8bc92d…`, started `DISARMED`.
- Studio: commit `f782a69`, backend `127.0.0.1:8123`,
  `ARMPI_DEVICE=agilex.piper-x`, `ARMPI_PIPER_REPLAY=1`.
- Authorization: the owner confirmed "实现后今天实机回放", then the other
  operator session finished, then explicitly answered **执行** to the
  checklist "行程内无人无物，停止按钮和物理断电可达，已知 PiPER 无抱闸".
- Smoke: `smoke-20261129T071705Z`, 5 points, 8 s, j1/j5/j6 +2 deg and back,
  10 % speed → **COMPLETED**, bus verified; follower tx 56513 → 57006
  (+493); leader tx 125 unchanged; final pose within 0.07 deg of start.
- Stop test: `POST /v1/motion/stop` accepted with **9 ms HTTP latency**; safety
  `STOP_LATCHED`; in-flight replay **ABORTED / SAFETY_STOP_LATCHED**;
  follower tx 57006 → 57333 (+327); leader tx unchanged.
- Post-stop pose: j1 +7.31, j2 **-2.04**, j3 **+1.80**, j4 +34.45,
  j5 +2.77, j6 +13.42 deg; j2/j3 outside the vendor envelope.
- Follow-up passive read (07:22Z, 1.5 s, receive-only): `ctrl_mode=0`
  (standby), `arm_status=1` (emergency_stop), stable pose j1 +2.59, j2 -2.46,
  j3 +1.87, j4 +34.25, j5 **-8.93**, j6 +1.48 deg, span 0.000. The quick stop
  left the arm in emergency-stop/standby; the unbraked arm sagged to rest and
  is **not holding**. Recovery is operator-side (support/reposition; clear the
  emergency stop per the vendor procedure) before another session.
- Findings: the executor's `ABORTED` result reports `measured_positions` as
  all zeros (the live `/v1/state` is the truth); the gateway evidence JSONL is
  empty (the executor never calls `record_motion`); a 1000 ms lease deadman was
  too short for the UI flow (the session used 60 s); the stop did not keep
  j2/j3 inside the envelope (no brake, quick-stop/damping sag).

## Offline verification

| Claim | Class | Evidence |
|---|---|---|
| `validate` + `execute` relay one `JOINT_TRAJECTORY` (`profile=fast`) with an operator-supplied lease id and holder; no `/v1/leases` call | L2 | `backend/tests/test_piper_replay.py` |
| The Studio preview token binds the trajectory points hash, lease and holder; reuse or a mismatched confirmation is refused | L2 | `backend/tests/test_piper_replay.py` |
| The Studio-local store validates joint order, increasing time, the firmware command envelope and the 20-point/30 s bounds | L1 | `backend/tests/test_piper_replay.py` |
| A smoke plan is generated from the live measured state and returns to it | L1 | `backend/tests/test_piper_replay.py` |
| Catalog/status: `execute` is `not_configured` without the replay gate and `available` with a ready gateway | L1 | `backend/tests/test_devices.py`, `backend/tests/test_piper_replay.py` |
| Frontend production build passes | L0 | `frontend-build.txt` |
| Repository gate and backend suite pass | L0/L1 | `gate.txt`, `backend-tests.txt` |

## Still not verified

- A teach-episode replay from a real LeRobot parquet: the exporter's `action`
  column/unit was not re-measured here. Run `tools/piper/export_episode.py`
  with the lerobot python on the Orin and import the JSON.
- The physical stop latency and a post-stop pose inside the envelope: the
  quick stop/hold let j2/j3 sag outside it. A recovery/reset procedure and a
  supported-cell stop test remain.
- The ABORTED result's `measured_positions` reporting and the empty gateway
  evidence are system-side defects; they are recorded in the system report.
