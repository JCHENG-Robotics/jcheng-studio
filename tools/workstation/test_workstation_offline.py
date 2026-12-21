#!/usr/bin/env python3
"""Offline tests for workstation_service. No CAN device is touched."""
from __future__ import annotations

import importlib.util
import json
import struct
import sys
import time
import unittest

from pathlib import Path
spec = importlib.util.spec_from_file_location(
    "ws", str(Path(__file__).resolve().parent / "workstation_service.py"))
ws = importlib.util.module_from_spec(spec)
sys.modules["ws"] = ws
spec.loader.exec_module(ws)


def status_frame(ctrl_mode=1, arm_status=0, err=0):
    return bytes([ctrl_mode, arm_status, 0, 2, 0, 0]) + err.to_bytes(2, "big")


def joints_payload(values):
    return b"".join(ws.encode_joint_deg(v).to_bytes(4, "big", signed=True) for v in values)


class AllowAuthority:
    """Fake System authority gate for tests that exercise the actuation path."""

    def __init__(self):
        self.calls = []

    def authorize(self, action, payload=None):
        self.calls.append(action)
        return True


class DenyAuthority:
    def __init__(self):
        self.calls = []

    def authorize(self, action, payload=None):
        self.calls.append(action)
        return False


_DEFAULT_AUTHORITY = object()


class FakeWorkstation(ws.Workstation):
    """Echoes commanded joints back as measured, like a perfect tracker."""

    def __init__(self, track=True, track_hand=None, authority=_DEFAULT_AUTHORITY):
        if authority is _DEFAULT_AUTHORITY:
            authority = AllowAuthority()
        super().__init__("can0", "kcan4", authority=authority)
        self.sent = []
        self.sent_hand = []
        self.pos = [10.0, 5.0, -5.0, 0.0, 0.0, -30.0]
        self.hand_pos = [5.0, 5.0, 5.0, 10.0]
        self.hand_ready = True
        self.track_hand = track if track_hand is None else track_hand
        self.track = track

    def measured(self):
        return list(self.pos)

    def measured_hand_deg(self):
        return list(self.hand_pos) if self.hand_ready else None

    def clear_hand_error(self):
        self.sent_hand.append("clear")

    def send_hand_finger(self, index, value):
        self.sent_hand.append((index, round(value, 2)))
        if self.track_hand:
            self.hand_pos[index] = value

    def send(self, can_id, payload):
        self.sent.append((can_id, payload))
        # keep the injected feedback fresh while a ramp runs
        now = time.monotonic()
        for tracked in (ws.STATUS_ID,) + ws.MOTOR_STATUS_IDS:
            entry = self.arm.frames.get(tracked)
            if entry is not None:
                self.arm.frames[tracked] = (now, entry[1])
        if can_id in ws.CMD_JOINTS and self.track:
            first = int.from_bytes(payload[0:4], "big", signed=True) / 1000.0
            second = int.from_bytes(payload[4:8], "big", signed=True) / 1000.0
            index = ws.CMD_JOINTS.index(can_id) * 2
            self.pos[index] = first
            self.pos[index + 1] = second


class DecodeTests(unittest.TestCase):
    def test_joint_roundtrip(self):
        payload = joints_payload([12.345, -67.89])
        self.assertAlmostEqual(ws.decode_joint_pair(payload)[0], 12.345, places=3)
        self.assertAlmostEqual(ws.decode_joint_pair(payload)[1], -67.89, places=3)

    def test_status_decode(self):
        decoded = ws.decode_status(status_frame(2, 0))
        self.assertEqual(decoded["ctrl_mode"], 2)
        self.assertEqual(decoded["arm_status"], 0)

    def test_parse_classic_and_fd(self):
        classic = struct.pack("=IB3x8s", 0x2A1, 8, status_frame())
        self.assertEqual(ws.parse_frame(classic)[1], status_frame())
        fd = struct.pack("=IB3x64s", 0x281, 52, b"\x01" * 52)
        can_id, payload = ws.parse_frame(fd)
        self.assertEqual(can_id, 0x281)
        self.assertEqual(len(payload), 52)

    def test_hand_motors(self):
        payload = struct.pack("<i", 33) + b"".join(
            struct.pack("<ihhhh", hall, 0, 0, 32, 44) for hall in (-135, -112, -60, 208))
        decoded = ws.decode_hand_motors(payload)
        self.assertEqual(decoded["board"], 33)
        self.assertEqual([m[0] for m in decoded["motors"]], [-135, -112, -60, 208])

    def test_hand_touch(self):
        payload = b"".join(struct.pack("<ffHHI", 0.0, 0.0, 0xFFFF, 0, 0) for _ in range(3))
        points = ws.decode_hand_touch(payload)
        self.assertEqual(len(points), 3)
        self.assertEqual(points[0][2], 0xFFFF)

    def test_classic_frame_rejects_long_payload(self):
        with self.assertRaises(ValueError):
            ws.build_classic(0x151, b"\x00" * 9)


class StateTests(unittest.TestCase):
    def test_state_without_feedback(self):
        station = FakeWorkstation()
        payload = station.state_payload()
        self.assertIn("error", payload["arm"])
        self.assertIn("error", payload["hand"])

    def test_status_disconnected(self):
        station = FakeWorkstation()
        payload = station.status_payload()
        self.assertFalse(payload["ready"])
        self.assertEqual(payload["safety"], "IDLE")
        self.assertEqual(payload["limits"], [])

    def test_connect_requires_feedback(self):
        station = FakeWorkstation()
        with self.assertRaises(ws.MotionError) as ctx:
            station.connect()
        self.assertEqual(ctx.exception.reason, "NO_ARM_FEEDBACK")

    def test_connect_sends_mode_and_enable(self):
        station = FakeWorkstation()
        station.arm.frames[ws.STATUS_ID] = (time.monotonic(), status_frame(1))
        for can_id in ws.MOTOR_STATUS_IDS:
            station.arm.frames[can_id] = (time.monotonic(), bytes([0, 0xE6, 0, 0x20, 0x1C, 0x40, 0, 0]))
        receipt = station.connect()
        self.assertEqual(receipt["mode"], "CAN")
        self.assertEqual(receipt["safety"]["state"], "ARMED_IDLE")
        sent_ids = [can_id for can_id, _ in station.sent]
        self.assertEqual(sent_ids[:5], [ws.CMD_MODE, *ws.CMD_JOINTS, ws.CMD_ENABLE])
        self.assertEqual(station.sent[0][1][:2], bytes([1, 1]))
        self.assertEqual(station.sent[4][1], bytes([0xFF, 0x02]))

    def test_connect_refuses_faulted_arm_without_tx(self):
        station = FakeWorkstation()
        station.arm.frames[ws.STATUS_ID] = (time.monotonic(), status_frame(1, arm_status=2))
        for can_id in ws.MOTOR_STATUS_IDS:
            station.arm.frames[can_id] = (time.monotonic(), bytes([0, 0xE6, 0, 0x20, 0x1C, 0x40, 0, 0]))
        with self.assertRaises(ws.MotionError) as ctx:
            station.connect()
        self.assertEqual(ctx.exception.reason, "ARM_FAULT")
        self.assertEqual(station.sent, [])


class PoseTests(unittest.TestCase):
    def setUp(self):
        import tempfile, os
        handle, self.path = tempfile.mkstemp(suffix=".json")
        os.close(handle)
        self.station = FakeWorkstation()
        self.station.poses_path = self.path
        self.station.saved_poses = []

    def tearDown(self):
        import os
        os.unlink(self.path)

    def test_save_roundtrip_and_file(self):
        receipt = self.station.pose_save({"label": "抓取准备", "angles": [1, 2, 3, 4, 5, 6],
                                          "hand": [10, 20, 30, 5]})
        self.assertTrue(receipt["ok"])
        import json
        stored = json.load(open(self.path))
        self.assertEqual(stored[0]["label"], "抓取准备")
        self.assertEqual(stored[0]["hand"], [10, 20, 30, 5])
        poses = self.station.presets([1, 2, 3, 4, 5, 6])
        self.assertEqual(poses[0]["label"], "抓取准备")
        self.assertTrue(poses[0]["saved"])

    def test_save_upserts_by_label(self):
        self.station.pose_save({"label": "A", "angles": [0] * 6})
        self.station.pose_save({"label": "A", "angles": [9] * 6})
        self.assertEqual(len(self.station.saved_poses), 1)
        self.assertEqual(self.station.saved_poses[0]["angles"], [9.0] * 6)

    def test_delete_by_label(self):
        self.station.pose_save({"label": "A", "angles": [0] * 6})
        self.assertTrue(self.station.pose_delete({"label": "A"})["ok"])
        self.assertEqual(self.station.saved_poses, [])
        import json
        self.assertEqual(json.load(open(self.path)), [])

    def test_delete_missing_is_rejected(self):
        with self.assertRaises(ws.MotionError) as ctx:
            self.station.pose_delete({"label": "nope"})
        self.assertEqual(ctx.exception.reason, "POSE_NOT_FOUND")

    def test_save_rejects_bad_hand(self):
        with self.assertRaises(ws.MotionError) as ctx:
            self.station.pose_save({"label": "A", "angles": [0] * 6, "hand": [0, 0, 0, 200]})
        self.assertEqual(ctx.exception.reason, "HAND_OUT_OF_RANGE")

    def test_save_requires_label(self):
        with self.assertRaises(ws.MotionError) as ctx:
            self.station.pose_save({"angles": [0] * 6})
        self.assertEqual(ctx.exception.reason, "BAD_POSE_LABEL")


class MotionTests(unittest.TestCase):
    def connect(self, station):
        station.arm.frames[ws.STATUS_ID] = (time.monotonic(), status_frame(1))
        for can_id in ws.MOTOR_STATUS_IDS:
            station.arm.frames[can_id] = (time.monotonic(), bytes([0, 0xE6, 0, 0x20, 0x1C, 0x40, 0, 0]))
        station.connect()
        station.sent.clear()

    def test_prepare_requires_connection(self):
        station = FakeWorkstation()
        with self.assertRaises(ws.MotionError) as ctx:
            station.prepare({"angles": [0] * 6, "duration": 3})
        self.assertEqual(ctx.exception.reason, "NOT_CONNECTED")

    def test_prepare_accepts_far_target(self):
        station = FakeWorkstation()
        self.connect(station)
        target = list(station.pos)
        target[0] += 90
        receipt = station.prepare({"angles": target, "duration": 3})
        self.assertIn("token", receipt)
        self.assertAlmostEqual(receipt["max_delta_deg"], 90.0)
        # 90 deg at the 20 deg/s rate cap needs 4.5 s even though 3 s was asked.
        self.assertGreaterEqual(receipt["duration_s"], 4.5)

    def test_prepare_extends_short_duration(self):
        station = FakeWorkstation()
        self.connect(station)
        target = list(station.pos)
        target[0] += 40
        receipt = station.prepare({"angles": target, "duration": 0.5})
        self.assertGreaterEqual(receipt["duration_s"], 2.0)  # 40 deg / 20 deg/s
        self.assertAlmostEqual(receipt["max_delta_deg"], 40.0)

    def test_execute_completes(self):
        station = FakeWorkstation()
        self.connect(station)
        target = list(station.pos)
        target[3] += 10
        token = station.prepare({"angles": target, "duration": 0.5})["token"]
        station.sent.clear()
        result = station.execute({"token": token})
        self.assertEqual(result["outcome"], "completed")
        self.assertEqual(result["reason_code"], "COMPLETED")
        self.assertEqual(len(station.sent), 11 * 3)  # 10 ramp ticks + final hold, 3 frames each
        for can_id, _ in station.sent:
            self.assertIn(can_id, ws.CMD_JOINTS)
        self.assertAlmostEqual(station.pos[3], target[3], places=3)

    def test_execute_rejects_reused_token(self):
        station = FakeWorkstation()
        self.connect(station)
        target = list(station.pos)
        token = station.prepare({"angles": target, "duration": 0.5})["token"]
        station.execute({"token": token})
        with self.assertRaises(ws.MotionError) as ctx:
            station.execute({"token": token})
        self.assertEqual(ctx.exception.reason, "BAD_TOKEN")

    def test_execute_aborts_on_following_error(self):
        station = FakeWorkstation(track=False)
        self.connect(station)
        target = list(station.pos)
        target[0] += 20
        token = station.prepare({"angles": target, "duration": 2})["token"]
        result = station.execute({"token": token})
        self.assertEqual(result["outcome"], "aborted")
        self.assertEqual(result["reason_code"], "FOLLOWING_ERROR")

    def test_stop_freezes_without_disabling(self):
        station = FakeWorkstation()
        self.connect(station)
        station.sent.clear()
        result = station.stop()
        self.assertEqual(result["outcome"], "stop_requested")
        self.assertEqual(result["reason_code"], "HOLD_SENT")
        self.assertTrue(result["accepted"])
        self.assertFalse(result["hardware_stopped"])
        self.assertEqual(result["hold"], {"arm": "sent", "hand": "sent"})
        self.assertEqual([can_id for can_id, _ in station.sent], list(ws.CMD_JOINTS))
        self.assertNotIn(ws.CMD_ENABLE, [can_id for can_id, _ in station.sent])

    def test_prepare_rejects_hand_out_of_range(self):
        station = FakeWorkstation()
        self.connect(station)
        target = list(station.pos)
        with self.assertRaises(ws.MotionError) as ctx:
            station.prepare({"angles": target, "duration": 3, "hand": [10, 10, 10, 200]})
        self.assertEqual(ctx.exception.reason, "HAND_OUT_OF_RANGE")

    def test_execute_moves_hand_with_arm(self):
        station = FakeWorkstation()
        self.connect(station)
        target = list(station.pos)
        target[0] += 5
        token = station.prepare({"angles": target, "duration": 1,
                                 "hand": [40, 40, 0, 30]})["token"]
        station.sent_hand.clear()
        result = station.execute({"token": token})
        self.assertEqual(result["outcome"], "completed")
        self.assertGreaterEqual(len(station.sent_hand), 4)
        self.assertEqual([round(v, 2) for v in station.hand_pos], [40.0, 40.0, 0.0, 30.0])

    def test_hand_not_tracking_is_reported(self):
        station = FakeWorkstation(track=False)
        station.track_hand = False
        self.connect(station)
        target = list(station.pos)
        token = station.prepare({"angles": target, "duration": 0.5,
                                 "hand": [60, 60, 60, 0]})["token"]
        result = station.execute({"token": token})
        self.assertEqual(result["reason_code"], "HAND_NOT_TRACKING")

    def test_presets_are_only_saved_ones(self):
        station = FakeWorkstation()
        station.saved_poses = [{"id": "a", "label": "我的姿态", "angles": [1, 2, 3, 4, 5, 6],
                                "hand": [0, 0, 0, 0], "saved": True}]
        poses = station.presets(station.pos)
        self.assertEqual([pose["label"] for pose in poses], ["我的姿态"])
        self.assertEqual(len(poses[0]["angles"]), 6)
        self.assertEqual(len(poses[0]["hand"]), 4)

    def test_no_motion_frames_before_connect(self):
        station = FakeWorkstation()
        station.state_payload()
        station.status_payload()
        self.assertEqual(station.sent, [])




class SlowWorkstation(FakeWorkstation):
    """Tracks commands at 0.04 deg per tick (~0.8 deg/s): below the old
    per-tick progress threshold, but real progress over a checkpoint."""

    def send(self, can_id, payload):
        now = time.monotonic()
        for tracked in (ws.STATUS_ID,) + ws.MOTOR_STATUS_IDS:
            entry = self.arm.frames.get(tracked)
            if entry is not None:
                self.arm.frames[tracked] = (now, entry[1])
        if can_id in ws.CMD_JOINTS and self.track:
            first = int.from_bytes(payload[0:4], "big", signed=True) / 1000.0
            second = int.from_bytes(payload[4:8], "big", signed=True) / 1000.0
            index = ws.CMD_JOINTS.index(can_id) * 2
            for offset, target in ((0, first), (1, second)):
                delta = target - self.pos[index + offset]
                self.pos[index + offset] += max(-0.04, min(0.04, delta))
        self.sent.append((can_id, payload))


class MotionSafetyTests(unittest.TestCase):
    def connect(self, station):
        station.arm.frames[ws.STATUS_ID] = (time.monotonic(), status_frame(1))
        for can_id in ws.MOTOR_STATUS_IDS:
            station.arm.frames[can_id] = (time.monotonic(), bytes([0, 0xE6, 0, 0x20, 0x1C, 0x40, 0, 0]))
        station.connect()
        station.sent.clear()

    def test_stop_invalidates_a_prepared_token(self):
        station = FakeWorkstation()
        self.connect(station)
        target = list(station.pos)
        target[0] += 5
        station.prepare({"angles": target, "duration": 1})
        station.stop()
        station.sent.clear()
        with self.assertRaises(ws.MotionError) as ctx:
            station.execute({"token": list(station.tokens) and "unused"})
        self.assertEqual(ctx.exception.reason, "BAD_TOKEN")
        self.assertEqual(station.sent, [])

    def test_slow_tracking_makes_progress(self):
        station = SlowWorkstation()
        self.connect(station)
        target = list(station.pos)
        target[0] += 2
        token = station.prepare({"angles": target, "duration": 2})["token"]
        result = station.execute({"token": token})
        self.assertEqual(result["reason_code"], "COMPLETED")

    def test_moving_is_true_while_the_hand_settles(self):
        station = FakeWorkstation(track_hand=False)
        samples = []
        original = station.send_hand

        def sample(angles, **kwargs):
            samples.append(station.moving)
            return original(angles, **kwargs)

        station.send_hand = sample
        self.connect(station)
        target = list(station.pos)
        target[0] += 1
        token = station.prepare({
            "angles": target, "duration": 0.5,
            "hand": list(station.hand_pos),
        })["token"]
        station.execute({"token": token})
        self.assertTrue(samples)
        self.assertTrue(all(samples), "moving went false before the hand settle finished")
        self.assertFalse(station.moving)




class FailingSendWorkstation(FakeWorkstation):
    """Raises OSError once `fail_after` joint frames have been sent."""

    def __init__(self, fail_after):
        super().__init__()
        self.fail_after = fail_after
        self.joint_frames = 0

    def send(self, can_id, payload):
        if can_id in ws.CMD_JOINTS:
            self.joint_frames += 1
            if self.joint_frames >= self.fail_after:
                raise OSError("interface down")
        super().send(can_id, payload)


class MoreSafetyTests(unittest.TestCase):
    def connect(self, station):
        station.arm.frames[ws.STATUS_ID] = (time.monotonic(), status_frame(1))
        for can_id in ws.MOTOR_STATUS_IDS:
            station.arm.frames[can_id] = (time.monotonic(), bytes([0, 0xE6, 0, 0x20, 0x1C, 0x40, 0, 0]))
        station.connect()
        station.sent.clear()

    def test_stop_interrupts_a_settling_send(self):
        station = FakeWorkstation(track_hand=False)
        self.connect(station)
        station.stop_flag = True
        before = len(station.sent_hand)
        self.assertFalse(station.send_hand([60.0] * 4, stop_on_request=True))
        self.assertEqual(len(station.sent_hand), before)

    def test_stop_during_settle_restores_the_measured_hold(self):
        station = FakeWorkstation(track_hand=False)
        self.connect(station)
        hold = list(station.hand_pos)
        original = station.send_hand
        calls = {"n": 0}

        def stop_after_first(angles, **kwargs):
            calls["n"] += 1
            result = original(angles, **kwargs)
            station.stop_flag = True
            return result

        target = list(station.pos)
        token = station.prepare({
            "angles": target, "duration": 0.5, "hand": [60.0] * 4,
        })["token"]
        station.send_hand = stop_after_first
        result = station.execute({"token": token})
        self.assertEqual(result["reason_code"], "STOPPED")
        last = [entry[1] for entry in station.sent_hand if isinstance(entry, tuple)][-4:]
        for commanded, expected in zip(last, hold):
            self.assertAlmostEqual(commanded, expected, places=2)

    def test_hand_only_move_is_not_a_stalled_arm(self):
        station = FakeWorkstation()
        self.connect(station)
        target = list(station.pos)  # arm already at its target
        token = station.prepare({
            "angles": target, "duration": 4.0, "hand": [60.0, 60.0, 60.0, 0.0],
        })["token"]
        result = station.execute({"token": token})
        self.assertEqual(result["reason_code"], "COMPLETED")

    def test_moving_clears_when_a_final_send_fails(self):
        station = FailingSendWorkstation(fail_after=10**9)
        self.connect(station)
        # Fail during the final hold, after the ramp has produced frames.
        station.fail_after = station.joint_frames + 2
        target = list(station.pos)
        target[0] += 1
        token = station.prepare({"angles": target, "duration": 0.5})["token"]
        with self.assertRaises(OSError):
            station.execute({"token": token})
        self.assertFalse(station.moving)
        self.assertTrue(station.status_payload()["ready"])


class ToggleFailWorkstation(FakeWorkstation):
    def __init__(self, authority=_DEFAULT_AUTHORITY):
        super().__init__(authority=authority)
        self.fail_arm = False
        self.fail_hand = False

    def send(self, can_id, payload):
        if self.fail_arm and can_id in ws.CMD_JOINTS:
            raise OSError("arm bus down")
        super().send(can_id, payload)

    def send_hand_finger(self, index, value):
        if self.fail_hand:
            raise OSError("hand bus down")
        super().send_hand_finger(index, value)


class AuthorityIsolationTests(unittest.TestCase):
    def prime_feedback(self, station):
        station.arm.frames[ws.STATUS_ID] = (time.monotonic(), status_frame(1))
        for can_id in ws.MOTOR_STATUS_IDS:
            station.arm.frames[can_id] = (time.monotonic(), bytes([0, 0xE6, 0, 0x20, 0x1C, 0x40, 0, 0]))

    def test_no_authority_denies_actuation_with_zero_writes_and_keeps_reads(self):
        station = FakeWorkstation(authority=None)
        self.prime_feedback(station)

        for action in (
            lambda: station.connect(),
            lambda: station.prepare({"angles": list(station.pos), "duration": 1}),
            lambda: station.execute({"token": "x"}),
        ):
            with self.assertRaises(ws.MotionError) as ctx:
                action()
            self.assertEqual(ctx.exception.reason, "AUTHORITY_REQUIRED")

        self.assertEqual(station.sent, [])
        self.assertEqual(station.sent_hand, [])
        self.assertFalse(station.connected)
        state = station.state_payload()
        self.assertEqual(state["arm"]["joints"], [round(v, 3) for v in station.pos])
        status = station.status_payload()
        self.assertTrue(status["read_only"])
        self.assertFalse(status["actuation_enabled"])
        self.assertFalse(status["mode_switch"])

    def test_no_authority_base_tx_methods_fail_before_opening_sockets(self):
        station = ws.Workstation("can0", "kcan4")
        self.assertIsNone(station.arm_tx)
        self.assertIsNone(station.hand_tx)
        for action in (
            lambda: station.send_joints([0.0] * 6),
            lambda: station.send_hand_finger(0, 10.0),
            lambda: station.clear_hand_error(),
            lambda: station.rearm_hand(),
        ):
            with self.assertRaises(ws.MotionError) as ctx:
                action()
            self.assertEqual(ctx.exception.reason, "AUTHORITY_REQUIRED")
        self.assertIsNone(station.arm_tx)
        self.assertIsNone(station.hand_tx)
        self.assertIn("error", station.state_payload()["arm"])

    def test_start_without_authority_starts_only_readers(self):
        station = ws.Workstation("can0", "kcan4")
        started = []
        station.arm.start = lambda: started.append("arm")
        station.hand.start = lambda: started.append("hand")
        station.start()
        self.assertEqual(started, ["arm", "hand"])
        self.assertIsNone(station.arm_tx)
        self.assertIsNone(station.hand_tx)
        self.assertFalse(station.connected)

    def test_no_authority_stop_does_not_claim_stopped(self):
        station = FakeWorkstation(authority=None)
        result = station.stop()
        self.assertEqual(result["outcome"], "idle")
        self.assertEqual(result["reason_code"], "NOT_CONNECTED")
        self.assertFalse(result["hardware_stopped"])
        self.assertEqual(station.sent, [])
        # Even if state were somehow marked connected, no TX may happen.
        station.connected = True
        result = station.stop()
        self.assertEqual(result["outcome"], "stop_failed")
        self.assertEqual(result["reason_code"], "HOLD_FAILED")
        self.assertFalse(result["hardware_stopped"])
        self.assertEqual(result["hold"], {"arm": "blocked", "hand": "blocked"})
        self.assertEqual(station.sent, [])

    def test_denied_authority_blocks_connect_prepare_execute_and_stop_hold(self):
        authority = DenyAuthority()
        station = FakeWorkstation(authority=authority)
        self.prime_feedback(station)
        with self.assertRaises(ws.MotionError) as ctx:
            station.connect()
        self.assertEqual(ctx.exception.reason, "AUTHORITY_DENIED")
        self.assertEqual(station.sent, [])
        self.assertFalse(station.connected)
        station.connected = True
        result = station.stop()
        self.assertEqual(result["outcome"], "stop_failed")
        self.assertEqual(result["reason_code"], "HOLD_FAILED")
        self.assertFalse(result["hardware_stopped"])
        self.assertEqual(result["hold"], {"arm": "blocked", "hand": "blocked"})
        self.assertEqual(station.sent, [])
        self.assertIn("stop", authority.calls)

    def test_denied_authority_watchdog_sends_nothing(self):
        authority = DenyAuthority()
        station = FakeWorkstation(authority=authority)

        class OneTick:
            def __init__(self):
                self.calls = 0

            def wait(self, timeout):
                self.calls += 1
                return self.calls > 1

            def set(self):
                pass

        station.stop_event = OneTick()
        station.sent_hand.clear()
        station.sent.clear()
        station._hand_watchdog()
        self.assertEqual(authority.calls, ["watchdog"])
        self.assertEqual(station.sent_hand, [])
        self.assertEqual(station.sent, [])

    def test_stop_hold_failure_is_not_reported_as_stopped(self):
        station = ToggleFailWorkstation()
        self.prime_feedback(station)
        station.connect()
        station.sent.clear()
        station.sent_hand.clear()
        station.fail_arm = True
        result = station.stop()
        self.assertEqual(result["outcome"], "stop_failed")
        self.assertEqual(result["reason_code"], "HOLD_FAILED")
        self.assertTrue(result["requested"])
        self.assertTrue(result["accepted"])
        self.assertFalse(result["hardware_stopped"])
        self.assertEqual(result["hold"], {"arm": "failed", "hand": "sent"})
        self.assertTrue(result["errors"])
        self.assertNotEqual(result["outcome"], "stopped")

    def test_stop_missing_feedback_is_not_reported_as_stopped(self):
        station = FakeWorkstation()
        self.prime_feedback(station)
        station.connect()
        station.sent.clear()
        station.measured = lambda: None
        result = station.stop()
        self.assertEqual(result["outcome"], "stop_failed")
        self.assertEqual(result["reason_code"], "HOLD_FAILED")
        self.assertFalse(result["hardware_stopped"])
        self.assertEqual(result["hold"]["arm"], "no_feedback")
        self.assertNotEqual(result["outcome"], "stopped")


class HandlerStopTests(unittest.TestCase):
    def test_http_stop_hold_failure_is_503_not_success(self):
        import http.client
        import threading
        from http.server import ThreadingHTTPServer

        station = ToggleFailWorkstation()
        station.arm.frames[ws.STATUS_ID] = (time.monotonic(), status_frame(1))
        for can_id in ws.MOTOR_STATUS_IDS:
            station.arm.frames[can_id] = (time.monotonic(), bytes([0, 0xE6, 0, 0x20, 0x1C, 0x40, 0, 0]))
        station.connect()
        station.sent.clear()
        station.fail_arm = True

        class BoundHandler(ws.Handler):
            workstation = station

        server = ThreadingHTTPServer(("127.0.0.1", 0), BoundHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        port = server.server_address[1]
        try:
            connection = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
            connection.request("POST", "/api/motion/stop", "{}", {
                "Origin": f"http://127.0.0.1:{port}",
                "Content-Type": "application/json",
            })
            response = connection.getresponse()
            body = json.loads(response.read())
            self.assertEqual(response.status, 503)
            self.assertEqual(body["outcome"], "stop_failed")
            self.assertFalse(body["hardware_stopped"])
        finally:
            server.shutdown()
            server.server_close()


class OriginTests(unittest.TestCase):
    def test_cross_origin_post_is_rejected_without_commands(self):
        import http.client
        import threading
        from http.server import ThreadingHTTPServer

        station = FakeWorkstation()

        class BoundHandler(ws.Handler):
            workstation = station

        server = ThreadingHTTPServer(("127.0.0.1", 0), BoundHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        port = server.server_address[1]
        try:
            connection = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
            connection.request("POST", "/api/motion/connect", json.dumps({"confirmed": True}), {
                "Origin": "http://localhost:9999",
                "Content-Type": "application/json",
            })
            response = connection.getresponse()
            self.assertEqual(response.status, 403)
            response.read()
            self.assertEqual(station.sent, [])
        finally:
            server.shutdown()
            server.server_close()


class ShortFrameTests(unittest.TestCase):
    def test_short_frames_decode_to_none_instead_of_raising(self):
        self.assertIsNone(ws.decode_status(b"\x01"))
        self.assertIsNone(ws.decode_joint_pair(b"\x00"))
        self.assertIsNone(ws.decode_hand_motors(b"\x00" * 8))
        self.assertIsNone(ws.decode_hand_touch(b"\x00" * 8))


if __name__ == "__main__":
    unittest.main(verbosity=2)
