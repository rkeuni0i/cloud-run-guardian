"""공개 데모 모드 (--demo-only): 닫힌 경로, 데모 데이터만, 방문자별 분리."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from guardian.tools.demo import DEMO_PROJECT
from guardian.web.app import create_app
from guardian.web.demo_mode import COOKIE


@pytest.fixture()
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("GUARDIAN_DB", str(tmp_path / "demo.db"))
    return create_app(DEMO_PROJECT, demo_only=True)


def visitor(app) -> TestClient:
    c = TestClient(app)
    c.get("/")                                   # 첫 방문에서 익명 쿠키를 받는다
    c.headers["X-CSRF-Token"] = c.get("/api/csrf").json()["token"]
    return c


def test_closed_paths_return_404(app):
    c = visitor(app)
    for method, path in [("get", "/admin"), ("get", "/api/admin/summary"), ("get", "/login"), ("get", "/auth/google"),
                         ("get", "/account"), ("get", "/api/me"), ("get", "/api/kb/candidates"),
                         ("post", "/api/analyze/upload"), ("post", "/logout")]:
        r = getattr(c, method)(path)
        assert r.status_code == 404, (path, r.status_code)


def test_info_and_projects_use_demo_data_only(app):
    c = visitor(app)
    info = c.get("/api/info").json()
    assert info["demo_only"] is True and info["llm"]["enabled"] is False
    assert info["user"]["is_admin"] is False and info["kb"]["admin"] is False
    assert [p["id"] for p in c.get("/api/projects").json()["items"]] == [DEMO_PROJECT]
    r = c.post("/api/analyze/project", json={"project": DEMO_PROJECT, "public": []})
    assert r.status_code == 200 and r.json()["graph"]["services"] == 4


def test_first_visit_sets_anonymous_cookie():
    app = create_app(DEMO_PROJECT, demo_only=True, secure_cookies=True)
    r = TestClient(app).get("/api/info")
    cookie = r.headers["set-cookie"]
    assert cookie.startswith(f"{COOKIE}=") and "HttpOnly" in cookie and "Secure" in cookie and "SameSite=Lax" in cookie



def test_cookie_secure_behind_https_proxy():
    """Cloud Run 은 TLS 를 앞단에서 끝내므로 앱은 http 로 받는다 → X-Forwarded-Proto 로 Secure 판단."""
    app = create_app(DEMO_PROJECT, demo_only=True)
    plain = TestClient(app).get("/api/info").headers["set-cookie"]
    proxied = TestClient(app).get("/api/info", headers={"X-Forwarded-Proto": "https"}).headers["set-cookie"]
    assert "Secure" not in plain        # 로컬 http 개발에서는 쿠키가 동작해야 한다
    assert "Secure" in proxied


def test_visitors_do_not_see_each_others_change_requests(app):
    a, b = visitor(app), visitor(app)
    made = a.post("/api/changes", json={"item_id": "1-5", "project": DEMO_PROJECT}).json()
    ids = [r["id"] for r in made["requests"]]
    assert ids
    assert {x["id"] for x in a.get("/api/changes").json()["items"]} >= set(ids)
    assert b.get("/api/changes").json()["items"] == []
    assert b.get(f"/api/changes/{ids[0]}").status_code == 404


def test_approval_in_demo_only_generates_commands(app):
    a = visitor(app)
    cr = a.post("/api/changes", json={"item_id": "1-5", "project": DEMO_PROJECT}).json()["requests"][0]
    detail = a.get(f"/api/changes/{cr['id']}").json()
    out = a.post(f"/api/changes/{cr['id']}/decision",
                 json={"decision": "approve", "impact_ack": True, "reason": "데모", "spec_hash": detail["spec_hash"]})
    assert out.status_code == 200, out.text
    assert out.json()["status"] in {"dry_run_done", "plan_only"}       # 명령만 생성 · 실제 실행 없음


def test_demo_only_refuses_login_or_live_execution():
    with pytest.raises(ValueError):
        create_app(DEMO_PROJECT, demo_only=True, executor=object())
