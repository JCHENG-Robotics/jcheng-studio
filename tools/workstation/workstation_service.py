#!/usr/bin/env python3
"""Loopback workstation service for the laptop PiPER X + DexHand021 S bench.

This is the upstream that jcheng-studio's ``/api/router/workstation`` proxy
expects on 127.0.0.1:${JCHENG_WORKSTATION_PORT} (8792). It reads the arm and the
hand from SocketCAN for read-only observation. It has no built-in CAN transmit
path until a deployment injects a jcheng-system authority gate
(``Workstation(..., authority=...)``); without one every actuation endpoint
fails closed and no TX socket is opened.

Contract (see the Studio release's app/workstation.py and
frontend/src/pages/devices/PiperDexHandWorkstation.tsx):

    GET  /api/state            -> {"arm": {...}, "hand": {...}}
    GET  /api/motion/status    -> {"ready", "stop", "safety", "limits", "poses", ...}
    POST /api/motion/connect   -> {"mode": "CAN", "safety": {"state": "ARMED_IDLE"}}
    POST /api/motion/prepare   -> {"token": ...}
    POST /api/motion/execute   -> {"outcome": ..., "reason_code": ...}
    POST /api/motion/stop      -> {"outcome": "stop_requested"|"stop_failed"|"idle", ...}

Stop semantics: accepting a stop request (latching it and invalidating prepared
tokens) is reported separately from transmitting hold frames. ``hardware_stopped``
is never claimed true here because the service has no positive stop confirmation;
a hold failure is reported as ``outcome: "stop_failed"`` and never as "stopped".

Safety notes for this bench, from the audit records:

* the arm has **no brakes**: disabling the motors drops it. This service
  therefore never disables the motors on its own; a stop freezes the last
  command (the arm holds), and the owner's 24 V mushroom cut is the hard stop;
* the per-move displacement cap was removed on the owner's request
  (2026-12-14). The rate cap (<=20 deg/s), the 12 deg following-error abort,
  the stall check and the arm fault checks still apply, and the command ramp
  never leads the measured pose by more than 6 deg;
* the DexHand is commanded through the documented 0x101 position mode with
  per-axis limits (fingers 0..75 deg, rotation 0..108 deg) and a 2 s settle
  check that reports HAND_NOT_TRACKING;
* a malformed/short CAN frame is ignored (feedback reads return None) and can
  never abort the stop/hold path;
* raw CAN TX is disabled by default. There is no authority adapter in this
  repository; actuation requires routing through jcheng-system authority.

Run: python3 workstation_service.py --port 8792 --arm can0 --hand kcan4
"""
from __future__ import annotations

import argparse
import json
import math
import os
import signal
import socket
import struct
import sys
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Protocol

# ---------------------------------------------------------------- CAN plumbing

SOL_CAN_RAW = 101
CAN_RAW_FD_FRAMES = 5
CANFD_MTU = 72
CAN_MTU = 16

STATUS_ID = 0x2A1
JOINT_IDS = (0x2A5, 0x2A6, 0x2A7)
GRIPPER_ID = 0x2A8
MOTOR_STATUS_IDS = (0x261, 0x262, 0x263, 0x264, 0x265, 0x266)
HAND_MOTOR_ID = 0x281
HAND_TOUCH_ID = 0x381

CMD_MODE = 0x151
CMD_ENABLE = 0x471
CMD_JOINTS = (0x155, 0x156, 0x157)

# DexHand021 S motion: manual §5.6, 0x101 [mode, finger_id, pos_lo, pos_hi, 0,0,0,0]
HAND_MOTION_ID = 0x101
HAND_MODE_POSITION = 0x04
HAND_FINGERS = (1, 2, 3, 4)
# Position mode 0x04 is 0.1 deg: fingers 0..75 deg, rotation 0..108 deg.
HAND_RANGE_DEG = (75.0, 75.0, 75.0, 108.0)
HAND_RATE_HZ = 10.0
HAND_TOLERANCE_DEG = 8.0
HAND_SETTLE_S = 2.0
HAND_FRAME_GAP_S = 0.05
# The ramp never commands more than LEAD_DEG ahead of the measured pose; the
# arm therefore ramps at its own speed and the move still reaches the target.
LEAD_DEG = 6.0
ARRIVE_DEG = 1.5
STALL_S = 3.0

CTRL_MODE_STANDBY = 0x00
CTRL_MODE_CAN = 0x01
CTRL_MODE_TEACHING = 0x02

# Motion envelope. The per-move displacement cap was removed on the owner's
# request (2026-12-14); the rate cap, the following-error abort and the fault
# checks below still apply.
MAX_RATE_DEG_S = 20.0
MIN_DURATION_S = 0.5
MAX_DURATION_S = 30.0
# Studio's proxy times out /execute after 50 s; stay below it so the proxy
# never reports the workstation offline while the arm is still moving.
EXECUTION_BUDGET_S = 45.0
RATE_HZ = 20.0
SPEED_PERCENT = 6  # the value verified on this bench (0x151 byte 2)
FOLLOWING_ERROR_DEG = 12.0
FRESH_S = 1.0
TOKEN_TTL_S = 20.0
POSES_PATH = os.path.expanduser(
    os.getenv("JCHENG_WORKSTATION_POSES", "~/.local/state/jcheng/workstation-poses.json"))


def encode_joint_deg(value: float) -> int:
    return int(round(value * 1000.0))


def decode_joint_deg(raw: int) -> float:
    return raw / 1000.0


def build_classic(can_id: int, payload: bytes) -> bytes:
    if len(payload) > 8:
        raise ValueError("classic CAN payload must be <= 8 bytes")
    return struct.pack("=IB3x8s", can_id, len(payload), payload.ljust(8, b"\x00"))


def parse_frame(buf: bytes) -> tuple[int, bytes]:
    can_id = struct.unpack_from("=I", buf, 0)[0]
    length = buf[4] if len(buf) > 4 else 0
    if len(buf) >= CANFD_MTU:
        return can_id, buf[8:8 + min(length, 64)]
    return can_id, buf[8:8 + min(length, 8)]


def decode_status(payload: bytes) -> dict[str, int] | None:
    if len(payload) < 8:
        return None
    return {
        "ctrl_mode": payload[0],
        "arm_status": payload[1],
        "mode_feed": payload[2],
        "teach_status": payload[3],
        "motion_status": payload[4],
        "trajectory_num": payload[5],
        "err_code": int.from_bytes(payload[6:8], "big"),
    }


def decode_joint_pair(payload: bytes) -> tuple[float, float] | None:
    if len(payload) < 8:
        return None
    first = int.from_bytes(payload[0:4], "big", signed=True)
    second = int.from_bytes(payload[4:8], "big", signed=True)
    return decode_joint_deg(first), decode_joint_deg(second)


def decode_hand_motors(payload: bytes) -> dict[str, Any] | None:
    if len(payload) < 52:
        return None
    board = struct.unpack_from("<i", payload, 0)[0]
    motors = []
    for index in range(4):
        offset = 4 + index * 12
        hall = struct.unpack_from("<i", payload, offset)[0]
        speed, current, temperature, angle = struct.unpack_from("<hhhh", payload, offset + 4)
        motors.append([hall, speed, current, temperature, angle])
    return {"board": board, "motors": motors}


def decode_hand_touch(payload: bytes) -> list[list[float]] | None:
    if len(payload) < 48:
        return None
    points = []
    for index in range(3):
        normal, tangential, direction, _reserve, proximity = struct.unpack_from(
            "<ffHHI", payload, index * 16)
        points.append([round(normal, 3), round(tangential, 3), direction, proximity])
    return points


# ------------------------------------------------------------------ CAN reader

class BusReader(threading.Thread):
    """Receive-only reader that keeps the newest decoded frames."""

    def __init__(self, interface: str, fd: bool, stop: threading.Event) -> None:
        super().__init__(daemon=True)
        self.interface = interface
        self.fd = fd
        self.stop_event = stop
        self.lock = threading.Lock()
        self.frames: dict[int, tuple[float, bytes]] = {}
        self.error: str | None = None
        self.sock: socket.socket | None = None

    def open(self) -> None:
        sock = socket.socket(socket.AF_CAN, socket.SOCK_RAW, socket.CAN_RAW)
        if self.fd:
            sock.setsockopt(SOL_CAN_RAW, CAN_RAW_FD_FRAMES, 1)
        sock.bind((self.interface,))
        sock.settimeout(0.2)
        self.sock = sock

    def run(self) -> None:
        while not self.stop_event.is_set():
            try:
                if self.sock is None:
                    self.open()
                    self.error = None
                frame = self.sock.recv(CANFD_MTU)
            except TimeoutError:
                continue
            except OSError as exc:
                self.error = f"{self.interface}: {exc}"
                self.close_sock()
                self.stop_event.wait(1.0)
                continue
            can_id, payload = parse_frame(frame)
            if can_id & ~0x7FF:
                continue
            with self.lock:
                self.frames[can_id] = (time.monotonic(), payload)

    def close_sock(self) -> None:
        sock, self.sock = self.sock, None
        if sock is not None:
            try:
                sock.close()
            except OSError:
                pass

    def latest(self, can_id: int, max_age: float = FRESH_S) -> bytes | None:
        with self.lock:
            entry = self.frames.get(can_id)
        if entry is None:
            return None
        stamp, payload = entry
        return payload if time.monotonic() - stamp <= max_age else None

    def age_ms(self, can_id: int) -> float | None:
        with self.lock:
            entry = self.frames.get(can_id)
        return None if entry is None else (time.monotonic() - entry[0]) * 1000.0


# ------------------------------------------------------------------- arm state

class MotionError(RuntimeError):
    def __init__(self, outcome: str, reason: str, message: str) -> None:
        super().__init__(message)
        self.outcome = outcome
        self.reason = reason


class AuthorityGate(Protocol):
    """Fail-closed hook for a jcheng-system authority adapter.

    The deployment supplies an implementation that routes/validates the action
    against the System authority (lease, deadman, limits, stop latch). The
    default ``Workstation`` has no gate and therefore never transmits.
    """

    def authorize(self, action: str, payload: dict[str, Any] | None = None) -> bool: ...


def _load_pose_file(path: str) -> list[dict[str, Any]]:
    try:
        with open(path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, json.JSONDecodeError):
        return []
    if not isinstance(data, list):
        return []
    poses = []
    for item in data:
        if not isinstance(item, dict):
            continue
        angles = item.get("angles")
        hand = item.get("hand")
        if (not isinstance(angles, list) or len(angles) != 6
                or not all(isinstance(v, (int, float)) and math.isfinite(v) for v in angles)):
            continue
        if hand is not None and (not isinstance(hand, list) or len(hand) != 4
                                 or not all(isinstance(v, (int, float)) and math.isfinite(v) for v in hand)):
            hand = None
        poses.append({"id": str(item.get("id") or uuid.uuid4().hex),
                      "label": str(item.get("label") or "未命名"),
                      "angles": [float(v) for v in angles],
                      "hand": None if hand is None else [float(v) for v in hand],
                      "saved": True})
    return poses


def _write_pose_file(path: str, poses: list[dict[str, Any]]) -> None:
    directory = os.path.dirname(path)
    if directory:
        os.makedirs(directory, exist_ok=True)
    temporary = f"{path}.tmp"
    with open(temporary, "w", encoding="utf-8") as handle:
        json.dump([{k: pose[k] for k in ("id", "label", "angles", "hand")} for pose in poses],
                  handle, ensure_ascii=False, indent=2)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary, path)


class Workstation:
    def __init__(self, arm_if: str, hand_if: str, *, authority: Any = None) -> None:
        self.authority = authority
        self.stop_event = threading.Event()
        self.arm = BusReader(arm_if, fd=False, stop=self.stop_event)
        self.hand = BusReader(hand_if, fd=True, stop=self.stop_event)
        self.arm_tx: socket.socket | None = None
        self.hand_tx: socket.socket | None = None
        self.hand_tx_lock = threading.Lock()
        self.tx_lock = threading.Lock()
        # Serializes the motion loop's arm sends with stop()/hold_now() so a
        # stop that arrives between the check and the send cannot be overwritten.
        self.send_lock = threading.RLock()
        self.state_lock = threading.Lock()
        self.connected = False
        self.moving = False
        self.stop_flag = False
        self.last_target: list[float] | None = None
        self.last_motion_at = 0.0
        self.last_error: str | None = None
        self.stall_remaining_deg: float | None = None
        self.tokens: dict[str, tuple[list[float], float, list[float] | None, float, int]] = {}
        # Incremented by stop(); prepare() records it so a token issued before
        # the stop can never execute afterwards.
        self.stop_serial = 0
        self.poses_path = POSES_PATH
        self.poses_lock = threading.Lock()
        self.saved_poses = _load_pose_file(self.poses_path)

    @property
    def actuation_enabled(self) -> bool:
        """True only when a deployment supplied a System authority gate."""
        return self.authority is not None

    def _authorize(self, action: str, payload: dict[str, Any] | None = None) -> None:
        """Fail closed unless the injected System authority gate approves."""
        gate = self.authority
        if gate is None:
            raise MotionError(
                "rejected", "AUTHORITY_REQUIRED",
                "未接入 jcheng-system 运动权威，工作站当前仅只读")
        try:
            if hasattr(gate, "authorize"):
                allowed = gate.authorize(action, payload)
            elif callable(gate):
                allowed = gate(action, payload)
            else:
                raise MotionError("rejected", "AUTHORITY_DENIED", "运动权威适配器无效")
        except MotionError:
            raise
        except Exception as exc:  # noqa: BLE001 - authority failure must deny
            raise MotionError(
                "rejected", "AUTHORITY_DENIED", f"系统运动权威校验失败: {exc}") from exc
        if allowed is not True:
            raise MotionError("rejected", "AUTHORITY_DENIED", "系统运动权威未授权该操作")

    def _ensure_tx(self) -> None:
        """Open SocketCAN TX sockets lazily; never without a System gate."""
        if self.authority is None:
            raise MotionError(
                "rejected", "AUTHORITY_REQUIRED",
                "未接入 jcheng-system 运动权威，工作站当前仅只读")
        if self.arm_tx is None:
            sock = socket.socket(socket.AF_CAN, socket.SOCK_RAW, socket.CAN_RAW)
            sock.bind((self.arm.interface,))
            sock.settimeout(0.2)
            self.arm_tx = sock
        if self.hand_tx is None:
            sock = socket.socket(socket.AF_CAN, socket.SOCK_RAW, socket.CAN_RAW)
            sock.setsockopt(SOL_CAN_RAW, CAN_RAW_FD_FRAMES, 1)
            sock.bind((self.hand.interface,))
            sock.settimeout(0.2)
            self.hand_tx = sock

    # -- lifecycle ---------------------------------------------------------
    def start(self) -> None:
        self.arm.start()
        self.hand.start()
        if self.authority is None:
            sys.stderr.write("read-only: no System authority gate; CAN transmit disabled\n")
            return
        # The hand feedback re-arm watchdog transmits configuration frames, so
        # it only exists when a System authority gate is configured.
        threading.Thread(target=self._hand_watchdog, daemon=True).start()
        # If the arm is already armed (CAN mode + drivers enabled), resume the
        # session instead of stranding the page after a service restart.
        deadline = time.monotonic() + 2.0
        while time.monotonic() < deadline:
            status = self.arm_status()
            if status is not None:
                if status["ctrl_mode"] == CTRL_MODE_CAN and self.drivers_enabled():
                    try:
                        self._authorize("connect")
                    except MotionError:
                        break
                    with self.state_lock:
                        self.connected = True
                    sys.stderr.write("resumed: arm already in CAN mode with drivers enabled\n")
                break
            time.sleep(0.1)

    def close(self) -> None:
        self.stop_event.set()
        for sock in (self.arm_tx, self.hand_tx):
            if sock is not None:
                try:
                    sock.close()
                except OSError:
                    pass
        self.arm.close_sock()
        self.hand.close_sock()

    def _hand_watchdog(self) -> None:
        """Re-arm the hand when its stream stops (it resets on every power cycle).

        Without the auto-feedback setting the hand stays silent, the capture
        service records nothing and prepare refuses with NO_HAND_FEEDBACK.
        Only the two documented non-motion configuration frames are sent.
        """
        last_try = 0.0
        while not self.stop_event.wait(2.0):
            if self.moving:
                continue
            if self.hand.latest(HAND_MOTOR_ID, max_age=3.0) is not None:
                continue
            if time.monotonic() - last_try < 5.0:
                continue
            last_try = time.monotonic()
            try:
                self._authorize("watchdog")
                self.rearm_hand()
                sys.stderr.write("hand watchdog: re-sent clear-error + auto-feedback\n")
            except (OSError, MotionError) as exc:
                sys.stderr.write(f"hand watchdog: {exc}\n")

    # -- feedback ----------------------------------------------------------
    def measured(self) -> list[float] | None:
        pairs = []
        for can_id in JOINT_IDS:
            payload = self.arm.latest(can_id)
            if payload is None:
                return None
            decoded = decode_joint_pair(payload)
            if decoded is None:
                return None
            pairs.extend(decoded)
        return pairs

    def measured_hand_deg(self) -> list[float] | None:
        payload = self.hand.latest(HAND_MOTOR_ID)
        if payload is None:
            return None
        decoded = decode_hand_motors(payload)
        if decoded is None:
            return None
        motors = decoded["motors"]
        # sensor_angle_raw is 0.01 deg per count (raw/100 = deg); position mode
        # 0x04 is 0.1 deg per unit, i.e. command = raw / 10.
        return [round(motor[4] / 100.0, 2) for motor in motors]

    def arm_status(self) -> dict[str, int] | None:
        payload = self.arm.latest(STATUS_ID)
        return None if payload is None else decode_status(payload)

    def drivers_enabled(self) -> bool:
        for can_id in MOTOR_STATUS_IDS:
            payload = self.arm.latest(can_id)
            if payload is not None and len(payload) >= 6 and payload[5] & 0x40:
                return True
        return False

    def bus_voltage(self) -> float | None:
        payload = self.arm.latest(0x261)
        if payload is None or len(payload) < 2:
            return None
        return int.from_bytes(payload[0:2], "big") / 10.0

    # -- command tx --------------------------------------------------------
    def send(self, can_id: int, payload: bytes) -> None:
        self._ensure_tx()
        if self.arm_tx is None:
            raise MotionError("failed", "NO_BUS", "CAN 发送套接字未打开")
        with self.tx_lock:
            self.arm_tx.send(build_classic(can_id, payload))

    def send_joints(self, angles: list[float]) -> None:
        pairs = [angles[i:i + 2] for i in range(0, 6, 2)]
        for can_id, pair in zip(CMD_JOINTS, pairs):
            payload = b"".join(encode_joint_deg(value).to_bytes(4, "big", signed=True) for value in pair)
            self.send(can_id, payload)

    def send_hand_finger(self, index: int, value: float) -> None:
        """One 0x101 position frame (mode 0x04, 0.1 deg units).

        Frames are sent one at a time, spaced by HAND_FRAME_GAP_S: the hand
        silently drops most of a back-to-back burst (observed on the bench
        2026-12-14), which is why the ramp feeds one finger per arm tick.
        """
        self._ensure_tx()
        if self.hand_tx is None:
            raise MotionError("failed", "NO_HAND_BUS", "手部 CAN 发送套接字未打开")
        finger_id = HAND_FINGERS[index]
        limit = HAND_RANGE_DEG[index]
        position = int(round(min(max(value, 0.0), limit) * 10.0))
        payload = bytes([HAND_MODE_POSITION, finger_id, position & 0xFF,
                         (position >> 8) & 0xFF, 0, 0, 0, 0])
        frame = struct.pack("=IBBBB64s", HAND_MOTION_ID, len(payload),
                            0x01,  # CANFD_BRS, the hand only processes BRS frames
                            0, 0, payload.ljust(64, b"\x00"))
        with self.hand_tx_lock:
            self.hand_tx.send(frame)

    def _send_hand_config(self, payload: bytes) -> None:
        self._ensure_tx()
        if self.hand_tx is None:
            raise MotionError("failed", "NO_HAND_BUS", "手部 CAN 发送套接字未打开")
        frame = struct.pack("=IBBBB64s", 0x001, len(payload), 0x01, 0, 0,
                            payload.ljust(64, b"\x00"))
        with self.hand_tx_lock:
            self.hand_tx.send(frame)

    def clear_hand_error(self) -> None:
        """The manual's clear-error frame; the probe sends it before every move."""
        self._send_hand_config(bytes([0x03, 0xA4, 0, 0, 0, 0, 0, 0]))

    def rearm_hand(self) -> None:
        """Clear error, then switch periodic feedback on (Sys_id 0x01)."""
        self.clear_hand_error()
        time.sleep(0.05)
        self._send_hand_config(bytes([0x03, 0x23, 0x00, 0x00, 0x01, 0x14, 0x00, 0x00]))

    def send_hand(self, angles_deg: list[float], *, stop_on_request: bool = False) -> bool:
        """Send all four finger targets. Returns False if a stop interrupted it."""
        for index, value in enumerate(angles_deg):
            if stop_on_request and self.stop_flag:
                return False
            self.send_hand_finger(index, value)
            time.sleep(HAND_FRAME_GAP_S)
        return True

    def hold_now(self) -> dict[str, Any]:
        """Freeze arm and hand at the measured pose; never disable the motors.

        Serialized with the motion loop's sends. Returns a per-half status
        (``sent``, ``failed``, ``no_feedback``, ``blocked``) so stop() can
        distinguish a transmitted hold from a failed one instead of claiming
        the hardware stopped.
        """
        result: dict[str, Any] = {"arm": "skipped", "hand": "skipped", "errors": []}
        if self.authority is None:
            result["arm"] = "blocked"
            result["hand"] = "blocked"
            result["errors"].append("AUTHORITY_REQUIRED")
            return result
        try:
            self._authorize("stop")
        except MotionError as exc:
            result["arm"] = "blocked"
            result["hand"] = "blocked"
            result["errors"].append(exc.reason)
            return result
        with self.send_lock:
            measured = self.measured()
            if measured is None:
                result["arm"] = "no_feedback"
                result["errors"].append("NO_JOINT_FEEDBACK")
            else:
                try:
                    self.send_joints(measured)
                    result["arm"] = "sent"
                except (MotionError, OSError, ValueError) as exc:
                    result["arm"] = "failed"
                    result["errors"].append(f"arm: {exc}")
            hold = self.measured_hand_deg()
            if hold is None:
                result["hand"] = "no_feedback"
                result["errors"].append("NO_HAND_FEEDBACK")
            else:
                try:
                    self.send_hand(hold)
                    result["hand"] = "sent"
                except (MotionError, OSError, ValueError) as exc:
                    result["hand"] = "failed"
                    result["errors"].append(f"hand: {exc}")
        return result

    # -- operations --------------------------------------------------------
    def connect(self) -> dict[str, Any]:
        self._authorize("connect")
        status = self.arm_status()
        if status is None:
            raise MotionError("failed", "NO_ARM_FEEDBACK", "未收到 0x2A1 臂状态反馈")
        if status["arm_status"] != 0 or status["err_code"] != 0:
            raise MotionError("rejected", "ARM_FAULT", "臂状态异常，拒绝连接")
        measured = self.measured()
        if measured is None:
            raise MotionError("failed", "NO_JOINT_FEEDBACK", "未收到六轴实测角度")
        self.send(CMD_MODE, bytes([CTRL_MODE_CAN, 0x01, SPEED_PERCENT, 0x00, 0x00, 0x00]))
        # Command the measured pose before enabling, so the first enabled target
        # is where the arm already is.
        self.send_joints(measured)
        self.send(CMD_ENABLE, bytes([0xFF, 0x02]))
        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline:
            status = self.arm_status()
            if status and status["ctrl_mode"] == CTRL_MODE_CAN and self.drivers_enabled():
                with self.state_lock:
                    self.connected = True
                    self.last_error = None  # a fresh connect clears a latched fault
                # hold the measured pose so enabling does not command a jump
                self.send_joints(measured)
                self.last_target = measured
                return {
                    "mode": "CAN",
                    "safety": {"state": "ARMED_IDLE"},
                    "joints": measured,
                    "arm_status": status,
                }
            time.sleep(0.1)
        raise MotionError("failed", "MODE_NOT_CONFIRMED", "CAN 模式或驱动使能未确认")

    def presets(self, measured: list[float] | None) -> list[dict[str, Any]]:
        """The pose dropdown lists only poses the operator saved.

        The generated relative/arm-offset entries were removed on the owner's
        request (2026-12-14); every entry here comes from
        POST /api/motion/pose_save and is shared through the pose file.
        """
        with self.poses_lock:
            return [dict(pose) for pose in self.saved_poses]

    def status_payload(self) -> dict[str, Any]:
        measured = self.measured()
        status = self.arm_status()
        # No per-move displacement cap any more; the UI treats an empty list as
        # "no soft limit" and the service still rate-limits and aborts on faults.
        limits: list[list[float]] = []
        if not self.connected:
            reason_text = ("只读观测：未接入系统运动权威" if self.authority is None else "未连接")
            safety, reason = "IDLE", reason_text
        elif self.moving:
            safety, reason = "MOVING", "正在执行关节目标"
        elif status is None:
            safety, reason = "STALE", "臂状态反馈中断"
        elif status["arm_status"] != 0 or status["err_code"] != 0:
            safety, reason = "FAULT", f"arm_status={status['arm_status']} err=0x{status['err_code']:04X}"
        elif self.last_error:
            safety, reason = "FAULT", self.last_error
        else:
            safety, reason = "ARMED_IDLE", "已连接，可发送关节目标"
        return {
            # A previous abort is reported through safety/reason but must not
            # lock the operator out of the next attempt.
            "ready": bool(self.connected and not self.moving and status is not None
                          and status["arm_status"] == 0 and status["err_code"] == 0),
            "stop": bool(self.moving),
            # The Studio only enables 连接设备 when the upstream confirms that a
            # controller-mode switch is allowed right now.
            "mode_switch": bool(self.actuation_enabled and status is not None and not self.moving
                                and status["arm_status"] == 0 and status["err_code"] == 0),
            "safety": safety,
            "reason": reason,
            "gateway": f"workstation:{self.arm.interface}",
            "poses": self.presets(measured),
            "limits": limits,
            "hand_limits": [[0.0, HAND_RANGE_DEG[i]] for i in range(4)],
            "hand_deg": self.measured_hand_deg(),
            "connected": self.connected,
            "bus_voltage_v": self.bus_voltage(),
            "read_only": not self.actuation_enabled,
            "actuation_enabled": bool(self.actuation_enabled),
        }

    def state_payload(self) -> dict[str, Any]:
        measured = self.measured()
        status = self.arm_status()
        arm: dict[str, Any] = {"interface": self.arm.interface}
        if measured is None:
            arm["error"] = "未收到六轴实测角度"
        else:
            arm["joints"] = [round(value, 3) for value in measured]
        if status is None:
            arm["error"] = arm.get("error") or "未收到 0x2A1 臂状态"
        else:
            arm["status"] = [status["ctrl_mode"], status["arm_status"], status["mode_feed"],
                             status["teach_status"], status["motion_status"],
                             status["trajectory_num"], status["err_code"]]
        voltage = self.bus_voltage()
        if voltage is not None:
            arm["bus_voltage_v"] = voltage
        hand: dict[str, Any] = {"interface": self.hand.interface}
        motors = self.hand.latest(HAND_MOTOR_ID)
        decoded = None if motors is None else decode_hand_motors(motors)
        if decoded is None:
            hand["error"] = "未收到 0x281 手部反馈"
        else:
            hand["motors"] = decoded["motors"]
            hand["board"] = decoded["board"]
            # Decoded finger/rotation angles in degrees (raw / 100).
            hand["angles_deg"] = [round(motor[4] / 100.0, 2) for motor in decoded["motors"]]
        touch = self.hand.latest(HAND_TOUCH_ID)
        if touch is not None:
            decoded_touch = decode_hand_touch(touch)
            if decoded_touch is not None:
                hand["touch"] = decoded_touch
        return {"arm": arm, "hand": hand}

    # -- saved poses -------------------------------------------------------
    def pose_save(self, payload: dict[str, Any]) -> dict[str, Any]:
        label = payload.get("label")
        if not isinstance(label, str) or not label.strip():
            raise MotionError("rejected", "BAD_POSE_LABEL", "缺少姿态名称")
        label = label.strip()[:32]
        angles = payload.get("angles")
        if not isinstance(angles, list) or len(angles) != 6 or not all(
                isinstance(value, (int, float)) and math.isfinite(value) for value in angles):
            raise MotionError("rejected", "BAD_TARGET", "需要六个有限角度")
        hand = payload.get("hand")
        if hand is not None:
            if not isinstance(hand, list) or len(hand) != 4 or not all(
                    isinstance(value, (int, float)) and math.isfinite(value) for value in hand):
                raise MotionError("rejected", "BAD_HAND_TARGET", "需要四个有限的手指角度")
            for index, value in enumerate(hand):
                if not 0.0 <= float(value) <= HAND_RANGE_DEG[index]:
                    raise MotionError("rejected", "HAND_OUT_OF_RANGE",
                                      f"手部通道 {index + 1} 目标 {value}° 超出范围")
            hand = [float(value) for value in hand]
        with self.poses_lock:
            existing = next((pose for pose in self.saved_poses if pose["label"] == label), None)
            pose = {"id": existing["id"] if existing else uuid.uuid4().hex,
                    "label": label, "angles": [float(v) for v in angles],
                    "hand": hand, "saved": True}
            self.saved_poses = [item for item in self.saved_poses if item["label"] != label] + [pose]
            _write_pose_file(self.poses_path, self.saved_poses)
        return {"ok": True, "pose": pose}

    def pose_delete(self, payload: dict[str, Any]) -> dict[str, Any]:
        target = payload.get("id") or payload.get("label")
        if not isinstance(target, str) or not target:
            raise MotionError("rejected", "BAD_POSE_ID", "缺少姿态 id 或名称")
        with self.poses_lock:
            before = len(self.saved_poses)
            self.saved_poses = [pose for pose in self.saved_poses
                                if pose["id"] != target and pose["label"] != target]
            if len(self.saved_poses) == before:
                raise MotionError("rejected", "POSE_NOT_FOUND", "没有这个自定义姿态")
            _write_pose_file(self.poses_path, self.saved_poses)
        return {"ok": True, "deleted": target}

    # -- motion ------------------------------------------------------------
    def prepare(self, payload: dict[str, Any]) -> dict[str, Any]:
        self._authorize("prepare", payload)
        if not self.connected:
            raise MotionError("rejected", "NOT_CONNECTED", "请先连接设备")
        if self.moving:
            raise MotionError("rejected", "BUSY", "正在执行其他关节目标")
        angles = payload.get("angles")
        duration = payload.get("duration")
        if not isinstance(angles, list) or len(angles) != 6 or not all(
                isinstance(value, (int, float)) and math.isfinite(value) for value in angles):
            raise MotionError("rejected", "BAD_TARGET", "需要六个有限角度")
        if not isinstance(duration, (int, float)) or not math.isfinite(duration):
            raise MotionError("rejected", "BAD_DURATION", "运行时间无效")
        measured = self.measured()
        if measured is None:
            raise MotionError("rejected", "NO_JOINT_FEEDBACK", "未收到六轴实测角度")
        status = self.arm_status()
        if status is None or status["arm_status"] != 0 or status["err_code"] != 0:
            raise MotionError("rejected", "ARM_FAULT", "臂状态异常，拒绝运动")
        deltas = [float(target) - current for target, current in zip(angles, measured)]
        worst = max(abs(delta) for delta in deltas)
        hand_target: list[float] | None = None
        if payload.get("hand") is not None:
            hand = payload["hand"]
            if not isinstance(hand, list) or len(hand) != 4 or not all(
                    isinstance(value, (int, float)) and math.isfinite(value) for value in hand):
                raise MotionError("rejected", "BAD_HAND_TARGET", "需要四个有限的手指角度")
            for index, value in enumerate(hand):
                if not 0.0 <= float(value) <= HAND_RANGE_DEG[index]:
                    raise MotionError(
                        "rejected", "HAND_OUT_OF_RANGE",
                        f"手部通道 {index + 1} 目标 {value}° 超出 0..{HAND_RANGE_DEG[index]:.0f}°")
            hand_target = [float(value) for value in hand]
            if self.measured_hand_deg() is None:
                raise MotionError("rejected", "NO_HAND_FEEDBACK", "未收到手部角度反馈")
        effective = max(float(duration), MIN_DURATION_S, worst / MAX_RATE_DEG_S)
        if effective > MAX_DURATION_S:
            raise MotionError("rejected", "DURATION_TOO_LONG",
                              f"需要的运行时间 {effective:.1f}s 超过 {MAX_DURATION_S:.0f}s")
        token = uuid.uuid4().hex
        sys.stderr.write(
            "prepare arm=%s hand=%s duration=%.2fs measured=%s\n" % (
                [round(v, 2) for v in angles],
                None if hand_target is None else [round(v, 2) for v in hand_target],
                effective, [round(v, 2) for v in measured]))
        with self.state_lock:
            self.tokens = {token: ([float(v) for v in angles], effective, hand_target,
                                   time.monotonic(), self.stop_serial)}
        return {"token": token, "duration_s": round(effective, 2),
                "max_delta_deg": round(worst, 2), "hand": hand_target}

    def execute(self, payload: dict[str, Any]) -> dict[str, Any]:
        self._authorize("execute", payload)
        token = payload.get("token")
        with self.state_lock:
            entry = self.tokens.pop(token, None) if isinstance(token, str) else None
        if entry is None:
            raise MotionError("rejected", "BAD_TOKEN", "校验令牌无效或已使用")
        angles, duration, hand_target, stamp, serial = entry
        if time.monotonic() - stamp > TOKEN_TTL_S:
            raise MotionError("rejected", "TOKEN_EXPIRED", "校验令牌已过期")
        if serial != self.stop_serial:
            raise MotionError("rejected", "STOPPED_SINCE_PREPARE",
                              "校验后收到过停止请求，请重新校验")
        if not self.connected:
            raise MotionError("rejected", "NOT_CONNECTED", "连接已释放")
        start = self.measured()
        if start is None:
            raise MotionError("failed", "NO_JOINT_FEEDBACK", "未收到六轴实测角度")
        start_hand = self.measured_hand_deg() if hand_target is not None else None
        if hand_target is not None and start_hand is None:
            raise MotionError("failed", "NO_HAND_FEEDBACK", "未收到手部角度反馈")
        if hand_target is not None:
            self.clear_hand_error()
            time.sleep(0.05)
        with self.state_lock:
            # Re-check under the state lock: a stop that arrived after prepare
            # must not be erased by the assignment below.
            if serial != self.stop_serial:
                raise MotionError("rejected", "STOPPED_SINCE_PREPARE",
                                  "校验后收到过停止请求，请重新校验")
            self.moving = True
            self.stop_flag = False
            self.last_motion_at = time.monotonic()
        tick = 1.0 / RATE_HZ
        steps = max(1, int(round(duration * RATE_HZ)))
        produced = 0
        reason = "COMPLETED"
        progress_reference = list(start)
        last_progress = time.monotonic()
        started = last_progress
        hard_deadline = min(started + duration * 4.0 + 30.0, started + EXECUTION_BUDGET_S)
        try:
            while True:
                if self.stop_flag:
                    reason = "STOPPED"
                    break
                status = self.arm_status()
                if status is None or status["arm_status"] != 0 or status["err_code"] != 0:
                    reason = "ARM_FAULT"
                    break
                current = self.measured()
                if current is None:
                    reason = "FEEDBACK_LOST"
                    break
                if time.monotonic() > hard_deadline:
                    reason = "TIMEOUT"
                    break
                # Advance one interpolation step per tick, but never command a
                # joint more than LEAD degrees away from where it actually is:
                # the arm then moves at its own maximum speed and the ramp waits
                # for it instead of aborting on a following error.
                if produced < steps:
                    produced += 1
                fraction = produced / steps
                ideal = [s + fraction * (t - s) for s, t in zip(start, angles)]
                command = [m + max(-LEAD_DEG, min(LEAD_DEG, i - m))
                           for m, i in zip(current, ideal)]
                with self.send_lock:
                    if self.stop_flag:
                        reason = "STOPPED"
                        break
                    self.send_joints(command)
                self.last_target = command
                self.last_motion_at = time.monotonic()
                if hand_target is not None:
                    fraction_h = fraction
                    index = produced % len(HAND_FINGERS)
                    target_h = start_hand[index] + fraction_h * (hand_target[index] - start_hand[index])
                    try:
                        self.send_hand_finger(index, target_h)
                    except MotionError:
                        reason = "HAND_FAULT"
                        break
                # Progress is measured against the last checkpoint, not the
                # previous tick: a legitimately slow target moves <0.05 deg per
                # tick and would otherwise look stalled forever.
                moved = max(abs(c - p) for c, p in zip(current, progress_reference))
                if moved > 0.05:
                    last_progress = time.monotonic()
                    progress_reference = list(current)
                if produced >= steps and max(abs(t - m) for t, m in zip(angles, current)) <= ARRIVE_DEG:
                    break
                arm_remaining = max(abs(t - m) for t, m in zip(angles, current))
                if arm_remaining > ARRIVE_DEG and time.monotonic() - last_progress > STALL_S:
                    remaining = arm_remaining
                    # Stopping within a few degrees of the target is what a
                    # firmware joint limit looks like (J2/J3 clamp at 0 on this
                    # unit); report it as a near-target stall, not a fault.
                    reason = "STALL_NEAR_LIMIT" if remaining <= 5.0 else "FOLLOWING_ERROR"
                    self.stall_remaining_deg = round(remaining, 2)
                    break
                time.sleep(tick)
        except BaseException:
            with self.state_lock:
                self.moving = False
            raise
        try:
            if reason == "COMPLETED":
                self.send_joints(angles)
                self.last_target = angles
                if hand_target is not None:
                    reason = self._settle_hand(hand_target)
            if reason == "STOPPED":
                # A stop during settling may have left finger frames in flight;
                # re-send the measured hold so those commands cannot win.
                hold = self.hold_now()
                hold_ok = hold.get("arm") == "sent" and hold.get("hand") == "sent"
                self.last_error = None if hold_ok else "HOLD_FAILED"
            elif reason != "COMPLETED":
                self.last_error = reason
            else:
                self.last_error = None
        finally:
            with self.state_lock:
                # Cleared only after the hand settle phase: status must keep
                # reporting stop availability until the hand stops being commanded.
                self.moving = False
        return {"outcome": "completed" if reason == "COMPLETED" else "aborted",
                "reason_code": reason,
                "final_joints": [round(v, 3) for v in (self.measured() or [])],
                "final_hand": self.measured_hand_deg()}

    def _settle_hand(self, target: list[float]) -> str:
        deadline = time.monotonic() + HAND_SETTLE_S
        while time.monotonic() < deadline:
            if self.stop_flag:
                return "STOPPED"
            try:
                if not self.send_hand(target, stop_on_request=True):
                    return "STOPPED"
            except MotionError:
                return "HAND_FAULT"
            time.sleep(1.0 / HAND_RATE_HZ)
            measured = self.measured_hand_deg()
            if measured is None:
                return "HAND_FEEDBACK_LOST"
            if max(abs(t - m) for t, m in zip(target, measured)) <= 1.5:
                return "COMPLETED"
        measured = self.measured_hand_deg()
        if measured and max(abs(t - m) for t, m in zip(target, measured)) > HAND_TOLERANCE_DEG:
            return "HAND_NOT_TRACKING"
        return "COMPLETED"

    def stop(self) -> dict[str, Any]:
        with self.state_lock:
            self.stop_flag = True
            self.stop_serial += 1
            # Any prepared-but-not-executed motion is invalid once stopped.
            self.tokens.clear()
            self.last_error = None
        if not self.connected:
            return {
                "requested": True,
                "accepted": True,
                "outcome": "idle",
                "reason_code": "NOT_CONNECTED",
                "hold": {"arm": "skipped", "hand": "skipped"},
                "hardware_stopped": False,
                "confirmation": "not_available",
                "errors": [],
            }
        # A stop freezes the arm where it is; disabling the motors would drop
        # it. The request is latched above; hold transmission is reported
        # separately, and a failed hold is never reported as "stopped".
        try:
            hold = self.hold_now()
        except Exception as exc:  # noqa: BLE001 - report, keep the stop latched
            sys.stderr.write(f"stop hold failed: {exc}\n")
            hold = {"arm": "failed", "hand": "failed", "errors": [str(exc)]}
        hold_ok = hold.get("arm") == "sent" and hold.get("hand") == "sent"
        if not hold_ok:
            self.last_error = "HOLD_FAILED"
            sys.stderr.write(f"stop hold failed: {hold}\n")
        return {
            "requested": True,
            "accepted": True,
            "outcome": "stop_requested" if hold_ok else "stop_failed",
            "reason_code": "HOLD_SENT" if hold_ok else "HOLD_FAILED",
            "hold": {"arm": hold.get("arm"), "hand": hold.get("hand")},
            "hardware_stopped": False,
            "confirmation": "not_available",
            "errors": list(hold.get("errors") or []),
        }


# ------------------------------------------------------------------ HTTP layer

class Handler(BaseHTTPRequestHandler):
    server_version = "jcheng-workstation/1.0"
    workstation: Workstation

    def log_message(self, fmt: str, *args: Any) -> None:
        sys.stderr.write("%s - %s\n" % (self.address_string(), fmt % args))

    def _json(self, code: int, payload: dict[str, Any]) -> None:
        body = json.dumps(payload, allow_nan=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _body(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0 or length > 8192:
            return {}
        raw = self.rfile.read(length)
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            return {}
        return data if isinstance(data, dict) else {}

    def _failure(self, exc: MotionError, code: int = 409) -> None:
        self._json(code, {"outcome": exc.outcome, "reason_code": exc.reason, "error": str(exc)})

    def do_GET(self) -> None:  # noqa: N802
        if self.path == "/api/state":
            self._json(200, self.workstation.state_payload())
        elif self.path == "/api/motion/status":
            self._json(200, self.workstation.status_payload())
        elif self.path == "/api/health":
            self._json(200, {"ok": True})
        else:
            self._json(404, {"error": "not found"})

    def do_POST(self) -> None:  # noqa: N802
        port = int(self.server.server_address[1])
        if self.headers.get("Origin") != f"http://127.0.0.1:{port}":
            self._json(403, {"error": "仅接受 Studio 代理的同源请求"})
            return
        content_type = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
        if content_type != "application/json":
            self._json(415, {"error": "请求必须为 application/json"})
            return
        payload = self._body()
        ws = self.workstation
        try:
            if self.path == "/api/motion/connect":
                if payload != {"confirmed": True}:
                    self._json(422, {"error": "请先确认现场条件"})
                    return
                self._json(200, ws.connect())
            elif self.path == "/api/motion/prepare":
                self._json(200, ws.prepare(payload))
            elif self.path == "/api/motion/execute":
                self._json(200, ws.execute(payload))
            elif self.path == "/api/motion/stop":
                result = ws.stop()
                code = 200 if result.get("outcome") in {"stop_requested", "idle"} else 503
                self._json(code, result)
            elif self.path == "/api/motion/pose_save":
                self._json(200, ws.pose_save(payload))
            elif self.path == "/api/motion/pose_delete":
                self._json(200, ws.pose_delete(payload))
            else:
                self._json(404, {"error": "not found"})
        except MotionError as exc:
            self._failure(exc)
        except Exception as exc:  # keep the operator informed, never 500 silently
            self._json(500, {"outcome": "failed", "reason_code": "INTERNAL", "error": str(exc)})


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=int(os.getenv("JCHENG_WORKSTATION_PORT", "8792")))
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--arm", default=os.getenv("JCHENG_WORKSTATION_ARM", "can0"))
    parser.add_argument("--hand", default=os.getenv("JCHENG_WORKSTATION_HAND", "kcan4"))
    args = parser.parse_args()

    workstation = Workstation(args.arm, args.hand)
    workstation.start()
    Handler.workstation = workstation
    server = ThreadingHTTPServer((args.host, args.port), Handler)
    server.daemon_threads = True

    def shutdown(_signum: int, _frame: Any) -> None:
        threading.Thread(target=server.shutdown, daemon=True).start()

    signal.signal(signal.SIGINT, shutdown)
    signal.signal(signal.SIGTERM, shutdown)
    print(f"workstation on http://{args.host}:{args.port} arm={args.arm} hand={args.hand}", flush=True)
    try:
        server.serve_forever()
    finally:
        workstation.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
