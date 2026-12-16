"""Static boundary check: the Studio must not touch hardware, DDS or motion.

The Studio is an L4 operator application. It talks to the system gateways over
HTTP/WS only: it joins no DDS domain, opens no device, publishes no vendor
topic, calls no vendor SDK and never executes motion itself.

The scan covers Python, YAML, shell, XML and config files outside the
documentation, evidence, CI and test directories. Documentation may name
forbidden devices and topics when explaining the boundary; code and configs may
not use them.

This file itself contains the forbidden tokens, so the tests directory is
excluded from the scan.
"""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

EXCLUDED_DIRS = {
    ".git",
    "tests",
    "e2e",
    "docs",
    "evidence",
    ".github",
    "__pycache__",
    ".pytest_cache",
    ".venv",
    "node_modules",
    "dist",
    "playwright-report",
    "test-results",
}
# Host-side services that own the device boundary and are documented as such.
# They are not imported by the packaged Studio app and are not part of its
# runtime; the mapping points at the document that describes each one.
HOST_HARDWARE_UTILITIES = {
    "tools/workstation/workstation_service.py": "tools/workstation/README.md",
}
TEXT_SUFFIXES = {
    ".py",
    ".yaml",
    ".yml",
    ".sh",
    ".xml",
    ".xacro",
    ".cfg",
    ".toml",
    ".json",
    ".txt",
    ".ts",
    ".tsx",
    ".js",
    ".html",
}
FORBIDDEN = (
    "/dev/",
    "serial.Serial",
    "pyserial",
    "socketcan",
    "can0",
    "pigpio",
    "RPi.GPIO",
    "gpiod",
    "cv2.VideoCapture",
    "picamera",
    "/ros_robot_controller",
    "ros_robot_controller_sdk",
    "set_motor_speeds",
    "MotorsSpeedControl",
    "controller/mecanum",
    "ExecuteMotion",
    "execute_motion",
    "/move_action",
    "/cmd_vel",
    "/joint_states",
    "rclpy",
    "ros2 run",
    "ros2 launch",
    "10.42.0.218",
    "paramiko",
)
ARTIFACT_SUFFIXES = {
    ".pt",
    ".onnx",
    ".engine",
    ".bag",
    ".mcap",
    ".db3",
    ".mp4",
    ".avi",
    ".db",
    ".sqlite",
    ".sqlite3",
    ".env",
}


def _scanned_files():
    for path in sorted(ROOT.rglob("*")):
        if not path.is_file():
            continue
        parts = path.relative_to(ROOT).parts[:-1]
        if any(part in EXCLUDED_DIRS for part in parts):
            continue
        if path.suffix not in TEXT_SUFFIXES:
            continue
        # Test modules may name device literals as offline fixtures; they are
        # not part of the shipped app.
        if path.suffix == ".py" and path.name.startswith("test_"):
            continue
        yield path


def test_no_hardware_dds_or_motion_tokens():
    problems = []
    for path in _scanned_files():
        if path.relative_to(ROOT).as_posix() in HOST_HARDWARE_UTILITIES:
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        # /dev/null is a benign output sink (e.g. curl -o), not a device path.
        # Drop only that exact literal; every other /dev/* path still matches.
        text = text.replace("/dev/null", "")
        for token in FORBIDDEN:
            if token in text:
                problems.append(f"{path.relative_to(ROOT)}: {token}")
    assert not problems, "forbidden hardware/DDS/motion tokens found:\n" + "\n".join(
        problems
    )


def test_no_model_weights_session_data_or_recordings():
    found = []
    for path in sorted(ROOT.rglob("*")):
        if not path.is_file():
            continue
        parts = path.relative_to(ROOT).parts
        if any(part in EXCLUDED_DIRS for part in parts[:-1]):
            continue
        if path.suffix in ARTIFACT_SUFFIXES:
            found.append(str(path.relative_to(ROOT)))
    assert not found, (
        "model weights, session data or recordings found:\n" + "\n".join(found)
    )


def test_no_dataset_model_or_session_store_directories():
    for name in ("datasets", "models", "data"):
        directory = ROOT / name
        if directory.is_dir():
            files = [p for p in directory.rglob("*") if p.is_file()]
            assert not files, f"{name}/ must stay outside the repository"


def test_gitignore_covers_data_weights_and_sessions():
    ignored = (ROOT / ".gitignore").read_text(encoding="utf-8")
    for pattern in (
        "datasets/",
        "models/",
        "data/",
        "*.pt",
        "*.onnx",
        "*.engine",
        "*.bag",
        "*.mcap",
        "*.db",
        "*.sqlite",
        "*.env",
    ):
        assert pattern in ignored, f".gitignore missing {pattern}"


def test_host_hardware_utilities_are_documented_and_not_imported():
    for relative, document in HOST_HARDWARE_UTILITIES.items():
        assert (ROOT / relative).is_file(), f"stale allowlist entry: {relative}"
        text = (ROOT / document).read_text(encoding="utf-8")
        assert relative in text, f"{relative} is not described in {document}"
    for name in ("backend", "frontend"):
        for source in (ROOT / name).rglob("*.py"):
            assert "tools.workstation" not in source.read_text(encoding="utf-8", errors="replace"), (
                f"{source.relative_to(ROOT)} imports a host hardware utility"
            )
