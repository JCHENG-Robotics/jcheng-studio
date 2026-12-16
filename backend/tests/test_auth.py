"""Authentication: shared header token, server-side session cookie and CSRF."""

from __future__ import annotations

from dataclasses import replace

from fastapi.testclient import TestClient
import pytest
from starlette.websockets import WebSocketDisconnect

from app.auth import COOKIE_NAME
from app.config import Settings
from app.main import create_app


def _auth_settings(settings: Settings) -> Settings:
    return replace(settings, api_token="local-secret")


def test_non_loopback_bind_requires_a_token(monkeypatch):
    monkeypatch.setenv("BIND_HOST", "0.0.0.0")
    monkeypatch.delenv("ARMPI_BACKEND_TOKEN", raising=False)
    with pytest.raises(ValueError, match="ARMPI_BACKEND_TOKEN"):
        Settings.from_env(mode="mock")


def test_non_loopback_bind_accepts_a_token(monkeypatch):
    monkeypatch.setenv("BIND_HOST", "0.0.0.0")
    monkeypatch.setenv("ARMPI_BACKEND_TOKEN", "remote-secret")
    settings = Settings.from_env(mode="mock")
    assert settings.bind_host == "0.0.0.0"
    assert settings.api_token == "remote-secret"


def test_http_token_guard_rejects_query_tokens(settings, clock):
    app = create_app(settings=_auth_settings(settings), clock=clock)
    with TestClient(app) as client:
        assert client.get("/api/health").status_code == 200
        assert client.get("/api/auth/status").json() == {
            "required": True,
            "authenticated": False,
            "session_ttl_s": 8 * 3600,
        }
        rejected = client.get("/api/state")
        assert rejected.status_code == 401
        assert rejected.json()["error"]["code"] == "UNAUTHORIZED"
        assert client.get(
            "/api/state", headers={"X-Armpi-Token": "wrong"}
        ).status_code == 401
        # A long-lived token in a URL is not accepted.
        assert client.get("/api/state?token=local-secret").status_code == 401
        assert (
            client.get(
                "/api/state", headers={"X-Armpi-Token": "local-secret"}
            ).status_code
            == 200
        )


def test_session_cookie_login_and_logout(settings, clock):
    app = create_app(settings=_auth_settings(settings), clock=clock)
    with TestClient(app) as client:
        wrong = client.post("/api/auth/session", json={"token": "nope"})
        assert wrong.status_code == 401
        login = client.post("/api/auth/session", json={"token": "local-secret"})
        assert login.status_code == 200
        assert login.json()["authenticated"] is True
        cookie = client.cookies.get(COOKIE_NAME)
        assert cookie
        assert client.get("/api/state").status_code == 200
        assert client.get("/api/auth/status").json()["authenticated"] is True

        logout = client.post(
            "/api/auth/logout", headers={"Origin": "http://testserver"}
        )
        assert logout.status_code == 200
        assert client.get("/api/state").status_code == 401


def test_cookie_writes_reject_cross_site_origins(settings, clock):
    app = create_app(settings=_auth_settings(settings), clock=clock)
    with TestClient(app) as client:
        client.post("/api/auth/session", json={"token": "local-secret"})
        cross = client.post(
            "/api/control/acquire",
            json={"session_id": "csrf"},
            headers={"Origin": "http://evil.example"},
        )
        assert cross.status_code == 403
        assert cross.json()["error"]["code"] == "CSRF_REJECTED"
        same = client.post(
            "/api/control/acquire",
            json={"session_id": "same-origin"},
            headers={"Origin": "http://testserver"},
        )
        assert same.status_code == 200


def test_login_attempts_are_throttled(settings, clock):
    app = create_app(settings=_auth_settings(settings), clock=clock)
    with TestClient(app) as client:
        for _ in range(5):
            assert (
                client.post("/api/auth/session", json={"token": "wrong"}).status_code
                == 401
            )
        blocked = client.post("/api/auth/session", json={"token": "wrong"})
        assert blocked.status_code == 429
        assert blocked.json()["error"]["code"] == "AUTH_THROTTLED"


def test_websocket_accepts_header_or_cookie_but_not_query_token(settings, clock):
    app = create_app(settings=_auth_settings(settings), clock=clock)
    with TestClient(app) as client:
        with pytest.raises(WebSocketDisconnect):
            with client.websocket_connect("/api/ws/state"):
                pass
        with pytest.raises(WebSocketDisconnect):
            with client.websocket_connect("/api/ws/state?token=local-secret"):
                pass
        with client.websocket_connect(
            "/api/ws/state", headers={"X-Armpi-Token": "local-secret"}
        ) as websocket:
            assert "joints" in websocket.receive_json()

        client.post("/api/auth/session", json={"token": "local-secret"})
        with client.websocket_connect(
            "/api/ws/state", headers={"Origin": "http://testserver"}
        ) as websocket:
            assert "joints" in websocket.receive_json()


def test_mjpeg_snapshot_uses_the_same_boundary(settings, clock):
    app = create_app(settings=_auth_settings(settings), clock=clock)
    with TestClient(app) as client:
        assert client.get("/api/peripherals/camera/snapshot").status_code == 401
        client.post("/api/auth/session", json={"token": "local-secret"})
        assert client.get("/api/peripherals/camera/snapshot").status_code == 200


def test_cookie_writes_require_a_valid_same_origin(settings, clock):
    app = create_app(settings=_auth_settings(settings), clock=clock)
    with TestClient(app) as client:
        client.post("/api/auth/session", json={"token": "local-secret"})
        missing = client.post("/api/control/acquire", json={"session_id": "no-origin"})
        assert missing.status_code == 403
        assert missing.json()["error"]["code"] == "CSRF_REJECTED"
        invalid = client.post(
            "/api/control/acquire",
            json={"session_id": "bad-origin"},
            headers={"Origin": "null"},
        )
        assert invalid.status_code == 403
        cross_site = client.post(
            "/api/control/acquire",
            json={"session_id": "fetch-metadata"},
            headers={
                "Origin": "http://testserver",
                "Sec-Fetch-Site": "cross-site",
            },
        )
        assert cross_site.status_code == 403


def test_header_authenticated_scripts_keep_working_without_origin(settings, clock):
    app = create_app(settings=_auth_settings(settings), clock=clock)
    with TestClient(app) as client:
        accepted = client.post(
            "/api/control/acquire",
            json={"session_id": "script"},
            headers={"X-Armpi-Token": "local-secret"},
        )
        assert accepted.status_code == 200
        lease = accepted.json()
        released = client.post(
            "/api/control/release",
            json={"lease_id": lease["lease_id"], "session_id": "script"},
            headers={"X-Armpi-Token": "local-secret"},
        )
        assert released.status_code == 200
        # A script behind a proxy may carry a foreign Origin; the custom
        # header, not a cookie, is its credential, so no CSRF rule applies.
        proxied = client.post(
            "/api/control/acquire",
            json={"session_id": "script-proxy"},
            headers={
                "X-Armpi-Token": "local-secret",
                "Origin": "https://proxy.example",
            },
        )
        assert proxied.status_code == 200


def test_cookie_websocket_requires_a_same_origin(settings, clock):
    app = create_app(settings=_auth_settings(settings), clock=clock)
    with TestClient(app) as client:
        client.post("/api/auth/session", json={"token": "local-secret"})
        with pytest.raises(WebSocketDisconnect):
            with client.websocket_connect("/api/ws/state") as websocket:
                websocket.receive_json()
        with pytest.raises(WebSocketDisconnect):
            with client.websocket_connect(
                "/api/ws/state", headers={"Origin": "https://evil.example"}
            ) as websocket:
                websocket.receive_json()
        with client.websocket_connect(
            "/api/ws/state", headers={"Origin": "http://testserver"}
        ) as websocket:
            assert "joints" in websocket.receive_json()


def test_explicit_trusted_proxy_origin_is_accepted(settings, clock):
    trusted = replace(
        _auth_settings(settings), allowed_origins=("https://proxy.example",)
    )
    app = create_app(settings=trusted, clock=clock)
    with TestClient(app) as client:
        client.post("/api/auth/session", json={"token": "local-secret"})
        accepted = client.post(
            "/api/control/acquire",
            json={"session_id": "proxy"},
            headers={"Origin": "https://proxy.example"},
        )
        assert accepted.status_code == 200
        rejected = client.post(
            "/api/control/acquire",
            json={"session_id": "other-proxy"},
            headers={"Origin": "https://other.example"},
        )
        assert rejected.status_code == 403


def test_origin_settings_reject_wildcards(monkeypatch):
    monkeypatch.setenv("JCHENG_STUDIO_ALLOWED_ORIGINS", "*")
    with pytest.raises(ValueError, match="wildcard"):
        Settings.from_env(mode="mock")


def test_capture_absence_attestation_is_required(monkeypatch):
    monkeypatch.setenv(
        "JCHENG_CAPTURE_ABSENCE_POLICY", "attested_sole_writer"
    )
    monkeypatch.delenv("JCHENG_CAPTURE_ABSENCE_ATTESTATION", raising=False)
    with pytest.raises(ValueError, match="ATTESTATION"):
        Settings.from_env(mode="mock")


def test_cookie_same_origin_requires_the_same_scheme(settings, clock):
    app = create_app(settings=_auth_settings(settings), clock=clock)
    with TestClient(app) as client:
        client.post("/api/auth/session", json={"token": "local-secret"})
        scheme_mismatch = client.post(
            "/api/control/acquire",
            json={"session_id": "scheme"},
            headers={"Origin": "https://testserver"},
        )
        assert scheme_mismatch.status_code == 403
        default_port = client.post(
            "/api/control/acquire",
            json={"session_id": "default-port"},
            headers={"Origin": "http://testserver:80"},
        )
        assert default_port.status_code == 200


@pytest.mark.parametrize(
    "origin",
    [
        "http://testserver/",
        "http://testserver/path",
        "http://testserver?x=1",
        "http://testserver#fragment",
        "http://user@testserver",
        "http://user:pass@testserver",
        "null",
    ],
)
def test_cookie_origin_with_invalid_syntax_is_rejected(settings, clock, origin):
    app = create_app(settings=_auth_settings(settings), clock=clock)
    with TestClient(app) as client:
        client.post("/api/auth/session", json={"token": "local-secret"})
        rejected = client.post(
            "/api/control/acquire",
            json={"session_id": "bad-origin"},
            headers={"Origin": origin},
        )
        assert rejected.status_code == 403
        assert rejected.json()["error"]["code"] == "CSRF_REJECTED"


def test_allowlisted_origin_overrides_cross_site_fetch_metadata(settings, clock):
    trusted = replace(
        _auth_settings(settings), allowed_origins=("https://proxy.example",)
    )
    app = create_app(settings=trusted, clock=clock)
    with TestClient(app) as client:
        client.post("/api/auth/session", json={"token": "local-secret"})
        # An explicit reverse-proxy allowlist is a trust decision: a browser
        # hosted on that origin may send Sec-Fetch-Site: cross-site.
        accepted = client.post(
            "/api/control/acquire",
            json={"session_id": "cross-site-allowlisted"},
            headers={
                "Origin": "https://proxy.example",
                "Sec-Fetch-Site": "cross-site",
            },
        )
        assert accepted.status_code == 200
        # A cross-site hint for an origin that is not allowlisted is vetoed.
        rejected = client.post(
            "/api/control/acquire",
            json={"session_id": "cross-site-other"},
            headers={
                "Origin": "http://testserver",
                "Sec-Fetch-Site": "cross-site",
            },
        )
        assert rejected.status_code == 403


def test_header_token_is_not_bound_by_the_cookie_origin_rule(settings, clock):
    app = create_app(settings=_auth_settings(settings), clock=clock)
    with TestClient(app) as client:
        accepted = client.post(
            "/api/control/acquire",
            json={"session_id": "header-script"},
            headers={
                "X-Armpi-Token": "local-secret",
                "Origin": "https://proxy.example/path",
                "Sec-Fetch-Site": "cross-site",
            },
        )
        assert accepted.status_code == 200


def test_allowed_origin_with_path_is_rejected_at_startup(monkeypatch):
    monkeypatch.setenv(
        "JCHENG_STUDIO_ALLOWED_ORIGINS", "https://proxy.example/path"
    )
    with pytest.raises(ValueError, match="explicit"):
        Settings.from_env(mode="mock")


def test_allowed_origin_ws_scheme_is_rejected_at_startup(monkeypatch):
    monkeypatch.setenv("JCHENG_STUDIO_ALLOWED_ORIGINS", "wss://proxy.example")
    with pytest.raises(ValueError, match="explicit"):
        Settings.from_env(mode="mock")


def test_non_ascii_token_is_rejected_without_500(settings, clock):
    from app.auth import SessionStore, auth_method

    # Raw latin-1 header bytes reach the middleware as a str containing "é";
    # hmac.compare_digest(str) would raise TypeError there.
    scope = {
        "type": "http",
        "headers": [(b"x-armpi-token", "é".encode("latin-1"))],
    }
    assert auth_method(scope, token="local-secret", sessions=SessionStore()) is None
    app = create_app(settings=_auth_settings(settings), clock=clock)
    with TestClient(app) as client:
        body = client.post("/api/auth/session", json={"token": "é"})
        assert body.status_code == 401
        assert body.json()["error"]["code"] == "UNAUTHORIZED"


def test_logout_is_public_and_clears_the_cookie(settings, clock):
    app = create_app(settings=_auth_settings(settings), clock=clock)
    with TestClient(app) as client:
        # Even with no valid session (expired/evicted cookie), logout succeeds
        # and clears the browser cookie instead of returning 401.
        response = client.post("/api/auth/logout")
        assert response.status_code == 200
        assert response.json()["authenticated"] is False
