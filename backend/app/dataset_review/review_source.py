"""Match the active scan to the source pinned when this site was deployed."""
from datetime import datetime, timezone
import json
import os
from pathlib import Path, PurePosixPath


def shared_only():
    return "STUDIO_REVIEW_HOST" in os.environ or "STUDIO_REVIEW_ROOT" in os.environ


def verify(catalog):
    if not shared_only():
        return
    root = os.getenv("STUDIO_REVIEW_ROOT")
    host = os.getenv("STUDIO_REVIEW_HOST")
    if not (root and host and isinstance(catalog, dict)
            and catalog.get("catalogMode") == "shared-source-v1"
            and catalog.get("sourceHost") == host and catalog.get("sourceRoot") == root
            and isinstance(catalog.get("groups"), list)):
        raise ValueError("审核目录来源不匹配")
    for group in catalog["groups"]:
        if not isinstance(group, dict) or not isinstance(group.get("source"), str):
            raise ValueError("缺少共享目录路径")
        base = PurePosixPath(group["source"])
        if not base.is_relative_to(root) or base == PurePosixPath(root) or ".." in base.parts:
            raise ValueError("数据集位于共享目录之外")
        for row in group["episodes"]:
            for view in row["views"].values():
                path = PurePosixPath(view["path"])
                if not path.is_relative_to(base / "videos") or ".." in path.parts or view.get("preview"):
                    raise ValueError("录像位于共享数据集之外")


def fresh(catalog):
    try:
        scan = datetime.fromisoformat(catalog["scannedAt"])
        age = (datetime.now(timezone.utc) - scan).total_seconds()
        return not catalog.get("error") and -60 <= age < 180
    except (KeyError, TypeError, ValueError, OverflowError):
        return False


def read():
    try:
        catalog = json.loads(Path(os.environ["STUDIO_INTAKE_CATALOG"]).read_text())
        verify(catalog)
        return catalog
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None


def summary(catalog):
    """Report the pinned location even on a failed read. Never display a foreign index."""
    if not shared_only():
        return None
    result = {"host": os.getenv("STUDIO_REVIEW_HOST"), "root": os.getenv("STUDIO_REVIEW_ROOT"),
              "available": False}
    try:
        verify(catalog)
        groups = catalog["groups"]
        images = [g for g in groups if g.get("kind") == "images"]
        result.update(available=fresh(catalog), at=catalog.get("scannedAt"),
                      groups=len(groups) - len(images), episodes=sum(len(g["episodes"]) for g in groups),
                      galleries=len(images), images=sum(len(g["samples"]) for g in images),
                      waiting=len(catalog.get("waiting", [])))
    except (ValueError, KeyError, TypeError, AttributeError):
        pass
    return result
