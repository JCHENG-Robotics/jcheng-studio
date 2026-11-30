# 2026-11-30 — first real PiPER capture (teach) session through the Studio

> Status: **Partially verified**. One operator-authorized session exercised the
> Studio capture surface against the real operator-side service with the PiPER
> X follower, both cameras and the LeRobot dataset writer. The Studio opened no
> camera or CAN device; every action was HTTP through the loopback tunnel. One
> real episode and one 2 s exclusion-test episode were recorded, the note and
> exclusion edit paths were used, and the training conversion kept only the
> real episode. The session is a surface validation, not training data.

## 1. Authorization

- The operator chose the capture session at the cell and confirmed the
  per-session checklist: workspace clear, arm free to park (the follower may
  move j2/j3 significantly on connect), both cameras powered, system stop and
  physical power cutoff reachable.
- The capture service owned `can_follower1`; the system PiPER gateway was
  stopped (it had been stopped after the stop measurement). `piper_web` was
  the only arm/camera writer.

## 2. Environment

| Item | Value |
|---|---|
| Host | AGX Orin `192.168.5.31`, capture service `piper_web.py` at `127.0.0.1:8081` (tmux `piper-capture`, log `/tmp/piper_web.log`) |
| Studio | `jcheng-studio` `main` @ `ccad283` (no code change in this session), backend at `127.0.0.1:8140`, console router with `agilex.piper-x` initial |
| Tunnel | `127.0.0.1:8081 → ckw@192.168.5.31:8081` via `tools/studio/start_capture.sh` |
| Launcher | `ORIN_HOST=ckw@192.168.5.31 STUDIO_PORT=8140 tools/studio/start_capture.sh` (the default `ORIN_HOST` includes `:22` and ssh rejects it; see finding 1) |
| Service startup | source run from `~/Projects/piper-collection`; cameras `left_wrist` + `top`; dataset `piper_20261130_172350` |
| Pre-connect state | `connected=false, mode=disconnected`, arm in teaching mode (`ctrl_mode=2`, `arm_status=0`) |
| Post-session state | service/Studio/tunnel stopped; firmware `ctrl_mode=1` (CAN), `arm_status=0`, holding `[-6.60, 0.00, 0.00, 26.60, −0.65, 1.69]°` (inside the envelope) |

## 3. What ran

| Time (UTC) | Action | Result |
|---|---|---|
| 09:24 | `start_capture.sh` starts the service, tunnel and a Studio on `:8140` | service ready (HTTP 401 without token) |
| 09:24 | `POST /api/capture/connect` | `{"ok":true}` in 45 ms; `connected=true, mode=idle, cameras=2, problems=[]` after ~5 s |
| 09:25 | Both MJPEG relays (`top`, `left_wrist`) | HTTP 200, `multipart/x-mixed-replace; boundary=piperframe`, live frames |
| 09:25 | `POST /api/capture/teleop/start` | `mode=teleop` |
| 09:25 | `POST /api/capture/episode/start {"task":"surface-test"}` | `mode=recording` |
| 09:27 | `POST /api/capture/episode/stop {"save":true}` | saved: 1854 frames / 63.62 s / 29.95 Hz, `save_episode 1.71 s` |
| 09:27 | `PATCH /api/capture/episodes/0 {"note":…}` | note stored |
| 09:28 | `POST /api/capture/episode/start {"task":"exclude-test"}`, stop after 2.2 s | saved: 66 frames / 2.29 s, `save_episode 0.08 s` |
| 09:28 | `PATCH /api/capture/episodes/1 {"excluded":true}` | `excluded=true` in the list |
| 09:29 | `POST /api/capture/teleop/stop` | phase ends (`mode=finalizing`) |
| 09:30–09:31 | `POST /api/capture/convert` | queued until the phase ended, then `收尾数据集` → `转换中` → `done`, output `training/piper_20261130_172350_train_20261130_173109` |
| 09:32 | `start_capture.sh --stop --no-convert` | service quit requested, Studio/tunnel stopped |

## 4. Conversion output

`manifest.json`:

```json
{
  "kept_episodes": [0],
  "excluded_episodes": [1],
  "episodes": 1,
  "frames": 1854,
  "fps": 30,
  "cameras": ["observation.images.left_wrist", "observation.images.top"],
  "source_sha256": "sha256:335c910d…85a1",
  "output_sha256": "sha256:c6d6c651…2c27"
}
```

`meta/info.json`: `total_episodes=1`, `total_frames=1854`, `fps=30`,
`codebase_version=v3.0`. Raw dataset: 2 episodes / 1920 frames. The conversion
kept only episode 0 and dropped the excluded test episode exactly as edited.

## 5. Findings

1. **`start_capture.sh` default host is invalid for ssh.** `ORIN_HOST` defaults
   to `ckw@192.168.5.31:22`; ssh treats `192.168.5.31:22` as a hostname and
   fails (`Could not resolve hostname`). The session used
   `ORIN_HOST=ckw@192.168.5.31`. Fix: default without the port plus an
   `ORIN_SSH_PORT` passed as `-p`, and fix the `docs/CAPTURE.md` example.
2. **Connect is asynchronous.** The Studio route returns `{"ok":true}` in
   45 ms; the service reports `connected=true` about 5 s later. The surface
   polls, so the UI is fine; an API caller must poll, not assume the next call
   is connected.
3. **Convert waits for the current phase.** `POST /api/convert` returns 202
   `转换已开始`, but the service processes the command between phases; with
   teleop active, `conversion.state` stayed `idle` until teleop was stopped.
   The surface should stop teleop first or show a queued state.
4. **Save is asynchronous.** `episode/stop` returns before the dataset write;
   the list shows the episode when the save finishes (`save_episode` logged).
5. **The service quit leaves the follower in CAN mode with torque.** After the
   stop, `ctrl_mode=1`, `arm_status=0`, the arm holds the last pose (inside the
   envelope). It is not limp and not in emergency stop.
6. **The capture surface is HTTP only.** The Studio opened no camera or CAN
   device; both MJPEG and every control call went through the loopback tunnel
   and the shared token.

## 6. Limits

- One session, one real episode (63.6 s, task `surface-test`, hand-guided by
  the operator) and one 2 s exclusion-test episode; no object task success, no
  repeatability, no multi-session claim.
- The converted dataset has one episode and is a pipeline validation, not
  training data (the 30–50 valid episode guidance still applies).
- The wrist camera was healthy in this session; the Aurora 930 power-cycle
  failure mode was not exercised.
- The raw dataset and the training output stay on the Orin under
  `~/Areas/robotics-lab/piper_datasets/`; this directory keeps the API
  snapshots, the manifest and the log excerpt.

## 7. Files

| File | Content |
|---|---|
| `status_converted.json` | final service status via the Studio (`converted`, output path) |
| `episodes_final.json` | the two raw episodes with the exclusion flag |
| `tasks.json` | task list at session time (empty; labels are free text) |
| `manifest.json` | `piper.training_dataset.v1` manifest (kept/excluded set, hashes) |
| `training_info.json` | training `meta/info.json` (1 episode / 1854 frames / 30 fps) |
| `raw_info.json` | raw `meta/info.json` (2 episodes / 1920 frames) |
| `service_log_excerpt.txt` | save, cadence and stats-finalization lines |
| `SHA256SUMS` | checksums of the files above |
