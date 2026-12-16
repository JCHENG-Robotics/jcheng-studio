"""Byte-exact, non-destructive Studio transfer to the configured 5090 account."""
import json
from pathlib import Path
import re
import shlex
import shutil
import subprocess

# This file inventory runs unchanged on the source, staging and destination.
INVENTORY = '''
import hashlib,json,os,stat
from pathlib import Path
def inventory(root):
    root=Path(root)
    if not root.is_dir() or root.resolve()!=root.absolute():
        raise ValueError("untrusted source root")
    result={}
    for path in sorted(root.rglob("*")):
        mode=path.lstat().st_mode
        if stat.S_ISDIR(mode):
            continue
        if not stat.S_ISREG(mode):
            raise ValueError("links and special files are not recordings")
        h=hashlib.sha256()
        with path.open("rb") as f:
            for block in iter(lambda:f.read(1024*1024), b""):
                h.update(block)
        result[str(path.relative_to(root))]=[path.stat().st_size,h.hexdigest()]
    if not result:
        raise ValueError("empty recording")
    return result
'''

# The receiver sees only an application-generated hex key and fixed subpaths.
RECEIVE = INVENTORY + '''
import fcntl,shutil,sys
root=Path(sys.argv[1])
key=sys.argv[2]
expected=json.load(sys.stdin)
root.mkdir(mode=0o700,parents=True,exist_ok=True)
if root.resolve()!=root.absolute():
    raise ValueError("invalid archive root")
with (root/".publish.lock").open("a") as lock:
    fcntl.flock(lock,fcntl.LOCK_EX)
    final=root/key
    pending=root/(".partial-"+key)
    if final.exists():
        if inventory(final)!=expected:
            raise ValueError("archive collision")
        print("verified")
    elif sys.argv[3]=="prepare":
        if shutil.disk_usage(root).free < sum(row[0] for row in expected.values())+int(sys.argv[4]):
            raise OSError("insufficient archive space")
        pending.mkdir(mode=0o700,exist_ok=True)
        if pending.resolve()!=pending.absolute():
            raise ValueError("invalid partial")
        print("ready")
    else:
        if inventory(pending)!=expected:
            raise ValueError("archive checksum mismatch")
        pending.rename(final)
        print("verified")
'''


def inventory(root):
    output = subprocess.check_output(["python3", "-c", INVENTORY +
        "\nimport sys;print(json.dumps(inventory(sys.argv[1])))", str(root)], timeout=1800)
    return json.loads(output)


def secure_remote(host, password):
    if not re.fullmatch(r"[a-z0-9_-]+@[a-zA-Z0-9.-]+", host):
        raise ValueError("invalid archive host")
    ssh = ["sshpass", "-f", str(password), "ssh", "-T", "-o", "PubkeyAuthentication=no",
           "-o", "StrictHostKeyChecking=yes", "-o", "ConnectTimeout=6",
           "-o", "ServerAliveInterval=15", "-o", "ServerAliveCountMax=3"]
    return ssh, host


def remote_path(path):
    if not re.fullmatch(r"/[A-Za-z0-9_./-]+", str(path)) or ".." in Path(path).parts:
        raise ValueError("invalid recording path")
    return str(path)


def execute(remote, code, args, data=None):
    command = ["python3", "-c", code, *map(str, args)]
    if remote:
        ssh, host = remote
        command = [*ssh, host, shlex.join(command)]
    return subprocess.check_output(command, input=json.dumps(data).encode(), timeout=1800).decode().strip()


def pull(remote, source, scratch, reserve):
    source = remote_path(source)
    ssh, host = remote
    scan = INVENTORY + '\nimport sys;print(json.dumps(inventory(sys.argv[1])))'
    expected = json.loads(execute(remote, scan, [source]))
    if shutil.disk_usage(scratch).free < reserve + sum(row[0] for row in expected.values()):
        raise OSError("insufficient staging space")
    subprocess.run(["rsync", "-rt", "--protect-args", "-e", shlex.join(ssh),
                    f"{host}:{source}/", str(scratch) + "/"], timeout=3600, check=True)
    if inventory(scratch) != expected or json.loads(execute(remote, scan, [source])) != expected:
        raise ValueError("recording changed during transfer")


def publish(remote, root, key, source, reserve):
    if not re.fullmatch("[0-9a-f]{64}", key):
        raise ValueError("bad archive key")
    root = remote_path(root)
    expected = inventory(source)
    if execute(remote, RECEIVE, [root, key, "prepare", reserve], expected) == "verified":
        return
    dest = f"{root}/.partial-{key}/"
    command = ["rsync", "-rt", "--partial", "--checksum", "--protect-args"]
    if remote:
        ssh, host = remote
        command += ["-e", shlex.join(ssh)]
        dest = host + ":" + dest
    subprocess.run([*command, str(source) + "/", dest], timeout=3600, check=True)
    if execute(remote, RECEIVE, [root, key, "commit"], expected) != "verified":
        raise ValueError("unconfirmed archive")
