from __future__ import annotations

import re
from pathlib import Path
from fastapi.testclient import TestClient

from app.db import LocalSQLiteDatabase
from app.main import create_app

ROOT_DIR = Path(__file__).resolve().parent.parent
FRONTEND_DIR = ROOT_DIR / "frontend"
DOCS_DIR = ROOT_DIR / "docs"
PAGES_ORIGIN = "https://husoflix.github.io"

FORBIDDEN_SECRET_PATTERNS = [
    re.compile(r"TURSO_AUTH_TOKEN", re.IGNORECASE),
    re.compile(r"TURSO_DATABASE_URL", re.IGNORECASE),
    re.compile(r"APP_SECRET_KEY", re.IGNORECASE),
    re.compile(r"\.turso\.io", re.IGNORECASE),
    re.compile(r"libsql://", re.IGNORECASE),
    re.compile(r"eyJhbGci"),
]


def _make_client():
    db = LocalSQLiteDatabase(":memory:")
    app = create_app(db_override=db, start_worker=False)
    return TestClient(app)


def test_cors_preflight_and_headers():
    with _make_client() as client:
        # Preflight OPTIONS from GitHub Pages origin
        pre = client.options(
            "/api/auth/login",
            headers={
                "Origin": PAGES_ORIGIN,
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "Content-Type,X-Session-Token",
            },
        )
        assert pre.status_code == 200
        assert pre.headers.get("access-control-allow-origin") == PAGES_ORIGIN
        assert pre.headers.get("access-control-allow-credentials") == "true"

        # Actual GET from GitHub Pages origin
        res = client.get("/api/auth/profiles", headers={"Origin": PAGES_ORIGIN})
        assert res.status_code == 200
        assert res.headers.get("access-control-allow-origin") == PAGES_ORIGIN
        assert res.headers.get("access-control-allow-credentials") == "true"


def test_cross_origin_header_token_flow_without_cookies():
    with _make_client() as client:
        profiles = client.get("/api/auth/profiles", headers={"Origin": PAGES_ORIGIN}).json()
        gid = profiles["group"]["id"]
        h_id, d_id, a_id = [p["id"] for p in profiles["profiles"]]

        # Login simulating HTTPS behind Render proxy
        login_res = client.post(
            "/api/auth/login",
            json={"user_id": h_id, "group_id": gid},
            headers={"Origin": PAGES_ORIGIN, "X-Forwarded-Proto": "https"},
        )
        assert login_res.status_code == 200
        set_cookie = login_res.headers.get("set-cookie", "").lower()
        assert "samesite=none" in set_cookie
        assert "secure" in set_cookie

        token = login_res.json()["token"]
        # Clear cookies to simulate iOS Safari blocking third-party cookies
        client.cookies.clear()
        auth_headers = {"Origin": PAGES_ORIGIN, "X-Session-Token": token}

        assert client.get("/api/auth/me", headers=auth_headers).json()["user"]["name"] == "Hüseyin"
        assert client.get("/api/dashboard", headers=auth_headers).status_code == 200

        # Shopping item -> check -> purchase -> partial payment -> note
        item = client.post("/api/shopping-items", json={"name": "Ekmek"}, headers=auth_headers).json()
        assert client.post(f"/api/shopping-items/{item['id']}/toggle-check", headers=auth_headers).status_code == 200

        purchase = client.post(
            "/api/purchases",
            json={
                "title": "Pages Test",
                "total_tl": "900",
                "paid_by": h_id,
                "participant_ids": [h_id, d_id, a_id],
                "shopping_item_ids": [item["id"]],
            },
            headers=auth_headers,
        ).json()
        assert client.get("/api/payments", headers=auth_headers).json()["total_unpaid_debt_kurus"] == 60000

        pay = client.post(
            "/api/payments",
            json={"from_user_id": d_id, "to_user_id": h_id, "amount_tl": "100"},
            headers=auth_headers,
        ).json()
        assert client.get("/api/payments", headers=auth_headers).json()["total_unpaid_debt_kurus"] == 50000

        note = client.post("/api/notes", json={"title": "Not", "content": "İçerik"}, headers=auth_headers).json()
        assert client.delete(f"/api/notes/{note['id']}", headers=auth_headers).status_code == 200
        assert client.delete(f"/api/payments/{pay['id']}", headers=auth_headers).status_code == 200
        assert client.delete(f"/api/purchases/{purchase['id']}", headers=auth_headers).status_code == 200

        # Also verify Authorization: Bearer header works
        assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code == 200

        # Logout revokes token
        assert client.post("/api/auth/logout", headers=auth_headers).status_code == 200
        assert client.get("/api/auth/me", headers=auth_headers).status_code == 401


def test_local_server_serves_frontend_relative_assets():
    with _make_client() as client:
        for path in [
            "/",
            "/config.js",
            "/css/styles.css",
            "/js/utils.js",
            "/js/api.js",
            "/js/modals.js",
            "/js/views.js",
            "/js/app.js",
            "/vendor/lucide.min.js",
        ]:
            r = client.get(path)
            assert r.status_code == 200, f"{path} failed with {r.status_code}"
        health = client.get("/api/health").json()
        assert health["ok"] is True


def test_docs_pages_build_integrity_and_no_secrets():
    required_files = [
        ".nojekyll",
        "index.html",
        "404.html",
        "config.js",
        "css/styles.css",
        "js/utils.js",
        "js/api.js",
        "js/modals.js",
        "js/views.js",
        "js/app.js",
        "vendor/lucide.min.js",
    ]
    for rel in required_files:
        assert (DOCS_DIR / rel).exists(), f"Missing docs/{rel}"

    index_html = (DOCS_DIR / "index.html").read_text(encoding="utf-8")
    assert "/static/" not in index_html
    assert 'href="./css/styles.css"' in index_html
    assert 'src="./config.js"' in index_html
    assert 'src="./vendor/lucide.min.js"' in index_html
    assert 'src="./js/app.js"' in index_html

    docs_cfg = (DOCS_DIR / "config.js").read_text(encoding="utf-8")
    assert 'const BUILD_API_BASE_URL = "https://not-defteri-zeta.vercel.app";' in docs_cfg

    # Ensure zero secrets or .env leak into frontend/ or docs/
    for folder in (FRONTEND_DIR, DOCS_DIR):
        for path in folder.rglob("*"):
            if not path.is_file():
                continue
            assert not path.name.startswith(".env"), f"Env file found in {path}"
            if path.suffix.lower() in {".html", ".css", ".js", ".json", ".svg"}:
                content = path.read_text(encoding="utf-8", errors="ignore")
                for pat in FORBIDDEN_SECRET_PATTERNS:
                    assert not pat.search(content), f"Secret pattern {pat.pattern} found in {path}"


def test_stale_cookie_does_not_override_valid_header_token():
    with _make_client() as client:
        profiles = client.get("/api/auth/profiles").json()
        gid = profiles["group"]["id"]
        h_id = profiles["profiles"][0]["id"]

        login_res = client.post("/api/auth/login", json={"user_id": h_id, "group_id": gid})
        assert login_res.status_code == 200
        valid_token = login_res.json()["token"]

        # Inject a stale/invalid session cookie to simulate an old session remaining in browser
        client.cookies.set("ond_session", "stale-invalid-token-value")
        headers = {"X-Session-Token": valid_token}

        assert client.get("/api/auth/me", headers=headers).status_code == 200
        item_res = client.post("/api/shopping-items", json={"name": "Kahve"}, headers=headers)
        assert item_res.status_code == 201
        note_res = client.post("/api/notes", json={"content": "Test notu"}, headers=headers)
        assert note_res.status_code == 201

        # Logout revokes both valid header token and any cookie token
        assert client.post("/api/auth/logout", headers=headers).status_code == 200
        assert client.get("/api/auth/me", headers=headers).status_code == 401


def test_production_without_turso_returns_503_instead_of_memory_sqlite(monkeypatch):
    from app import config

    monkeypatch.setattr(config, "IS_PRODUCTION", True)
    monkeypatch.setattr(config, "IS_SERVERLESS", True)
    monkeypatch.setattr(config, "ALLOW_EPHEMERAL_DB", False)
    monkeypatch.setattr(config, "TURSO_DATABASE_URL", "")
    monkeypatch.setattr(config, "TURSO_AUTH_TOKEN", "")

    app = create_app(db_override=None, start_worker=False)
    with TestClient(app) as client:
        health = client.get("/api/health", headers={"Origin": "https://not-defteri-zeta.vercel.app"})
        assert health.status_code == 503
        body = health.json()
        assert body["ok"] is False
        assert body["db_mode"] == "unconfigured"
        assert body["realtime_mode"] == "poll"
        assert health.headers.get("access-control-allow-origin") == "https://not-defteri-zeta.vercel.app"

        prof = client.get("/api/auth/profiles", headers={"Origin": "https://not-defteri-zeta.vercel.app"})
        assert prof.status_code == 503
        assert prof.headers.get("access-control-allow-origin") == "https://not-defteri-zeta.vercel.app"


def test_serverless_events_returns_poll_mode_immediately(monkeypatch):
    from app import config

    monkeypatch.setattr(config, "IS_SERVERLESS", True)
    with _make_client() as client:
        profiles = client.get("/api/auth/profiles").json()
        gid = profiles["group"]["id"]
        h_id = profiles["profiles"][0]["id"]
        token = client.post("/api/auth/login", json={"user_id": h_id, "group_id": gid}).json()["token"]

        ev = client.get("/api/events", headers={"X-Session-Token": token})
        assert ev.status_code == 200
        assert "event: connected" in ev.text
        assert '"mode": "poll"' in ev.text


def test_cors_allows_vercel_production_and_preview_origins():
    with _make_client() as client:
        for origin in [
            "https://not-defteri-zeta.vercel.app",
            "https://not-defteri-git-main.vercel.app",
        ]:
            pre = client.options(
                "/api/auth/login",
                headers={
                    "Origin": origin,
                    "Access-Control-Request-Method": "POST",
                    "Access-Control-Request-Headers": "Content-Type,X-Session-Token",
                },
            )
            assert pre.status_code == 200
            assert pre.headers.get("access-control-allow-origin") == origin
            assert pre.headers.get("access-control-allow-credentials") == "true"
