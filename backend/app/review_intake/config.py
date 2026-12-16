"""The release contains code only. Site credentials, IDs and mutable state stay outside it."""
import json
import os
from pathlib import Path
import re
import tempfile

STATE = Path(os.environ.get("STUDIO_REVIEW_STATE", Path.home() / ".local/state/jcheng/studio-review"))
CATALOG = Path(os.environ.get("STUDIO_INTAKE_CATALOG", STATE / "catalog.json"))
ROOT = os.getenv("STUDIO_REVIEW_ROOT", "")
HOST = os.getenv("STUDIO_REVIEW_HOST", "")


def site():
    config = json.loads((STATE / "source.json").read_text())
    if (not HOST or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9.-]*", HOST)
            or not Path(ROOT).is_absolute() or ROOT == "/" or ".." in Path(ROOT).parts
            or (config["host"], config["root"]) != (HOST, ROOT)
            or not re.fullmatch(r"[a-zA-Z_][a-zA-Z0-9_-]*", config["user"])
            or not re.fullmatch(r"[A-Za-z0-9_-]+", config["namespace"])):
        raise ValueError("共享源配置与部署不一致")
    return config


def atomic_json(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, mode="w", delete=False) as out:
        json.dump(data, out, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
        out.flush()
        os.fsync(out.fileno())
    Path(out.name).replace(path)
