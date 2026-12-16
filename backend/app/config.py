"""Runtime configuration for the G1 backend."""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from pathlib import Path

from .domain.enums import Mode
from .domain.mapping import MappingConfig, load_mapping
from .origin import canonical_origin, normalize_origin
from .domain.motion import SUPERVISED_MOTION_ACK
from .domain.takeover import TAKEOVER_ACK, load_takeover_config

LOGGER = logging.getLogger(__name__)

BACKEND_ROOT = Path(__file__).resolve().parents[1]
PROJECT_ROOT = BACKEND_ROOT.parent
DEFAULT_MAPPING = PROJECT_ROOT / "configs" / "joint_mapping.yaml"
DEFAULT_TAKEOVER = PROJECT_ROOT / "configs" / "takeover.yaml"
# The production xacro is a vendor-derived asset and is not shipped here.
# The visual workbench reads it only when ARMPI_URDF_PATH points at the robot
# description in the frozen jcheng-manipulation baseline (or another copy).
DEFAULT_URDF = PROJECT_ROOT / "configs" / "urdf" / "armpi_ultra.xacro"
DEFAULT_VISUAL_MODEL = PROJECT_ROOT / "configs" / "visual_model.yaml"
# Runtime event data belongs outside the repository (docs/SESSIONS.md).
DEFAULT_DB = Path.home() / ".local" / "state" / "armpi-studio" / "studio.db"
DEFAULT_SESSION_DB = Path.home() / ".local" / "state" / "armpi-studio" / "sessions.db"
DEFAULT_SESSION_EXPORTS = Path.home() / ".local" / "state" / "armpi-studio" / "exports"
# The device catalog is Studio presentation metadata, not a device fact source
# or a runtime authority. It is validated at startup; see docs/DEVICE_WORKSPACES.md.
DEFAULT_DEVICE_CATALOG = PROJECT_ROOT / "configs" / "devices" / "catalog.yaml"
# Console-router deployment metadata: one logical Studio backend per device.
DEFAULT_CONSOLES = PROJECT_ROOT / "configs" / "consoles.yaml"


def _studio_version() -> str:
    try:
        return (PROJECT_ROOT / "VERSION").read_text(encoding="utf-8").strip()
    except OSError:
        return "0.0.0"


STUDIO_VERSION = _studio_version()

MOTION_SCOPES = {"step", "pose"}
LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}


def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _alias(primary: str, legacy: str) -> str | None:
    """Read a canonical name with a legacy alias and reject a conflict.

    The error names the variables, never their values: a token or path must
    not leak through an exception or a log line.
    """
    new = (os.getenv(primary) or "").strip() or None
    old = (os.getenv(legacy) or "").strip() or None
    if new and old and new != old:
        raise ValueError(
            f"{primary} and legacy {legacy} are both set with different values; "
            "keep one"
        )
    return new or old


@dataclass(frozen=True)
class Settings:
    mode: Mode
    robot_id: str
    bind_host: str
    port: int
    db_path: Path
    mapping_path: Path
    frontend_dist: Path
    log_level: str
    hardware_motion_enabled: bool
    supervised_motion: bool = False
    motion_scope: str = "step"
    takeover_acknowledged: bool = False
    takeover_config_path: Path = DEFAULT_TAKEOVER
    gateway_url: str | None = None
    gateway_token: str | None = None
    camera_gateway_url: str | None = None
    camera_gateway_token: str | None = None
    # Ecosystem gateway (jcheng-system /v1): read-only HTTP, Bearer auth.
    gateway_v1_url: str | None = None
    gateway_v1_token: str | None = None
    gateway_v1_contract_hash: str | None = None
    gateway_v1_timeout_s: float = 2.0
    # M5 teleop panel: read-only teleop status URL and the one system write
    # (operator stop). Both are loopback-only and disabled by default.
    teleop_status_url: str | None = None
    teleop_status_timeout_s: float = 1.0
    system_stop_enabled: bool = False
    # PiPER X replay surface: two system intents (validate/execute). When the
    # operator does not supply a lease, the Studio requests a short-lived one
    # from the system gateway and releases it after the call; it holds no lease
    # authority and never opens CAN.
    piper_replay_enabled: bool = False
    piper_replay_timeout_s: float = 90.0
    # Holder name recorded on Studio-requested leases (audit trail).
    piper_replay_lease_holder: str = "jcheng-studio"
    # Studio-local replay trajectories (outside git). The system gateway owns
    # the only motion authority; these files are operator-imported data.
    piper_replay_trajectory_dir: Path = Path.home() / ".local" / "state" / "jcheng-studio" / "piper-trajectories"
    # Operator-side PiPER capture service (HTTP, loopback + token). It owns the
    # cameras and the dataset; the Studio only relays status/controls/preview.
    capture_url: str | None = None
    capture_token: str | None = None
    capture_timeout_s: float = 2.0
    # A replay requires proof that no other process may write the same CAN
    # bus. "No capture client configured" is not proof. The default blocks;
    # an explicit deployment attestation may allow the absence, with the
    # assumption recorded in the status and the audit log.
    capture_absence_policy: str = "block"
    capture_absence_attestation: str | None = None
    # Additional browser origins trusted for cookie-authenticated writes and
    # WebSockets (a protected reverse proxy may present this origin). No
    # wildcard is accepted; Host-preserving proxies need no entry. An
    # allowlisted origin overrides the browser Sec-Fetch-Site cross-site hint.
    allowed_origins: tuple[str, ...] = ()
    # Trust X-Forwarded-For / X-Forwarded-Proto from a reverse proxy. Off by
    # default: without an explicit deployment decision those headers are
    # client-controlled and must not affect throttling or cookie flags.
    trust_proxy: bool = False
    # Optional read-only adapters (loopback HTTP). Parsed once here instead of
    # reading os.getenv inside the app factory.
    piper_observer_url: str | None = None
    agx_nrp_url: str | None = None
    agx_nrp_operator_url: str | None = None
    agx_control_enabled: bool = False
    agx_operator_api_url: str | None = None
    # Deprecated legacy motion (frozen pre-ecosystem gateway). The double
    # switch ARMPI_MODE=legacy + ARMPI_ENABLE_LEGACY_MOTION=1 is the only way
    # to set this; the default runtime never dispatches or stops motion
    # locally. See app/legacy_motion.py.
    legacy_motion_enabled: bool = False
    # System intent (M2b) is opt-in and hardware-only. When the operator supplies
    # no lease, the Studio requests a short-lived one from the system gateway
    # and releases it after the intent; it holds no lease authority.
    system_intent_enabled: bool = False
    # Holder recorded on Studio-requested M2b leases (audit trail).
    system_intent_lease_holder: str = "jcheng-studio"
    # Non-fatal startup findings from Settings.from_env (e.g. a mock process
    # that was configured with a real /v1 gateway and had it cleared).
    startup_warnings: tuple[str, ...] = ()
    # Offline demo: mock data with an explicit DEMO label. Requires mock mode.
    demo: bool = False
    api_token: str | None = None
    urdf_path: Path = DEFAULT_URDF
    visual_model_path: Path = DEFAULT_VISUAL_MODEL
    # M2 operator-session store (outside the repository).
    session_db_path: Path = DEFAULT_SESSION_DB
    session_export_dir: Path = DEFAULT_SESSION_EXPORTS
    studio_version: str = STUDIO_VERSION
    studio_commit: str | None = None
    api_version: str = "1.0.0"
    schema_version: int = 1
    # Device-first console binding. The backend has one local adapter, so one
    # device is active at a time; the catalog still lists every device.
    device_id: str = "hiwonder.armpi-ultra"
    device_catalog_path: Path = DEFAULT_DEVICE_CATALOG

    @classmethod
    def from_env(cls, *, mode: str | None = None, db_path: str | None = None) -> "Settings":
        raw_mode = (
            mode
            or _alias("JCHENG_STUDIO_MODE", "ARMPI_MODE")
            or "mock"
        ).strip().lower()
        if raw_mode not in {
            Mode.MOCK.value,
            Mode.HARDWARE.value,
            Mode.LEGACY.value,
        }:
            raise ValueError(
                "ARMPI_MODE must be 'mock', 'hardware' or 'legacy', "
                f"got {raw_mode!r}"
            )
        resolved_mode = Mode(raw_mode)
        warnings: list[str] = []

        bind_host = (
            _alias("JCHENG_STUDIO_BIND_HOST", "BIND_HOST") or "127.0.0.1"
        ).strip()
        api_token = _alias("JCHENG_STUDIO_BACKEND_TOKEN", "ARMPI_BACKEND_TOKEN")
        if bind_host not in LOOPBACK_HOSTS and not api_token:
            raise ValueError(
                f"BIND_HOST={bind_host!r} is not loopback; set "
                "ARMPI_BACKEND_TOKEN or keep BIND_HOST=127.0.0.1 and use an "
                "SSH tunnel"
            )

        # Hardware motion is impossible in mock mode. In hardware mode it still
        # requires an explicit opt-in; G1 defaults to false. The deprecated
        # legacy mode replaces that flag with its own double switch:
        # ARMPI_MODE=legacy AND ARMPI_ENABLE_LEGACY_MOTION=1.
        motion_flag = _env_bool("ARMPI_HARDWARE_MOTION", False)
        legacy_flag = _env_bool("ARMPI_ENABLE_LEGACY_MOTION", False)
        legacy_motion_enabled = False
        if resolved_mode is Mode.LEGACY or legacy_flag:
            message = (
                "legacy motion is retired; ARMPI_MODE=legacy and "
                "ARMPI_ENABLE_LEGACY_MOTION are ignored and the legacy "
                "endpoints remain permanently disabled"
            )
            warnings.append(message)
            LOGGER.warning(message)
        hardware_motion_enabled = resolved_mode is Mode.HARDWARE and motion_flag
        mapping_path = Path(os.getenv("ARMPI_JOINT_MAPPING", str(DEFAULT_MAPPING)))
        gateway_url = os.getenv("ARMPI_GATEWAY_URL") or None
        gateway_token = os.getenv("ARMPI_GATEWAY_TOKEN") or None
        # The pose/motion gateway deliberately keeps its camera off, while the
        # persistent read-only gateway owns the cameras (the UVC aux device is
        # exclusive). Allow a separate camera gateway; both gateways share the
        # same token file unless an explicit camera token is supplied.
        camera_gateway_url = os.getenv("ARMPI_CAMERA_GATEWAY_URL") or None
        camera_gateway_token = (
            os.getenv("ARMPI_CAMERA_GATEWAY_TOKEN") or gateway_token
        ) if camera_gateway_url else None
        # Ecosystem gateway (/v1). Separate from the legacy gateway above:
        # the contract, auth header and paths are different.
        gateway_v1_url = os.getenv("ARMPI_GATEWAY_V1_URL") or None
        gateway_v1_token = os.getenv("ARMPI_GATEWAY_V1_TOKEN") or None
        gateway_v1_contract_hash = (
            os.getenv("ARMPI_GATEWAY_V1_CONTRACT_HASH") or ""
        ).strip() or None
        try:
            gateway_v1_timeout_s = float(
                os.getenv("ARMPI_GATEWAY_V1_TIMEOUT_S", "2.0")
            )
        except ValueError as exc:
            raise ValueError(
                "ARMPI_GATEWAY_V1_TIMEOUT_S must be a number"
            ) from exc
        if gateway_v1_timeout_s <= 0:
            raise ValueError("ARMPI_GATEWAY_V1_TIMEOUT_S must be positive")
        teleop_status_url = (os.getenv("JCHENG_TELEOP_STATUS_URL") or "").strip() or None
        try:
            teleop_status_timeout_s = float(
                os.getenv("JCHENG_TELEOP_STATUS_TIMEOUT_S", "1.0")
            )
        except ValueError as exc:
            raise ValueError("JCHENG_TELEOP_STATUS_TIMEOUT_S must be a number") from exc
        if teleop_status_timeout_s <= 0:
            raise ValueError("JCHENG_TELEOP_STATUS_TIMEOUT_S must be positive")
        capture_url = (os.getenv("JCHENG_CAPTURE_URL") or "").strip() or None
        capture_token = (os.getenv("JCHENG_CAPTURE_TOKEN") or "").strip() or None
        try:
            capture_timeout_s = float(os.getenv("JCHENG_CAPTURE_TIMEOUT_S", "2.0"))
        except ValueError as exc:
            raise ValueError("JCHENG_CAPTURE_TIMEOUT_S must be a number") from exc
        if capture_timeout_s <= 0:
            raise ValueError("JCHENG_CAPTURE_TIMEOUT_S must be positive")
        capture_absence_policy = (
            _alias("JCHENG_CAPTURE_ABSENCE_POLICY", "ARMPI_CAPTURE_ABSENCE_POLICY")
            or "block"
        ).strip().lower()
        if capture_absence_policy not in {"block", "attested_sole_writer"}:
            raise ValueError(
                "JCHENG_CAPTURE_ABSENCE_POLICY must be 'block' or "
                "'attested_sole_writer'"
            )
        capture_absence_attestation = (
            _alias(
                "JCHENG_CAPTURE_ABSENCE_ATTESTATION",
                "ARMPI_CAPTURE_ABSENCE_ATTESTATION",
            )
            or ""
        ).strip() or None
        if capture_absence_policy == "attested_sole_writer" and not capture_absence_attestation:
            raise ValueError(
                "JCHENG_CAPTURE_ABSENCE_POLICY=attested_sole_writer requires "
                "JCHENG_CAPTURE_ABSENCE_ATTESTATION"
            )
        raw_origins = (
            _alias("JCHENG_STUDIO_ALLOWED_ORIGINS", "ARMPI_ALLOWED_ORIGINS") or ""
        )
        allowed_origins: list[str] = []
        for item in raw_origins.split(","):
            origin = item.strip()
            if not origin:
                continue
            parsed = normalize_origin(origin, allow_ws=False)
            if parsed is None:
                raise ValueError(
                    "JCHENG_STUDIO_ALLOWED_ORIGINS must contain explicit "
                    "http(s) origins (scheme://host[:port]) with no path, "
                    "query, fragment, userinfo or wildcard"
                )
            allowed_origins.append(canonical_origin(parsed))

        # A mock process must never reach a real system gateway. Clear the /v1
        # coordinates (and therefore the system stop and intent transport) and
        # leave a loud warning instead of silently talking to the robot.
        if resolved_mode is Mode.MOCK and (gateway_v1_url or gateway_v1_token):
            message = (
                "ARMPI_MODE=mock was configured with ARMPI_GATEWAY_V1_URL/"
                "ARMPI_GATEWAY_V1_TOKEN; both were cleared so the mock process "
                "cannot call a real system gateway"
            )
            warnings.append(message)
            LOGGER.warning(message)
            gateway_v1_url = None
            gateway_v1_token = None
            gateway_v1_contract_hash = None

        system_intent_flag = _env_bool("ARMPI_SYSTEM_INTENT", False)
        system_intent_enabled = (
            system_intent_flag and resolved_mode is Mode.HARDWARE
        )
        if system_intent_flag and resolved_mode is not Mode.HARDWARE:
            message = (
                "ARMPI_SYSTEM_INTENT=1 requires ARMPI_MODE=hardware; the "
                "intent endpoints stay disabled"
            )
            warnings.append(message)
            LOGGER.warning(message)
        elif system_intent_flag and not (gateway_v1_url and gateway_v1_token):
            message = (
                "ARMPI_SYSTEM_INTENT=1 requires ARMPI_GATEWAY_V1_URL and "
                "ARMPI_GATEWAY_V1_TOKEN; intent requests fail closed"
            )
            warnings.append(message)
            LOGGER.warning(message)
        system_intent_lease_holder = (
            os.getenv("ARMPI_LEASE_HOLDER", "").strip() or "jcheng-studio"
        )
        if len(system_intent_lease_holder) > 128:
            raise ValueError("ARMPI_LEASE_HOLDER must be at most 128 chars")

        system_stop_enabled = _env_bool("ARMPI_SYSTEM_STOP", False)
        if system_stop_enabled and resolved_mode is Mode.MOCK:
            message = (
                "ARMPI_SYSTEM_STOP=1 is not available in mock mode; the "
                "system stop proxy is disabled so mock cannot reach a real "
                "system"
            )
            warnings.append(message)
            LOGGER.warning(message)
            system_stop_enabled = False
        if system_stop_enabled and not (gateway_v1_url and gateway_v1_token):
            raise ValueError(
                "ARMPI_SYSTEM_STOP=1 requires ARMPI_GATEWAY_V1_URL and "
                "ARMPI_GATEWAY_V1_TOKEN"
            )
        # PiPER replay is a hardware-only intent surface. It reuses the /v1
        # coordinates, requests a short system lease per call when the operator
        # supplies none, and implies the system stop so a stop is always
        # reachable from the same console.
        piper_replay_flag = _env_bool("ARMPI_PIPER_REPLAY", False)
        piper_replay_enabled = piper_replay_flag and resolved_mode is Mode.HARDWARE
        if piper_replay_flag and resolved_mode is not Mode.HARDWARE:
            message = (
                "ARMPI_PIPER_REPLAY=1 requires ARMPI_MODE=hardware; the replay "
                "surface stays disabled"
            )
            warnings.append(message)
            LOGGER.warning(message)
        if piper_replay_enabled and not (gateway_v1_url and gateway_v1_token):
            raise ValueError(
                "ARMPI_PIPER_REPLAY=1 requires ARMPI_GATEWAY_V1_URL and "
                "ARMPI_GATEWAY_V1_TOKEN"
            )
        if piper_replay_enabled:
            system_stop_enabled = True
        try:
            piper_replay_timeout_s = float(
                os.getenv("JCHENG_PIPER_REPLAY_TIMEOUT_S", "90.0")
            )
        except ValueError as exc:
            raise ValueError(
                "JCHENG_PIPER_REPLAY_TIMEOUT_S must be a number"
            ) from exc
        if piper_replay_timeout_s <= 0:
            raise ValueError("JCHENG_PIPER_REPLAY_TIMEOUT_S must be positive")
        piper_replay_trajectory_dir = Path(
            os.getenv(
                "JCHENG_PIPER_TRAJECTORY_DIR",
                str(Path.home() / ".local" / "state" / "jcheng-studio" / "piper-trajectories"),
            )
        ).expanduser()
        piper_replay_lease_holder = (
            os.getenv("JCHENG_PIPER_LEASE_HOLDER", "").strip() or "jcheng-studio"
        )
        if len(piper_replay_lease_holder) > 128:
            raise ValueError("JCHENG_PIPER_LEASE_HOLDER must be at most 128 chars")
        demo = _env_bool("ARMPI_DEMO", False)
        if demo and resolved_mode is not Mode.MOCK:
            raise ValueError(
                "ARMPI_DEMO=1 requires ARMPI_MODE=mock; hardware mode never "
                "falls back to simulated data"
            )
        session_db_path = Path(
            os.getenv("ARMPI_SESSION_DB", str(DEFAULT_SESSION_DB))
        )
        session_export_dir = Path(
            os.getenv("ARMPI_SESSION_EXPORTS", str(DEFAULT_SESSION_EXPORTS))
        )
        studio_commit = (
            os.getenv("ARMPI_STUDIO_COMMIT") or os.getenv("STUDIO_COMMIT") or ""
        ).strip() or None
        ack = (os.getenv("ARMPI_SUPERVISED_MOTION_ACK") or "").strip()

        raw_scope = (os.getenv("ARMPI_MOTION_SCOPE", "step") or "step").strip().lower()
        if raw_scope not in MOTION_SCOPES:
            raise ValueError(
                f"ARMPI_MOTION_SCOPE must be one of {sorted(MOTION_SCOPES)}, "
                f"got {raw_scope!r}"
            )
        takeover_ack = (os.getenv("ARMPI_TAKEOVER_ACK") or "").strip()

        supervised_motion = hardware_motion_enabled and ack == SUPERVISED_MOTION_ACK
        if hardware_motion_enabled:
            if gateway_url is None:
                raise ValueError(
                    "ARMPI_HARDWARE_MOTION=1 requires ARMPI_GATEWAY_URL; "
                    "the backend has no direct serial path"
                )
            if not gateway_token:
                raise ValueError(
                    "ARMPI_HARDWARE_MOTION=1 requires ARMPI_GATEWAY_TOKEN; "
                    "do not enable motion on an unauthenticated gateway"
                )
            if not supervised_motion and not load_mapping(mapping_path).verified:
                raise ValueError(
                    "ARMPI_HARDWARE_MOTION=1 with unverified joint limits requires "
                    f"ARMPI_SUPERVISED_MOTION_ACK={SUPERVISED_MOTION_ACK}"
                )

        # G7 pose takeover is a wider write surface than G6, so it has its own
        # acknowledgement and refuses unverified limits even in mock mode.
        takeover_config_path = Path(
            os.getenv("ARMPI_TAKEOVER_CONFIG", str(DEFAULT_TAKEOVER))
        )
        if raw_scope == "pose":
            mapping = load_mapping(mapping_path)
            if not mapping.verified:
                raise ValueError(
                    "ARMPI_MOTION_SCOPE=pose requires a verified joint mapping"
                )
            if takeover_ack != TAKEOVER_ACK:
                raise ValueError(
                    "ARMPI_MOTION_SCOPE=pose requires "
                    f"ARMPI_TAKEOVER_ACK={TAKEOVER_ACK}"
                )
            if resolved_mode is Mode.HARDWARE and not hardware_motion_enabled:
                raise ValueError(
                    "ARMPI_MOTION_SCOPE=pose requires ARMPI_HARDWARE_MOTION=1 "
                    "in hardware mode"
                )
            load_takeover_config(takeover_config_path)  # fail at startup, not later

        return cls(
            mode=resolved_mode,
            robot_id=os.getenv("ARMPI_ROBOT_ID", "armpi-ultra-01"),
            bind_host=bind_host,
            port=int(_alias("JCHENG_STUDIO_PORT", "PORT") or "8000"),
            db_path=Path(
                db_path
                or _alias("JCHENG_STUDIO_DB", "DB_PATH")
                or str(DEFAULT_DB)
            ),
            mapping_path=mapping_path,
            frontend_dist=Path(os.getenv("FRONTEND_DIST", str(PROJECT_ROOT / "frontend" / "dist"))),
            log_level=os.getenv("LOG_LEVEL", "info"),
            hardware_motion_enabled=hardware_motion_enabled,
            supervised_motion=supervised_motion,
            motion_scope=raw_scope if (resolved_mode is Mode.MOCK or hardware_motion_enabled) else "step",
            takeover_acknowledged=takeover_ack == TAKEOVER_ACK,
            takeover_config_path=takeover_config_path,
            gateway_url=gateway_url,
            gateway_token=gateway_token,
            camera_gateway_url=camera_gateway_url,
            camera_gateway_token=camera_gateway_token,
            gateway_v1_url=gateway_v1_url,
            gateway_v1_token=gateway_v1_token,
            gateway_v1_contract_hash=gateway_v1_contract_hash,
            gateway_v1_timeout_s=gateway_v1_timeout_s,
            teleop_status_url=teleop_status_url,
            teleop_status_timeout_s=teleop_status_timeout_s,
            system_stop_enabled=system_stop_enabled,
            piper_replay_enabled=piper_replay_enabled,
            piper_replay_timeout_s=piper_replay_timeout_s,
            piper_replay_trajectory_dir=piper_replay_trajectory_dir,
            piper_replay_lease_holder=piper_replay_lease_holder,
            capture_url=capture_url,
            capture_token=capture_token,
            capture_timeout_s=capture_timeout_s,
            capture_absence_policy=capture_absence_policy,
            capture_absence_attestation=capture_absence_attestation,
            allowed_origins=tuple(allowed_origins),
            trust_proxy=_env_bool("JCHENG_STUDIO_TRUST_PROXY", False),
            piper_observer_url=(os.getenv("JCHENG_PIPER_OBSERVER_URL") or "").strip() or None,
            agx_nrp_url=(os.getenv("JCHENG_AGX_NRP_URL") or "").strip() or None,
            agx_nrp_operator_url=(os.getenv("JCHENG_AGX_NRP_OPERATOR_URL") or "").strip() or None,
            agx_control_enabled=_env_bool("JCHENG_AGX_CONTROL_ENABLED", False),
            agx_operator_api_url=(os.getenv("JCHENG_AGX_OPERATOR_API_URL") or "").strip() or None,
            legacy_motion_enabled=legacy_motion_enabled,
            system_intent_enabled=system_intent_enabled,
            system_intent_lease_holder=system_intent_lease_holder,
            startup_warnings=tuple(warnings),
            demo=demo,
            api_token=api_token,
            urdf_path=Path(os.getenv("ARMPI_URDF_PATH", str(DEFAULT_URDF))),
            visual_model_path=Path(
                os.getenv("ARMPI_VISUAL_MODEL", str(DEFAULT_VISUAL_MODEL))
            ),
            session_db_path=session_db_path,
            session_export_dir=session_export_dir,
            studio_commit=studio_commit,
            device_id=(
                _alias("JCHENG_STUDIO_DEVICE", "ARMPI_DEVICE")
                or "hiwonder.armpi-ultra"
            ).strip(),
            device_catalog_path=Path(
                _alias("JCHENG_STUDIO_DEVICE_CATALOG", "ARMPI_DEVICE_CATALOG")
                or str(DEFAULT_DEVICE_CATALOG)
            ),
        )

    def load_mapping(self) -> MappingConfig:
        return load_mapping(self.mapping_path)

    def load_takeover(self):
        if self.motion_scope != "pose":
            return None
        return load_takeover_config(self.takeover_config_path)
