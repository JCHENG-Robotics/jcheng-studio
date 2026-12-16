"""Use the configured read-only SSH connection. No helper installation on the data server."""
import os
from pathlib import Path
import shlex
import subprocess

from .config import HOST, ROOT, site


def remote(command, args=(), *, python="python3", stdin=None, timeout=180, stdout=None):
    config = site()
    env = {**os.environ, "SSH_ASKPASS": config["askpass"], "SSH_ASKPASS_REQUIRE": "force"}
    cmd = ["ssh", "-T", "-o", "PreferredAuthentications=password", "-o", "NumberOfPasswordPrompts=1",
           "-o", "StrictHostKeyChecking=yes", "-o", "ConnectTimeout=7", config["user"] + "@" + HOST,
           shlex.join([python, "-c", command, ROOT, *map(str,args)])]
    return subprocess.run(cmd, input=stdin or b"", stdout=stdout or subprocess.PIPE, stderr=subprocess.PIPE,
                          check=True, timeout=timeout, env=env).stdout


def metadata(mode, *, stdin=None, stdout=None):
    if mode not in ("inventory", "telemetry"):
        raise ValueError("unsupported read")
    code = Path(__file__).with_name("reader.py").read_text()
    return remote(code, [mode], stdin=stdin, stdout=stdout)

PROBE = """
import av,json,sys
from pathlib import Path
root=Path(sys.argv[1]).resolve()
durations={}
for relative in json.load(sys.stdin):
    path=(root/relative).resolve()
    if not path.is_relative_to(root):raise ValueError('Invalid recording')
    with av.open(str(path)) as container:
        s=container.streams.video[0]
        durations[relative]=float(s.duration*s.time_base) if s.duration is not None else container.duration/av.time_base
print(json.dumps(durations))
"""
ENCODE = """
import os,sys,subprocess
from pathlib import Path
root=Path(sys.argv[1]).resolve()
path=Path(sys.argv[2]).resolve()
if not path.is_relative_to(root) or path.suffix!='.mp4': raise ValueError('Invalid indexed recording')
if [path.stat().st_size,path.stat().st_mtime_ns]!=list(map(int,sys.argv[5:7])): raise ValueError('Recording changed')
ff=sys.argv[7]
os.execv(ff,[ff,'-nostdin','-hide_banner','-loglevel','error','-threads','2','-ss',sys.argv[3],'-i',str(path),'-t',sys.argv[4],'-map','0:v:0','-an','-vf',"scale='min(720,iw)':-2",'-c:v','libx264','-threads','2','-preset','ultrafast','-crf','24','-pix_fmt','yuv420p','-movflags','frag_keyframe+empty_moov+default_base_moof','-f','mp4','pipe:1'])
"""


def preview(view):
    return remote(ENCODE, [view["path"], view["start"], view["end"] - view["start"],
                           *view["fileStat"], site()["ffmpeg"]], timeout=70)
