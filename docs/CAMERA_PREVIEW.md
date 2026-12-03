# Independent camera preview

The Studio overview shows live camera images from a small **operator-side**
preview service. It is separate from the teach/capture service (`piper_web.py`):
the preview owns the cameras and serves MJPEG only — no arm, no leader/follower,
no dataset. Looking at the cameras never requires starting a capture session.

Boundary: the preview process runs outside this repository (operator side, like
`piper_web.py`). The Studio is an L4 console and only relays HTTP; it opens no
device (`tests/test_no_hardware.py` enforces that).

## Service

`camera_preview.py` (operator-side, e.g. `~/Projects/piper-collection/bin/`)
opens one or more V4L2 cameras and serves:

- `GET /api/status` — per-camera availability and the reason
- `GET /api/stream/{cam}` — MJPEG

`--camera` accepts a `/dev/videoN` node or a USB serial (resolved through sysfs,
so node drift does not matter). An unwired camera can be registered with an
empty value and shows as unavailable with a reason.

```bash
JCHENG_PREVIEW_TOKEN=... /opt/miniforge3/envs/lerobot/bin/python \
  camera_preview.py --host 127.0.0.1 --port 8082 \
  --camera top=CP2C8630023G \
  --camera left_wrist=CV2F861000LH
```

Cameras are exclusive. If the capture service or a perception producer owns a
node, the preview reports it unavailable instead of stealing frames.

### Current cell hardware (2026-12-03)

| Role | Device | V4L2 | Note |
|---|---|---|---|
| `left_wrist` | Orbbec Gemini 305, serial `CV2F861000LH` | yes (`/dev/video16`) | colour preview works |
| `top` | Orbbec Gemini 335L, serial `CP2C8630023G` | **no** | needs the Orbbec SDK; the servo producer owns it |

So today the wrist feeds live; the top reports "no V4L2 node (needs the vendor
SDK)".

## Studio configuration

```bash
export JCHENG_CAMERA_PREVIEW_URL=http://127.0.0.1:8082
export JCHENG_CAMERA_PREVIEW_TOKEN=...        # same token as the service
```

Forward the port from the laptop (or add `-L 8082:127.0.0.1:8082` to the
existing Studio tunnel):

```bash
ssh -N -L 8082:127.0.0.1:8082 ckw@192.168.5.31
```

The overview calls `/api/preview/status` and
`/api/preview/stream/{top,left_wrist}`. `JCHENG_CAPTURE_URL` stays independent;
the teach page keeps using the capture service.
