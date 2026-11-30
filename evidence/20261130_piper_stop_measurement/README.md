# 2026-11-30 — PiPER X physical stop measurement

> Status: **Partially verified**. One supervised in-flight system stop was
> commanded through the Studio while a 8 s smoke replay was running. The stop
> latched the system safety state, aborted the replay and quick-stopped the
> vendor bus; the firmware went to **emergency_stop/standby** and the unbraked
> arm moved from the stop pose, ending outside the firmware command envelope
> (j2 < 0, j3 > 0). The stop is **not a hold and not a physical e-stop**. All
> data below is from one run with the operator supporting the arm at the cell.

## 1. Authorization

- Scope: the operator chose the physical stop measurement in this console
  session and confirmed the per-session checklist immediately before motion:
  workspace clear, arm supported, system stop button available, physical power
  cutoff reachable, and the PiPER arm has no brake so a quick stop can sag.
- The system's own arm gate required `I_HAVE_A_CLEAR_WORKSPACE_AND_SUPPORT`;
  the operator confirmed and the CLI armed with that phrase.
- The Studio never called `/v1/leases`, `/v1/safety/arm` or
  `/v1/safety/reset`; those were operator CLI actions.

## 2. Environment

| Item | Value |
|---|---|
| Host | AGX Orin `192.168.5.31`, `can_follower1` / `can_leader1`, 1 Mbps |
| Gateway | `jcheng_vendor.piper_gateway_node` source run, `127.0.0.1:8768`, `enable_motion:=true`, contract v0.3.0 `sha256:8bc92d…`, started manually (no unit, PPID 1) |
| Studio | `jcheng-studio` `main` after PR #17 (`ccad283`), backend `127.0.0.1:8130`, `ARMPI_DEVICE=agilex.piper-x`, `ARMPI_MODE=hardware`, `ARMPI_HARDWARE_MOTION=0`, `ARMPI_PIPER_REPLAY=1` |
| Tunnel | existing `ssh -L 127.0.0.1:8768:127.0.0.1:8768 ckw@192.168.5.31` |
| Capture service | `piper_web` not running; the gateway was the only `can_follower1` writer |
| Measurement | receive-only SocketCAN capture, ~600 Hz joint pairs / ~200 Hz status frames, 40 s; raw `stop2-090335.jsonl` 3,142,471 bytes, sha256 `55d540a6…4993` (stays on the Orin: `~/jcheng-stop-measure/`) |
| Pre-session pose | j1 +2.69, j2 +7.91, j3 −4.94, j4 +26.00, j5 +8.00, j6 +11.98 deg, firmware `ctrl_mode=1` (CAN), `arm_status=0` (normal) |

## 3. What ran

| Time (UTC) | Action |
|---|---|
| 09:01:21 | Studio created a measured-relative smoke plan: 5 waypoints / 8 s, j1 +2° (0–2 s), j5 +2° (2–4 s), j6 +2° (4–6 s), return at 8 s |
| 09:02:01 | `arm` → `ARMED_IDLE`; first lease `lease-38bc743f08b9` (60 s deadman) expired before execute and was released |
| 09:03:20 | New lease `lease-66336d0c5f4d` (holder `jericho`, 60 s deadman, 180 s TTL); preview approved |
| 09:03:35 | Passive capture started (`stop2-090335.jsonl`) |
| 09:03:45.9 | Execute started; motion began at capture t=10.42 s |
| 09:03:48.9 | `POST /api/teleop/stop` → system `/v1/motion/stop` accepted; **latency 23 ms** (HTTP), safety `STOP_LATCHED` |
| 09:03:48.9 | In-flight replay returned `ABORTED` / `SAFETY_STOP_LATCHED`, message `software stop`; `measured_positions` `[0,0,0,0,0,0]` (system defect, use `/v1/state`) |
| 09:03:48.93 | Firmware `arm_status` 0 → 1 (`emergency_stop`); `ctrl_mode` 1 → 0 (standby) at capture t=13.44 s |
| 09:03:49 | Gateway `/v1/state`: j2 +7.1, j3 −0.9, j4 +41.4 (already moving) |
| 09:04:00 | Gateway `/v1/state`: j2 −2.39, j3 +1.65, j4 +34.34, j5 +9.12, j6 +13.09; safety still `STOP_LATCHED` |
| 09:05 | Recovery: gateway stopped (PID 282308), one `0x150 emergency_stop=0x02` frame, no joint target; `arm_status` 1 → 0 (standby/normal) |

## 4. Measurement

Pose at the stop transition (capture t=13.432 s, motion duration 3.01 s):

```text
[4.640, +7.906, -4.943, +25.997, +9.060, +11.984] deg
```

Measured motion after the stop, relative to the stop pose:

| After stop | j1 | j2 | j3 | j4 | j5 | j6 |
|---|---|---|---|---|---|---|
| +0.5 s | 0.00 | −1.60 | +4.18 | **+15.10** | −1.21 | +0.07 |
| +1 s | 0.00 | −2.98 | +4.33 | +14.59 | −1.21 | +0.07 |
| +2 s | 0.00 | −8.41 | +6.54 | +8.67 | −1.67 | −0.06 |
| +3 s | 0.00 | −10.16 | +6.60 | +8.56 | −2.96 | +0.08 |
| +5 s | 0.00 | −10.16 | +6.60 | +8.52 | −0.17 | +0.08 |
| +8 s | 0.00 | −10.30 | +6.60 | +0.98 | +4.41 | +1.42 |
| +10 s | 0.00 | −10.30 | +6.60 | +8.34 | +0.40 | +1.36 |
| final (40 s) | 0.00 | −10.30 | +6.60 | +8.48 | +2.47 | −2.71 |

- Maximum absolute deviation after the stop: j2 **10.32°**, j3 **6.65°**,
  j4 **16.25°**, j5 **4.69°**, j6 **2.73°**; j1 did not move.
- The arm ends at `[+4.64, −2.39, +1.65, +34.47, +8.75, +9.28]` deg, outside
  the vendor command envelope (`j2 >= 0`, `j3 <= 0`).
- Firmware after the stop: `ctrl_mode=0` (standby), `arm_status=1`
  (`emergency_stop`), `err_code=0`.
- The 23 ms figure is the HTTP request latency to the system stop route, not
  the CAN/actuator latency. The firmware status changed in the same capture
  sample (stop+5 ms for `ctrl_mode`), and the first joint sample with a >0.05°
  change is at stop+0.01 s; the +0.5 s row shows the magnitude reached within
  half a second.

## 5. Recovery

Before/after the single vendor resume frame (`0x150 emergency_stop=0x02`, no
joint target), gateway stopped so there was one writer:

```text
before: ctrl_mode=0 arm_status=1 err=0  [4.640, -2.391, +1.654, +34.472, +7.416, +10.874] deg
after : ctrl_mode=0 arm_status=0 err=0  [4.672, -2.454, +1.731, +34.561, +7.379, +10.872] deg
```

The emergency stop is cleared and the firmware is normal/standby; the arm is
hand-movable. The pose is still outside the envelope: **do not send a CAN move
until the arm is physically repositioned inside the envelope** (j2 >= 0,
j3 <= 0, j5 within ±70°).

## 6. Findings

1. **The quick stop is not a hold.** The firmware enters
   emergency-stop/standby, the unbraked arm moves, and the final pose is
   outside the command envelope. A software stop is not a physical e-stop.
2. **The sag is large and includes an overshoot.** j4 moved +15.1° within
   ~0.5 s and settled at +8.5°; j2 moved −10.3°, j3 +6.6°. The operator was
   supporting the arm per the checklist, so this is an observed motion, not a
   free-fall bound.
3. **The system stop path works end-to-end through the Studio.** The Studio
   stop proxy latched `STOP_LATCHED`, the in-flight `execute` returned
   `ABORTED` in 3.24 s (the request lifetime), and the HTTP stop latency was
   23 ms.
4. **The ABORTED `measured_positions` defect persists.** The result reports
   `[0,0,0,0,0,0]`; `/v1/state` (bus read) is the truth.
5. **The gateway evidence JSONL is still empty (0 bytes).** The executor never
   calls `record_motion`; the Studio audit events and this report carry the
   outcome.
6. **Recovery is a single vendor resume frame.** With no other writer, one
   `0x150 emergency_stop=0x02` frame clears the firmware emergency stop; no
   joint target is sent.

## 7. Limits

- One run, one 8 s smoke plan, one stop at +3.0 s; no repeat, no payload, no
  gripper, no physical power cutoff test, no physical e-stop (not installed).
- The operator supported the arm; the measured trajectory may include the
  support force and is not a free-fall or worst-case bound.
- The full 40 s raw capture stays on the Orin; this directory keeps a 20 Hz
  12 s segment and the derived summary. The system executor still does not
  persist a per-tick trace.

## 8. Files

| File | Content |
|---|---|
| `stop_summary.json` | derived timing, stop pose, sag table and max deviations |
| `stop_segment.jsonl` | 20 Hz joints from 0.5 s before motion to 12 s after the stop |
| `state_at_stop.json` / `state_final.json` | gateway `/v1/state` right after the stop and after 10 s |
| `safety_at_stop.json` / `safety_final.json` | gateway `/v1/safety` (`STOP_LATCHED`) |
| `stop_response.json` | Studio `POST /api/teleop/stop` response (latency 23 ms) |
| `execute_response.json` | Studio replay result (`ABORTED`, zeros in `measured_positions`) |
| `studio_events.json` | Studio audit events: validate, system stop, replay aborted |
| `resume.json` | firmware status and pose before/after the resume frame |
| `plan.json` | the executed smoke plan |
| `SHA256SUMS` | checksums of the files above |
