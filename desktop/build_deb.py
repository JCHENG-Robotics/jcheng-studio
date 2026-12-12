"""Build on Ubuntu 24.04 with the backend's Python 3.12 environment and frontend npm dependencies."""
import os
from importlib import metadata
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import tomllib

from packaging.requirements import Requirement

ROOT = Path(__file__).resolve().parents[1]
DESKTOP = ROOT / "desktop"


def install_file(source, dest, mode=0o644):
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, dest)
    dest.chmod(mode)


def vendor_dependencies(target):
    project = tomllib.loads((ROOT / "backend/pyproject.toml").read_text())
    pending = list(project["project"]["dependencies"]) + ["httpx==0.28.1"]
    visited = set()
    while pending:
        requirement = Requirement(pending.pop())
        key = (requirement.name.lower(), frozenset(requirement.extras))
        if key in visited:
            continue
        visited.add(key)
        dist = metadata.distribution(requirement.name)
        if not requirement.specifier.contains(dist.version):
            raise ValueError(f"{requirement} does not match installed {dist.version}")
        for entry in dist.files or []:
            if entry.is_absolute() or ".." in entry.parts or "__pycache__" in entry.parts:
                continue
            if entry.name == "direct_url.json" or entry.suffix == ".pyc":
                continue
            install_file(dist.locate_file(entry), target / entry)
        for raw in dist.requires or []:
            dep = Requirement(raw)
            if not dep.marker or any(dep.marker.evaluate({"extra": extra})
                                     for extra in {""} | requirement.extras):
                pending.append(raw)


def build(output):
    if sys.version_info[:2] != (3, 12):
        raise RuntimeError("Use the Python 3.12 build environment")
    arch = subprocess.check_output(["dpkg", "--print-architecture"], text=True).strip()
    version = (ROOT / "VERSION").read_text().strip().lstrip("v") + "-1"
    output.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    env.pop("VITE_STUDIO_LIVE_REVIEW", None)
    subprocess.run(["npm", "run", "build"], cwd=ROOT / "frontend", env=env, check=True)
    with tempfile.TemporaryDirectory() as temp:
        stage = Path(temp)
        app = stage / "usr/lib/jcheng"
        for folder in ("backend/app", "packages/jcheng_core/jcheng_stats",
                       "packages/jcheng_core/jcheng_vision", "configs", "frontend/dist"):
            shutil.copytree(ROOT / folder, app / folder,
                            ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        install_file(ROOT / "VERSION", app / "VERSION")
        install_file(DESKTOP / "window.py", stage / "usr/bin/jcheng", 0o755)
        install_file(DESKTOP / "com.jcheng.Desktop.desktop",
                     stage / "usr/share/applications/com.jcheng.Desktop.desktop")
        install_file(DESKTOP / "dex-piper-studio-workspace.service",
                     stage / "usr/lib/systemd/user/dex-piper-studio-workspace.service")
        install_file(ROOT / "frontend/public/jcheng.png",
                     stage / "usr/share/icons/hicolor/256x256/apps/jcheng.png")
        vendor_dependencies(app / "vendor")
        (stage / "DEBIAN").mkdir()
        (stage / "DEBIAN/control").write_text(
            f"Package: jcheng\nVersion: {version}\nArchitecture: {arch}\n"
            "Maintainer: JCHENG Robotics <maintainers@users.noreply.github.com>\n"
            "Section: science\nPriority: optional\n"
            "Depends: python3.12, python3-gi, gir1.2-gtk-3.0, gir1.2-webkit2-4.1, systemd, libstdc++6, libc6 (>= 2.39)\n"
            "Conflicts: jcheng-studio\nReplaces: jcheng-studio\n"
            "Description: Jcheng robotics desktop and local device workspace\n")
        artifact = output / f"jcheng_{version}_{arch}.deb"
        subprocess.run(["dpkg-deb", "-Zzstd", "--root-owner-group", "--build",
                        str(stage), str(artifact)], check=True)
        print(artifact)


if __name__ == "__main__":
    build(Path(sys.argv[1]).resolve())
