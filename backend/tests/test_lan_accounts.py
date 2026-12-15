from dataclasses import replace
from functools import partial

import pytest
from starlette.responses import Response
from starlette.testclient import TestClient

from app.dataset_review.workflow import Workflow
from app.lan import supervision
from app.lan.accounts import Accounts, COOKIE, REVIEW_COOKIE, API
from app.lan.thor_review import collector_report


@pytest.fixture
def lab(tmp_path):
    db = tmp_path / "review.sqlite3"
    accounts = Accounts(db)
    workflow = Workflow(db, lambda: [])
    seen = []

    def issue(role, name=None, action="person"):
        fields = {"action": action, "name": name or role}
        if action == "person":
            fields["role"] = role
        result = workflow.handle("action", key="", local=True, session="", body=fields)
        if action == "person":
            return result["key"]

    async def downstream(scope, receive, send):
        seen.append(dict(scope["headers"]))
        await Response(status_code=204)(scope, receive, send)

    client = TestClient(partial(accounts.admit, downstream=downstream), headers={"origin": "http://testserver"})
    return accounts, client, issue, seen


def test_session_rotation_disable_expiry_and_logout(lab):
    accounts, client, issue, seen = lab
    assert client.get("/").status_code == 204
    assert client.get("/api/auth/status").json()["actor"] is None
    assert client.get("/api/capture/status").status_code == 401
    assert client.post("/api/motion/stop").status_code == 204
    assert client.post("/api/motion/stop", headers={"origin": "http://other"}).status_code == 403
    key = issue("manager")
    client.cookies.set(REVIEW_COOKIE, key)
    assert client.get(API + "state").status_code == 401
    response = client.post("/api/auth/session", json={"token": key})
    assert response.status_code == 200
    assert key not in response.text + response.headers["set-cookie"]
    assert "HttpOnly" in response.headers["set-cookie"] and "SameSite=strict" in response.headers["set-cookie"]
    assert client.get("/api/auth/status").json()["actor"] == {"role": "manager", "name": "manager"}
    assert client.get("/api/consoles").status_code == 204
    assert b"cookie" not in seen[-1]
    assert client.get(API + "state").status_code == 204
    assert seen[-1][b"cookie"] == f"{REVIEW_COOKIE}={key}".encode()
    replacement = issue("manager")
    assert client.get("/api/consoles").status_code == 401
    assert client.post(API + "login", json={"key": key}).status_code == 401
    assert client.post(API + "login", json={"key": replacement}).status_code == 204
    sid = client.cookies.get(COOKIE)
    accounts.sessions[sid] = replace(accounts.sessions[sid], deadline=0)
    assert client.get(API + "state").status_code == 401
    assert client.post("/api/auth/session", json={"token": replacement}).status_code == 200
    assert client.post("/api/auth/logout").status_code == 200
    assert not accounts.sessions
    assert client.get("/api/consoles").status_code == 401
    assert client.post("/api/auth/session", json={"token": replacement}).status_code == 200
    issue("manager", action="disable")
    assert client.get(API + "state").status_code == 401


@pytest.mark.parametrize("role", ["collector", "reviewer"])
def test_roles_and_cookie_isolation(lab, role):
    _, client, issue, seen = lab
    manager = issue("manager")
    key = issue(role)
    assert client.post("/api/auth/session", json={"token": key}).status_code == 200
    client.cookies.set(REVIEW_COOKIE, manager)
    assert client.get("/_studio-lan/delivery").status_code == 403
    for path in ["/api/motion/start", "/_studio-lan/services", "/_studio-lan/vla/test"]:
        assert client.post(path, json={}).status_code == 403
    assert client.get("/api/capture/targets").status_code == (204 if role == "collector" else 403)
    assert client.get(API + "state").status_code == (204 if role == "reviewer" else 403)
    assert manager.encode() not in seen[-1].get(b"cookie", b"")


def test_throttle_and_unavailable_database(lab):
    accounts, client, issue, _ = lab
    key = issue("manager")
    for _ in range(accounts.throttle.max_failures):
        assert client.post(API + "login", json={"key": " "}).status_code == 401
    assert client.post("/api/auth/session", json={"token": key}).status_code == 429
    accounts.throttle = type(accounts.throttle)()
    assert client.post("/api/auth/session", json={"token": key}).status_code == 200
    accounts.database.unlink()
    assert client.get("/api/consoles").status_code == 503
    assert not accounts.database.exists()


def test_service_controls_are_fixed_state_checked_and_rate_limited(lab, monkeypatch):
    _, client, issue, _ = lab
    calls = []

    def fake(*args):
        if args[0] == "show":
            return "\n\n".join(f"Id={unit}\nActiveState={'active' if key=='review' else 'inactive'}"
                "\nLoadState=loaded\nResult=success" for key, (_, unit) in supervision.UNITS.items())
        calls.append(args)

    monkeypatch.setattr(supervision, "systemctl", fake)
    assert client.post("/api/auth/session", json={"token": issue("manager")}).status_code == 200
    path = "/_studio-lan/services"
    rows = {item["id"]: item for item in client.get(path).json()["units"]}
    assert rows["archive"]["state"] == "idle"
    assert rows["agx"]["action"] is None
    for body in ({"unit": "agx"}, {"unit": ["review"]}, {"unit": "archive", "arg": "extra"}, {"unit": "other"}):
        assert client.post(path, json=body).status_code == 400
    assert client.post(path, json={"unit": "review"}).status_code == 409
    assert client.post(path, json={"unit": "archiveTimer"}).status_code == 202
    assert client.post(path, json={"unit": "archive"}).status_code == 202
    assert client.post(path, json={"unit": "archive"}).status_code == 429
    assert calls == [("--no-block", "start", "jcheng-studio-archive.timer"),
                     ("--no-block", "start", "jcheng-studio-archive.service")]


def test_collector_report_does_not_mutate_manager_data():
    row = {"count": 1, "archiveDataset": "private"}
    report = {"batches": [{"batch": "x", "dataset": "private"}],
              "registry": {"groups": ["private"], "sources": [{"batches": [row]}]}}
    scoped = collector_report(report)
    assert "private" not in str(scoped)
    assert report["registry"]["groups"] == ["private"]
    assert "archiveDataset" in row
