# PiPER X replay relay — mock/offline verification (2026-11-29)

> Status: **Partially verified**. The Studio relay, local trajectory store,
> preview token and confirmation phrase are verified against a loopback mock
> gateway and the backend/frontend suites. **No hardware motion was run from
> this repository in this pass.** The PiPER executor and gateway live in
> `jcheng-system` (PRs #48/#49/#51/#52/#53) and were deployed by a separate
> operator session; hardware evidence belongs in
> `jcheng-system/e2e/reports/`.

## What was verified

| Claim | Class | Evidence |
|---|---|---|
| `validate` + `execute` relay one `JOINT_TRAJECTORY` (`profile=fast`) with an operator-supplied lease id and holder; no `/v1/leases` call | L2 | `backend/tests/test_piper_replay.py` |
| The Studio preview token binds the trajectory points hash, lease and holder; reuse or a mismatched confirmation is refused | L2 | `backend/tests/test_piper_replay.py` |
| The Studio-local store validates joint order, increasing time, the firmware command envelope and the 20-point/30 s bounds | L1 | `backend/tests/test_piper_replay.py` |
| A smoke plan is generated from the live measured state and returns to it | L1 | `backend/tests/test_piper_replay.py` |
| Catalog/status: `execute` is `not_configured` without the replay gate and `available` with a ready gateway | L1 | `backend/tests/test_devices.py`, `backend/tests/test_piper_replay.py` |
| Frontend production build passes | L0 | `frontend-build.txt` |
| Repository gate and backend suite pass | L0/L1 | `gate.txt`, `backend-tests.txt` |

## What was not verified

- Hardware motion: a concurrent operator session was active on the Orin; this
  session did not start a second writer or send a CAN frame.
- The exporter against a real LeRobot parquet: the action column/unit is
  documented but was not re-measured here. Run `tools/piper/export_episode.py`
  with the lerobot python on the Orin and import the JSON in the replay page.
- The system executor's hardware behaviour, stop latency and R38 envelope on
  a real unit; `jcheng-system` owns that evidence.

## Commands

```bash
backend/.venv/bin/python -m pytest backend/tests -q
bash scripts/check_repo_gate.sh
npm --prefix frontend run build
```
