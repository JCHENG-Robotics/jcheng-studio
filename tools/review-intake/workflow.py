"""Loopback workbench API for review, training release and intake operations."""
import json
import hashlib
import re
import sqlite3
import subprocess
import sys
import time
from datetime import datetime, timezone
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

from register import HOST, OUTPUT, STATE
from learning_check import CHECKS, REPORTS, state_path
from minio_status import status as minio_status

DATABASE = STATE / "review.sqlite3"
ACTOR = re.compile(r"[^\x00-\x1f\x7f]{1,80}")


def connect():
    db = sqlite3.connect(DATABASE, timeout=8)
    db.row_factory = sqlite3.Row
    db.execute("""CREATE TABLE IF NOT EXISTS review (
        id INTEGER PRIMARY KEY, dataset TEXT NOT NULL, episode INTEGER NOT NULL,
        revision TEXT NOT NULL, actor TEXT NOT NULL, decision TEXT NOT NULL, reason TEXT NOT NULL,
        at TEXT NOT NULL)""")
    db.execute("CREATE INDEX IF NOT EXISTS review_episode ON review(dataset, episode, revision, id)")
    db.execute("""CREATE TABLE IF NOT EXISTS claim (
        dataset TEXT NOT NULL, episode INTEGER NOT NULL, revision TEXT NOT NULL,
        owner TEXT NOT NULL, client TEXT NOT NULL, expires REAL NOT NULL,
        PRIMARY KEY (dataset, episode, revision))""")
    return db


def groups():
    file = OUTPUT / "catalog-intake-5090.json"
    intake = json.loads(file.read_text())["groups"] if file.exists() else []
    main = OUTPUT / "snapshot.json"
    if not main.is_file():
        return intake
    snapshots = [json.loads(main.read_text())]
    additional = OUTPUT / "catalog-review-snapshots.json"
    if additional.is_file():
        snapshots.extend(json.loads(additional.read_text()).values())
    return intake + [
        {"id": dataset["id"], "revision": dataset["revision"], "scenario": dataset.get("scenario", ""),
         "task": dataset.get("taskTitle", dataset["title"]), "episodes": [
             {**episode, "fingerprint": hashlib.sha256(f"{dataset['revision']}:{episode['id']}".encode()).hexdigest(),
              "issues": ["结构检查待核验"] if episode["technical"] == "pending"
                        else ["结构检查失败"] if episode["technical"] == "fail" else []}
             for episode in snapshot["episodes"] if episode["views"]
         ]}
        for snapshot in snapshots for dataset in [snapshot["dataset"]]
    ]


def lookup(dataset, episode):
    for group in groups():
        if group["id"] != dataset:
            continue
        for row in group["episodes"]:
            if row["id"] == episode:
                return group, row
    raise ValueError("找不到已登记回合")


def history(db, dataset, episode, revision):
    return [dict(row) for row in db.execute("""
        SELECT id, actor, decision, reason, at FROM review
        WHERE dataset=? AND episode=? AND revision=? ORDER BY id DESC
    """, (dataset, episode, revision))]


def active_claim(db, dataset, episode, revision):
    return db.execute("""SELECT owner, client, expires FROM claim
        WHERE dataset=? AND episode=? AND revision=? AND expires>?""",
        (dataset, episode, revision, time.time())).fetchone()


def release(history_rows):
    review = next((row for row in history_rows if row["decision"] in {"pass","fail","pending"}), None)
    return bool(review and review["decision"] == "pass" and history_rows[0]["decision"] == "approve")


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(OUTPUT), **kwargs)

    def send_json(self, value, status=200, download=False):
        body = json.dumps(value, ensure_ascii=False, indent=2).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        if download:
            self.send_header("Content-Disposition", 'attachment; filename="training-episodes.json"')
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def strip_workbench_prefix(self):
        if self.path.startswith("/review-workbench/"):
            self.path = self.path.removeprefix("/review-workbench")

    def do_HEAD(self):
        self.strip_workbench_prefix()
        super().do_HEAD()

    def do_GET(self):
        self.strip_workbench_prefix()
        request = urlsplit(self.path)
        if not request.path.startswith("/api/"):
            return super().do_GET()
        query = {key: values[0] for key, values in parse_qs(request.query).items()}
        try:
            if request.path == "/api/data-connections":
                intake_file = OUTPUT / "catalog-intake-5090.json"
                intake = json.loads(intake_file.read_text()) if intake_file.exists() else {}
                scanned_at = intake.get("scannedAt")
                fresh = scanned_at and (datetime.now(timezone.utc) - datetime.fromisoformat(scanned_at)).total_seconds() < 180
                dataset = query.get("dataset", "")
                report_path = REPORTS / f"{dataset}.json" if dataset in CHECKS else None
                evidence = None
                job_path = state_path(dataset) if dataset in CHECKS else None
                job = json.loads(job_path.read_text()) if job_path and job_path.is_file() else None
                if report_path and report_path.is_file():
                    report = json.loads(report_path.read_text())
                    evidence = {"dataset": report["dataset"]["id"], "summary": report["summary"],
                                "checkedAt": datetime.fromtimestamp(report_path.stat().st_mtime, timezone.utc).isoformat(),
                                "findings": [row for row in report["checks"] if row["status"] not in {"pass", "skip"}][:10]}
                return self.send_json({"scanner": {"active": bool(fresh and not intake.get("error")),
                                                  "scannedAt": scanned_at, "batches": len(intake.get("batches", [])),
                                                  "waiting": len(intake.get("waiting", [])), "error": intake.get("error")},
                                       "learning": {"available": dataset in CHECKS, "evidence": evidence, "job": job},
                                       "media": {"preview": True}, "minio": minio_status()})
            if request.path == "/api/review-capabilities":
                return self.send_json({"serverReview": True})
            if request.path == "/api/episode":
                group, episode = lookup(query["dataset"], int(query["episode"]))
                with connect() as db:
                    rows = history(db, group["id"], episode["id"], episode["fingerprint"])
                claim = active_claim(db, group["id"], episode["id"], episode["fingerprint"])
                return self.send_json({"history": rows, "approved": release(rows),
                                       "issueFlags": episode.get("issues", []), "owner": claim["owner"] if claim else None})
            if request.path == "/api/preview":
                _, episode = lookup(query["dataset"], int(query["episode"]))
                view = episode["views"][query["camera"]]
                payload = json.dumps(view, separators=(",", ":")).encode().hex()
                clip = subprocess.run(ssh_command() + ["preview " + payload],
                                      capture_output=True, check=True, timeout=30).stdout
                if len(clip) < 24 or clip[4:8] != b"ftyp":
                    raise ValueError("短片生成失败")
                self.send_response(200)
                self.send_header("Content-Type", "video/mp4")
                self.send_header("Content-Length", str(len(clip)))
                self.end_headers()
                return self.wfile.write(clip)
            if request.path == "/api/export":
                approved = []
                with connect() as db:
                    for group in groups():
                        if (query.get("task") and query["task"] != group["task"]) or not group["scenario"]:
                            continue
                        for episode in group["episodes"]:
                            rows = history(db, group["id"], episode["id"], episode["fingerprint"])
                            if release(rows):
                                approved.append({"dataset": group["id"], "scenario": group["scenario"],
                                                 "task": group["task"], "episode": episode["id"],
                                                 "revision": group.get("revision", episode["fingerprint"]), "frames": episode["frames"],
                                                 "views": episode["views"], "approval": rows[0]})
                return self.send_json({"episodes": approved}, download=True)
            self.send_json({"error": "接口不存在"}, 404)
        except (ValueError, KeyError) as exc:
            self.send_json({"error": str(exc)}, 400)
        except subprocess.SubprocessError:
            self.send_json({"error": "5090 短片生成失败，可重试"}, 502)

    def do_POST(self):
        self.strip_workbench_prefix()
        port = self.server.server_port
        if (self.headers.get("Host") not in {f"127.0.0.1:{port}",f"localhost:{port}"} or
            self.headers.get("Origin") != "http://" + self.headers["Host"] or
            self.headers.get_content_type() != "application/json"):
            return self.send_json({"error": "只接受工作台发起的本机请求"}, 403)
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 8192:
                raise ValueError("请求大小无效")
            body = json.loads(self.rfile.read(size))
            if self.path == "/api/rescan":
                result = subprocess.run(["systemctl","--user","start","--no-block","jcheng-studio-intake-5090.service"],
                                        capture_output=True, timeout=5)
                return self.send_json({"queued": result.returncode == 0}, 202 if result.returncode == 0 else 503)
            if self.path == "/api/learning-check":
                dataset = body["dataset"]
                if dataset not in CHECKS:
                    raise ValueError("当前数据集没有已登记的 Learning 原生路径")
                unit = "studio-learning-check-" + hashlib.sha256(dataset.encode()).hexdigest()[:12]
                script = str(__file__).replace("workflow.py", "learning_check.py")
                result = subprocess.run(["systemd-run","--user","--collect","--unit",unit,sys.executable,script,dataset],
                                        capture_output=True, timeout=8)
                return self.send_json({"queued": result.returncode == 0}, 202 if result.returncode == 0 else 409)
            if self.path == "/api/retry":
                catalog = json.loads((OUTPUT/"catalog-intake-5090.json").read_text())
                source = body["source"]
                if source not in {row["source"] for row in catalog["waiting"] + catalog["batches"]}:
                    raise ValueError("批次未登记")
                subprocess.Popen([sys.executable, __file__.replace("workflow.py","register.py"), source],
                                 stdin=subprocess.DEVNULL)
                return self.send_json({"queued": True}, 202)
            if self.path not in {"/api/review", "/api/claim"}:
                return self.send_json({"error": "接口不存在"}, 404)
            group, episode = lookup(body["dataset"], int(body["episode"]))
            actor, client = body["actor"].strip(), body["client"]
            if not ACTOR.fullmatch(actor) or not re.fullmatch(r"[a-f0-9-]{36}", client):
                raise ValueError("审核人或会话无效")
            keys = (group["id"],episode["id"],episode["fingerprint"])
            if self.path == "/api/claim":
                with connect() as db:
                    db.execute("BEGIN IMMEDIATE")
                    claim = active_claim(db, *keys)
                    if claim and claim["client"] != client:
                        return self.send_json({"error": "当前审核人 " + claim["owner"]}, 409)
                    if body.get("release"):
                        db.execute("DELETE FROM claim WHERE dataset=? AND episode=? AND revision=?", keys)
                    else:
                        db.execute("INSERT OR REPLACE INTO claim VALUES(?,?,?,?,?,?)", (*keys, actor, client, time.time()+900))
                return self.send_json({"saved": True})
            decision, reason = (body[key].strip() for key in ("decision","reason"))
            if not ACTOR.fullmatch(actor) or not 0 < len(reason) <= 1000 or decision not in {"pass","fail","pending","approve","revoke"}:
                raise ValueError("请填写审核人、结论和理由")
            with connect() as db:
                db.execute("BEGIN IMMEDIATE")
                rows = history(db, *keys)
                claim = active_claim(db, *keys)
                if claim and claim["client"] != client:
                    return self.send_json({"error": "当前审核人 " + claim["owner"]}, 409)
                if body.get("previous") != (rows[0]["id"] if rows else None):
                    return self.send_json({"error": "审核记录已更新，请刷新后重试"}, 409)
                if decision == "approve" and episode.get("technical") == "fail":
                    raise ValueError("结构检查失败，无法准入")
                if decision == "approve" and (not group["scenario"] or not rows or rows[0]["decision"] not in {"pass","revoke"}):
                    raise ValueError("须先确认任务归属并保存通过判定")
                if decision == "approve" and not any(row["decision"] == "pass" for row in rows):
                    raise ValueError("须先保存通过判定")
                if decision == "revoke" and not release(rows):
                    raise ValueError("当前回合尚未准入")
                db.execute("INSERT INTO review(dataset,episode,revision,actor,decision,reason,at) VALUES(?,?,?,?,?,?,?)",
                           (group["id"],episode["id"],episode["fingerprint"],actor,decision,reason,
                            datetime.now(timezone.utc).isoformat()))
                db.execute("DELETE FROM claim WHERE dataset=? AND episode=? AND revision=?", keys)
            self.send_json({"saved": True}, 201)
        except (ValueError, KeyError, TypeError, AttributeError, subprocess.SubprocessError) as exc:
            self.send_json({"error": str(exc)}, 400)


def ssh_command():
    return ["ssh","-T","-i",str(STATE/"scan_key"),"-o","IdentitiesOnly=yes",
            "-o","BatchMode=yes","-o","StrictHostKeyChecking=yes","-o","ConnectTimeout=8",HOST]


if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", int(sys.argv[1]) if len(sys.argv) > 1 else 4178), Handler).serve_forever()
