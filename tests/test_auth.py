"""Google 로그인 · 가입 동의 · 만 14세 미만 · 관리자 · 사용자별 분리 · 탈퇴(실제 파기) 검증.
Google 과 gcloud 는 가짜로 바꿔 끼운다 (네트워크 호출 없음)."""
from __future__ import annotations

import json
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi.testclient import TestClient

from guardian import context as ctx
from guardian.agents.permission_change.store import ERASED, ChangeStore, _row_hash
from guardian.tools.demo import DemoRunner
from guardian.web.accounts import AccountStore
from guardian.web.app import create_app
from guardian.web.auth import RECENT_AUTH_SECONDS, READ_ONLY_SCOPE, RUN_READ_SCOPE, SCOPES, AuthConfig, GoogleOAuth, SessionStore, TokenGcloud

SCOPE_OK = f"openid https://www.googleapis.com/auth/userinfo.email {READ_ONLY_SCOPE} {RUN_READ_SCOPE}"


class FakeOAuth(GoogleOAuth):
    def __init__(self):
        super().__init__("cid.apps.googleusercontent.com", "secret", "http://testserver/auth/callback")
        self.users: dict[str, dict] = {}
        self.revoked: list[str] = []
        self.last_nonce = None
        self.verifiers: list[str] = []

    def authorize_url(self, state, nonce, code_challenge):
        self.last_nonce = nonce
        return super().authorize_url(state, nonce, code_challenge)

    def exchange(self, code, verifier):
        self.verifiers.append(verifier)
        u = self.users[code]
        return {"access_token": f"tok-{code}", "expires_in": 3600, "scope": u.get("scope", SCOPE_OK), "id_token": code}

    def verify(self, id_token):
        u = self.users[id_token]
        return {"iss": "https://accounts.google.com", "aud": self.client_id, "sub": u["sub"], "email": u["email"],
                "email_verified": u.get("verified", True), "nonce": u.get("nonce", self.last_nonce)}

    def revoke(self, token):
        self.revoked.append(token)


class FakeGcloud:
    """사용자 토큰별 가짜 gcloud: 프로젝트 목록은 토큰마다 다르고, 나머지는 데모 응답."""

    def __init__(self, projects: dict[str, list[str]]):
        self.projects = projects
        self.calls: list[tuple[str, str, list[str]]] = []

    def runner_for(self, token):
        def for_project(project):
            demo = DemoRunner()

            def run(args):
                self.calls.append((token, project, list(args)))
                if args[:2] == ["projects", "list"]:
                    return [{"projectId": p, "name": p} for p in self.projects.get(token, [])]
                return demo(args)
            return run
        return for_project


USERS = {
    "alice": {"sub": "111", "email": "alice@example.com"},
    "bob": {"sub": "222", "email": "bob@example.com"},
    "admin": {"sub": "999", "email": "Admin@Example.com"},
    "kid": {"sub": "333", "email": "kid@example.com"},
}


@pytest.fixture()
def env():
    oauth = FakeOAuth()
    oauth.users.update(USERS)
    gcloud = FakeGcloud({"tok-alice": ["alice-proj-1"], "tok-bob": ["bob-proj-1"], "tok-admin": ["alice-proj-1"]})
    accounts = AccountStore(":memory:", secret=b"test-secret")
    cfg = AuthConfig(oauth=oauth, admins=AuthConfig.parse_admins("admin@example.com"), gcloud=gcloud)
    app = create_app("server-proj", runner_factory=lambda p: DemoRunner(), auth=cfg, accounts=accounts)
    return app, oauth, gcloud, accounts


def csrf(client) -> dict:
    return {"X-CSRF-Token": client.get("/api/csrf").json()["token"]}


def login(client, code, *, signup=True, age_14_plus=True, guardian=None):
    r = client.get("/auth/google", follow_redirects=False)
    assert r.status_code == 303
    state = parse_qs(urlparse(r.headers["location"]).query)["state"][0]
    r = client.get(f"/auth/callback?state={state}&code={code}", follow_redirects=False)
    if r.headers["location"] == "/signup" and signup:
        body = {"agree_privacy": True, "agree_terms": True, "agree_collect": True, "ack_ai": True, "age_14_plus": age_14_plus}
        if guardian:
            body["guardian"] = guardian
        s = client.post("/api/signup", json=body, headers=csrf(client))
        assert s.status_code == 200, s.text
        return s
    return r


# ---------------------------------------------------------------- 로그인 전
def test_everything_needs_login_except_public_pages(env):
    app, *_ = env
    c = TestClient(app)
    assert c.get("/", follow_redirects=False).headers["location"] == "/login"
    assert c.get("/admin", follow_redirects=False).headers["location"] == "/login"
    assert c.get("/api/projects").status_code == 401
    assert c.get("/api/kb/entries").status_code == 401
    assert c.get("/api/changes").status_code == 401
    for path in ("/login", "/privacy", "/terms", "/static/common.js"):
        assert c.get(path).status_code == 200, path
    assert "{{CPO_NAME}}" not in c.get("/privacy").text and "보호책임자" in c.get("/privacy").text


def test_authorize_url_uses_pkce_state_nonce_and_read_only_scope(env):
    app, oauth, *_ = env
    r = TestClient(app).get("/auth/google", follow_redirects=False)
    q = parse_qs(urlparse(r.headers["location"]).query)
    assert r.headers["location"].startswith("https://accounts.google.com/")
    assert q["code_challenge_method"] == ["S256"] and q["code_challenge"][0] and q["nonce"][0] and q["state"][0]
    scopes = set(q["scope"][0].split())
    assert scopes == set(SCOPES) and {"openid", "email", READ_ONLY_SCOPE, RUN_READ_SCOPE} <= scopes
    assert "profile" not in scopes                                            # 이름·사진 안 받음
    assert "https://www.googleapis.com/auth/cloud-platform" not in scopes     # 쓰기 가능한 범위는 요청하지 않음
    assert all(s in ("openid", "email") or s.endswith(("read-only", "readonly", "read_only")) for s in scopes)


# ---------------------------------------------------------------- 가입 · 동의
def test_signup_requires_every_consent_and_stores_no_email(env):
    app, oauth, gcloud, accounts = env
    c = TestClient(app)
    r = c.get("/auth/google", follow_redirects=False)
    state = parse_qs(urlparse(r.headers["location"]).query)["state"][0]
    r = c.get(f"/auth/callback?state={state}&code=alice", follow_redirects=False)
    assert r.headers["location"] == "/signup"
    assert c.get("/api/signup").json()["email"] == "alice@example.com"
    bad = c.post("/api/signup", json={"agree_privacy": True, "agree_terms": True, "agree_collect": False, "ack_ai": True,
                                      "age_14_plus": True}, headers=csrf(c))
    assert bad.status_code == 400
    assert accounts.counts()["active"] == 0               # 동의 전에는 아무것도 저장 안 함
    ok = c.post("/api/signup", json={"agree_privacy": True, "agree_terms": True, "agree_collect": True, "ack_ai": True,
                                     "age_14_plus": True}, headers=csrf(c))
    assert ok.status_code == 200 and ok.json()["next"] == "/"
    me = c.get("/api/me").json()
    assert me["login"] and me["email"] == "alice@example.com" and me["status"] == "active" and not me["is_admin"]
    dump = "\n".join(accounts._conn.iterdump())
    assert "alice@example.com" not in dump and "111" not in dump.replace(me["user_id"], "")   # 이메일·sub 원문 없음
    assert me["consents"]["privacy_version"] == "2026-12-01"


def test_cancel_signup_stores_nothing_and_revokes_token(env):
    app, oauth, gcloud, accounts = env
    c = TestClient(app)
    login(c, "bob", signup=False)
    assert c.post("/api/signup/cancel", headers=csrf(c)).status_code == 200
    assert oauth.revoked == ["tok-bob"] and accounts.counts()["active"] == 0
    assert c.get("/api/signup").status_code == 401


def test_returning_user_skips_signup(env):
    app, *_ = env
    c = TestClient(app)
    login(c, "alice")
    c2 = TestClient(app)
    r = login(c2, "alice")
    assert r.status_code == 303 and r.headers["location"] == "/"


# ---------------------------------------------------------------- 로그인 보안
def test_state_is_single_use_and_nonce_scope_email_are_checked(env):
    app, oauth, *_ = env
    c = TestClient(app)
    r = c.get("/auth/google", follow_redirects=False)
    state = parse_qs(urlparse(r.headers["location"]).query)["state"][0]
    c.get(f"/auth/callback?state={state}&code=alice", follow_redirects=False)
    again = c.get(f"/auth/callback?state={state}&code=alice", follow_redirects=False)
    assert again.headers["location"] == "/login?error=expired"           # 재사용 불가
    assert c.get("/auth/callback?state=forged&code=alice", follow_redirects=False).headers["location"] == "/login?error=expired"

    for code, user, reason in (("n", {"sub": "1", "email": "n@x.com", "nonce": "other"}, "failed"),
                               ("s", {"sub": "2", "email": "s@x.com", "scope": "openid email"}, "scope"),
                               ("r", {"sub": "4", "email": "r@x.com", "scope": f"openid email {READ_ONLY_SCOPE}"}, "scope"),
                               ("v", {"sub": "3", "email": "v@x.com", "verified": False}, "failed")):
        oauth.users[code] = user
        r = login(TestClient(app), code, signup=False)
        assert r.headers["location"] == f"/login?error={reason}", code
    assert TestClient(app).get("/auth/callback?error=access_denied&state=x", follow_redirects=False).headers["location"] == "/login?error=denied"


def test_session_cookie_flags_and_logout_revokes(env):
    app, oauth, *_ = env
    c = TestClient(app)
    r = login(c, "alice")
    cookie = r.headers["set-cookie"]
    assert "guardian_sid=" in cookie and "HttpOnly" in cookie and "SameSite=lax" in cookie
    assert c.post("/logout", follow_redirects=False).status_code == 403      # CSRF 없으면 거부
    assert c.post("/logout", headers=csrf(c)).status_code == 200
    assert "tok-alice" in oauth.revoked
    assert c.get("/api/me").status_code == 401


def test_session_expires_when_idle_or_token_expires():
    now = [1000.0]
    store = SessionStore(clock=lambda: now[0])
    s = store.create(user_id="u-1", email="a@x.com", is_admin=False, token="t", token_expires_at=1000 + 3500)
    now[0] += 29 * 60
    assert store.get(s.sid)
    now[0] += 31 * 60
    assert store.get(s.sid) is None                                          # 30분 미사용
    s2 = store.create(user_id="u-1", email="a@x.com", is_admin=False, token="t", token_expires_at=now[0] + 10)
    now[0] += 11
    assert store.get(s2.sid) is None                                         # Google 토큰 만료


# ---------------------------------------------------------------- 본인 권한 · 사용자별 분리
def test_projects_come_from_each_users_own_token(env):
    app, oauth, gcloud, _ = env
    a, b = TestClient(app), TestClient(app)
    login(a, "alice")
    login(b, "bob")
    assert [p["id"] for p in a.get("/api/projects").json()["items"]] == ["alice-proj-1"]
    assert [p["id"] for p in b.get("/api/projects").json()["items"]] == ["bob-proj-1"]
    assert a.get("/api/projects").json()["default"] == "alice-proj-1"
    assert {t for t, _, _ in gcloud.calls} == {"tok-alice", "tok-bob"}       # 서버 계정은 쓰지 않음
    # 남의 프로젝트는 분석할 수 없음
    assert a.post("/api/analyze/project", json={"project": "bob-proj-1"}).status_code == 400


def test_analysis_results_are_private_per_user(env):
    app, *_ = env
    a, b = TestClient(app), TestClient(app)
    login(a, "alice")
    login(b, "bob")
    aid = a.post("/api/analyze/demo", json={"analysis_id": "x"}).json()["analysis_id"]
    assert a.post("/api/analyze/rerun", json={"analysis_id": aid}).status_code == 200
    assert b.post("/api/analyze/rerun", json={"analysis_id": aid}).status_code == 404


def test_agent_tools_run_with_the_users_token(env):
    app, oauth, gcloud, _ = env
    a = TestClient(app)
    login(a, "alice")
    r = a.post("/api/agent/run", json={"request": "액세스 쪽만 점검해 줘", "project": "alice-proj-1"}, headers=csrf(a))
    assert r.status_code == 200 and '"type": "result"' in r.text
    used = {t for t, p, _ in gcloud.calls if p == "alice-proj-1"}
    assert used == {"tok-alice"}                                              # LangGraph 노드 안에서도 본인 토큰


def _submit_change(app, user_id: str, project: str = "alice-proj-1") -> dict:
    token = ctx.CURRENT.set(ctx.Principal(user_id, "x@x.com", runner_for=lambda p: DemoRunner()))
    try:
        return app.state.changes.submit({"change_type": "enable_data_access_logs", "target": {"service": "secretmanager.googleapis.com"},
                                         "from_item": "1-2", "source": "agent", "recommended_by": "visibility_agent",
                                         "label": "감사 로그"}, project, demo=True)
    finally:
        ctx.CURRENT.reset(token)


def test_change_requests_are_visible_only_to_their_owner(env):
    app, *_ = env
    a, b = TestClient(app), TestClient(app)
    login(a, "alice")
    login(b, "bob")
    alice_id = a.get("/api/me").json()["user_id"]
    cr = _submit_change(app, alice_id)
    assert cr["requester"] == alice_id
    assert [x["id"] for x in a.get("/api/changes").json()["items"]] == [cr["id"]]
    assert b.get("/api/changes").json()["items"] == []
    assert b.get(f"/api/changes/{cr['id']}").status_code == 404
    assert b.post(f"/api/changes/{cr['id']}/decision", json={"decision": "approve", "spec_hash": cr["spec_hash"] or "x",
                                                              "impact_ack": True}, headers=csrf(b)).status_code == 404
    assert b.get("/api/audit").status_code == 403                             # 전체 감사 기록은 관리자만


# ---------------------------------------------------------------- 관리자
def test_admin_pages_only_for_listed_emails(env):
    app, *_ = env
    user, admin = TestClient(app), TestClient(app)
    login(user, "alice")
    login(admin, "admin")                                                    # 대소문자 무시
    assert user.get("/admin").status_code == 403
    assert user.get("/api/kb/candidates").status_code == 403
    assert user.get("/api/admin/summary").status_code == 403
    assert user.get("/api/admin/llm-usage").status_code == 403              # AI 사용량도 관리자만
    assert admin.get("/api/me").json()["is_admin"]
    assert admin.get("/admin").status_code == 200
    # 로그인 모드의 관리자는 점검 화면 대신 관리자 화면으로 (사용자는 그대로 점검 화면)
    assert admin.get("/", follow_redirects=False).headers["location"] == "/admin"
    assert user.get("/", follow_redirects=False).headers["cache-control"] == "no-store"     # 예전 화면을 다시 쓰지 않게
    again = TestClient(app)
    assert login(again, "admin").headers["location"] == "/admin"            # 가입한 관리자가 다시 로그인하면 바로 관리자 화면
    assert again.get("/login", follow_redirects=False).headers["location"] == "/admin"
    assert "점검 화면</a>" not in admin.get("/admin").text
    assert user.get("/", follow_redirects=False).status_code == 200
    s = admin.get("/api/admin/summary").json()
    assert s["login"] and s["users"]["active"] == 2 and s["kb_entries"] > 50
    assert admin.get("/api/kb/candidates").status_code == 200
    assert admin.get("/api/admin/llm-usage").json()["days"] == 7
    assert admin.get("/api/kb/entries/check-1-2").json()["title"]


# ---------------------------------------------------------------- 만 14세 미만
def test_under_14_needs_guardian_and_admin_confirmation(env):
    app, oauth, gcloud, accounts = env
    kid = TestClient(app)
    r = kid.get("/auth/google", follow_redirects=False)
    state = parse_qs(urlparse(r.headers["location"]).query)["state"][0]
    kid.get(f"/auth/callback?state={state}&code=kid", follow_redirects=False)
    base = {"agree_privacy": True, "agree_terms": True, "agree_collect": True, "ack_ai": True, "age_14_plus": False}
    assert kid.post("/api/signup", json=base, headers=csrf(kid)).status_code == 400            # 법정대리인 없음
    r = kid.post("/api/signup", json=base | {"guardian": {"name": "보호자", "contact": "010-1234-5678", "agree": True}},
                 headers=csrf(kid))
    assert r.json() == {"ok": True, "next": "/account", "status": "pending_guardian"}
    assert kid.get("/api/projects").status_code == 403                       # 확인 전에는 이용 불가
    assert kid.get("/", follow_redirects=False).headers["location"] == "/account"
    assert kid.get("/api/me").json()["guardian"]["name"] == "보호자"

    admin = TestClient(app)
    login(admin, "admin")
    pending = admin.get("/api/admin/guardians").json()["items"]
    assert len(pending) == 1
    uid = pending[0]["user_id"]
    assert admin.post(f"/api/admin/guardians/{uid}/verify", json={}, headers=csrf(admin)).status_code == 422   # 확인 방법 필수
    assert admin.post(f"/api/admin/guardians/{uid}/verify", json={"method": "phone", "note": "어머니와 통화"},
                      headers=csrf(admin)).json() == {"ok": True}
    assert kid.get("/api/projects").status_code == 200
    log = app.state.changes.store.audit_log()
    assert any(e["action"] == "guardian_verified" and e["detail"]["user"] == uid for e in log)


def test_rejected_guardian_erases_the_signup(env):
    app, oauth, gcloud, accounts = env
    kid = TestClient(app)
    login(kid, "kid", age_14_plus=False, guardian={"name": "보호자", "contact": "parent@x.com", "agree": True})
    admin = TestClient(app)
    login(admin, "admin")
    uid = admin.get("/api/admin/guardians").json()["items"][0]["user_id"]
    assert admin.post(f"/api/admin/guardians/{uid}/reject", json={}, headers=csrf(admin)).status_code == 422   # 사유 필수
    r = admin.post(f"/api/admin/guardians/{uid}/reject", json={"reason": "연락이 닿지 않음"}, headers=csrf(admin)).json()
    assert r["erased"]["account"] == 1 and accounts.get(uid) is None
    assert "parent@x.com" not in "\n".join(accounts._conn.iterdump())
    assert kid.get("/api/me").status_code == 401                              # 세션도 끝


# ---------------------------------------------------------------- 탈퇴 = 실제 파기
def test_withdrawal_really_deletes_everything(env):
    app, oauth, gcloud, accounts = env
    a, b = TestClient(app), TestClient(app)
    login(a, "alice")
    login(b, "bob")
    alice = a.get("/api/me").json()["user_id"]
    bob = b.get("/api/me").json()["user_id"]

    cr = _submit_change(app, alice)
    _submit_change(app, bob, "bob-proj-1")
    a.post("/api/kb/candidates", json={"question": "Cloud Armor 요금제는 어떻게 골라?"}, headers=csrf(a))
    b.post("/api/kb/candidates", json={"question": "Cloud Armor 요금제는 어떻게 골라요?"}, headers=csrf(b))   # 합쳐짐
    a.post("/api/kb/candidates", json={"question": "VPC 서비스 제어 경계는 몇 개까지 만들어?"}, headers=csrf(a))
    assert a.post("/api/analyze/demo", json={"analysis_id": "x"}).status_code == 200
    assert a.get("/api/services?project=alice-proj-1").status_code == 200

    assert a.request("DELETE", "/api/me", json={"confirm": "아니"}, headers=csrf(a)).status_code == 400
    r = a.request("DELETE", "/api/me", json={"confirm": "탈퇴"}, headers=csrf(a))
    assert r.status_code == 200
    assert r.headers["clear-site-data"] == '"cookies", "storage", "cache"'
    e = r.json()["erased"]
    assert e["account"] == 1 and e["change_requests"] == 1 and e["candidates_deleted"] == 1 and e["candidates_stripped"] == 1
    assert e["checkpoint_threads"] == 1 and e["sessions"] == 1 and e["analyses"] >= 1 and e["services_cache"] >= 1

    # DB 에서 진짜로 사라졌는지 (숨김 플래그가 아니라)
    store: ChangeStore = app.state.changes.store
    assert accounts.get(alice) is None
    assert store._conn.execute("SELECT COUNT(*) FROM change_requests WHERE requester = ?", (alice,)).fetchone()[0] == 0
    assert store._conn.execute("SELECT COUNT(*) FROM approvals WHERE by = ?", (alice,)).fetchone()[0] == 0
    assert store._conn.execute("SELECT COUNT(*) FROM audit_log WHERE actor = ?", (alice,)).fetchone()[0] == 0
    assert not app.state.changes.graph.get_state(app.state.changes._cfg(cr["id"])).values      # 체크포인트 삭제
    qa_store = app.state.qa.store
    left = [c.to_dict() for c in qa_store.list()]
    assert all("VPC 서비스 제어" not in q for c in left for q in c["questions"])
    armor = [c for c in left if "Cloud Armor" in c["question"]]
    assert len(armor) == 1 and armor[0]["questions"] == ["Cloud Armor 요금제는 어떻게 골라요?"] and armor[0]["ask_count"] == 1
    assert qa_store._conn.execute("SELECT COUNT(*) FROM kb_candidate_events WHERE actor = ?", (alice,)).fetchone()[0] == 0

    # 감사 기록: 내용은 파기됐지만 체인은 검증됨, 밥의 기록은 그대로
    assert store.verify_chain()["ok"] and store.verify_chain()["erased"] >= 1
    assert len(store.list(requester=bob)) == 1                              # 다른 사람 기록은 그대로
    assert oauth.revoked[-1] == "tok-alice"
    assert a.get("/api/me").status_code == 401
    assert b.get("/api/me").status_code == 200


def test_secure_delete_is_on():
    store = ChangeStore(":memory:")
    assert store._conn.execute("PRAGMA secure_delete").fetchone()[0] == 1
    acc = AccountStore(":memory:", secret=b"s")
    assert acc._conn.execute("PRAGMA secure_delete").fetchone()[0] == 1


# ---------------------------------------------------------------- 감사 기록 해시 체인 (파기 지원)
def test_audit_chain_survives_erasure_but_detects_tampering():
    s = ChangeStore(":memory:")
    s.audit("u-a", "submitted", "CR-1", {"x": 1})
    s.audit("u-b", "submitted", "CR-2", {"x": 2})
    s.audit("u-a", "approved", "CR-1", {})
    out = s.erase_actor("u-a")
    assert out["audit_rows_erased"] == 2
    v = s.verify_chain()
    assert v["ok"] and v["erased"] == 2
    rows = s._conn.execute("SELECT actor, detail FROM audit_log WHERE erased_at IS NOT NULL").fetchall()
    assert all(r[0] == ERASED and r[1] is None for r in rows)
    # 파기 목록에 없는 행을 몰래 지우면 위·변조로 잡힌다
    s._conn.execute("UPDATE audit_log SET actor = ?, detail = NULL, erased_at = 'x' WHERE actor = 'u-b'", (ERASED,))
    assert not s.verify_chain()["ok"]


def test_old_v1_audit_rows_still_verify():
    s = ChangeStore(":memory:")
    h = _row_hash("0" * 64, "t", "admin", "submitted", "CR-1", "{}")
    s._conn.execute("INSERT INTO audit_log (at, actor, action, cr_id, detail, prev_hash, hash) VALUES (?,?,?,?,?,?,?)",
                    ("t", "admin", "submitted", "CR-1", "{}", "0" * 64, h))
    s.audit("admin", "approved", "CR-1", {})
    assert s.verify_chain()["ok"]


# ---------------------------------------------------------------- 본인 토큰 gcloud 실행
def test_token_gcloud_never_puts_token_in_args_and_deletes_the_file(tmp_path):
    seen = {}

    def fake_run(cmd, **kw):
        env = kw["env"]
        path = env["CLOUDSDK_AUTH_ACCESS_TOKEN_FILE"]
        seen.update(cmd=cmd, config=env["CLOUDSDK_CONFIG"], token=open(path, encoding="utf-8").read(), path=path)

        class R:
            returncode, stdout, stderr = 0, json.dumps([{"projectId": "p1"}]), ""
        return R()

    g = TokenGcloud(exe="gcloud", run=fake_run)
    assert g.runner_for("secret-token")("p1")(["projects", "list"]) == [{"projectId": "p1"}]
    assert "secret-token" not in " ".join(seen["cmd"]) and seen["token"] == "secret-token"
    assert seen["config"] == g.config_dir
    import os
    assert not os.path.exists(seen["path"])


def test_client_file_must_be_web_type_with_matching_redirect(tmp_path):
    from guardian.web.auth import AuthError
    f = tmp_path / "client.json"
    f.write_text(json.dumps({"installed": {"client_id": "x", "client_secret": "y"}}), encoding="utf-8")
    with pytest.raises(AuthError):
        GoogleOAuth.from_client_file(f, "http://127.0.0.1:8765/auth/callback")
    f.write_text(json.dumps({"web": {"client_id": "x", "client_secret": "y",
                                     "redirect_uris": ["http://127.0.0.1:8765/auth/callback"]}}), encoding="utf-8")
    assert GoogleOAuth.from_client_file(f, "http://127.0.0.1:8765/auth/callback").client_id == "x"
    with pytest.raises(AuthError, match="리디렉션"):
        GoogleOAuth.from_client_file(f, "http://localhost:9000/auth/callback")


def test_local_mode_has_no_login_and_keeps_old_behaviour():
    app = create_app("server-proj", runner_factory=lambda p: DemoRunner())
    c = TestClient(app)
    assert c.get("/").status_code == 200
    assert c.get("/api/me").json() == {"login": False, "local": True, "is_admin": True}
    assert c.get("/admin").status_code == 200
    assert c.get("/login").status_code == 404


# ---------------------------------------------------------------- 관리자 화면 보완 (검증 오류 · 결정자 · 감사 기록 · 연락처 가리기)
def test_guardian_contact_is_masked_and_reveal_is_audited(env):
    from guardian.web.auth_api import mask_contact, mask_name
    assert mask_contact("010-1234-5678") == "010-****-5678"
    assert mask_contact("parent@example.com") == "p*****@example.com"
    assert mask_name("홍길동") == "홍*동" and mask_name("김철") == "김*"
    app, *_ = env
    kid, admin, user = TestClient(app), TestClient(app), TestClient(app)
    login(kid, "kid", age_14_plus=False, guardian={"name": "홍길동", "contact": "010-1234-5678", "agree": True})
    login(admin, "admin")
    login(user, "alice")
    item = admin.get("/api/admin/guardians").json()["items"][0]
    assert item["guardian_name"] == "홍*동" and item["guardian_contact"] == "010-****-5678"
    uid = item["user_id"]
    assert user.post(f"/api/admin/guardians/{uid}/reveal", headers=csrf(user)).status_code == 403
    r = admin.post(f"/api/admin/guardians/{uid}/reveal", headers=csrf(admin)).json()
    assert r["guardian_contact"] == "010-1234-5678" and r["guardian_name"] == "홍길동"
    admin_id = admin.get("/api/me").json()["user_id"]
    log = app.state.changes.store.audit_log()
    assert any(e["action"] == "guardian_contact_viewed" and e["actor"] == admin_id and e["detail"]["user"] == uid for e in log)
    assert all("010-1234-5678" not in json.dumps(e["detail"], ensure_ascii=False) for e in log)   # 연락처 자체는 기록에 안 남김


def test_kb_decision_records_admin_automatically_and_returns_issues(env):
    app, *_ = env
    user, admin = TestClient(app), TestClient(app)
    login(user, "alice")
    login(admin, "admin")
    cid = user.post("/api/kb/candidates", json={"question": "Cloud Armor 요금제는 어떻게 골라?"}, headers=csrf(user)).json()["candidate_id"]
    # 보류는 사유 필수 (서버도 검사)
    r = admin.post(f"/api/kb/candidates/{cid}/decision", json={"decision": "hold"}, headers=csrf(admin))
    assert r.status_code == 400 and "사유" in r.json()["detail"]["message"]
    # 답변 없는 후보를 승인 → 검증 오류 목록(issues)을 돌려준다
    r = admin.post(f"/api/kb/candidates/{cid}/decision", json={"decision": "approve"}, headers=csrf(admin))
    assert r.status_code == 400 and isinstance(r.json()["detail"]["issues"], list)
    # 화면이 다른 이름을 보내도 결정자는 '관리자', 감사 기록에는 관리자 가명 번호
    r = admin.post(f"/api/kb/candidates/{cid}/decision", json={"decision": "reject", "actor": "아무개", "reason": "중복"},
                   headers=csrf(admin))
    assert r.status_code == 200 and r.json()["decided_by"] == "관리자"
    admin_id = admin.get("/api/me").json()["user_id"]
    assert any(e["action"] == "kb_decision" and e["actor"] == admin_id for e in app.state.changes.store.audit_log())


def test_admin_can_read_audit_log_with_chain_check(env):
    app, *_ = env
    admin = TestClient(app)
    login(admin, "admin")
    _submit_change(app, admin.get("/api/me").json()["user_id"])
    data = admin.get("/api/audit").json()
    assert data["verify"]["ok"] and data["verify"]["rows"] == len(data["items"]) >= 1


def test_candidate_preview_and_edit_fields(env):
    app, *_ = env
    user, admin = TestClient(app), TestClient(app)
    login(user, "alice")
    login(admin, "admin")
    cid = user.post("/api/kb/candidates", json={"question": "Cloud Armor 요금제는 어떻게 골라?"}, headers=csrf(user)).json()["candidate_id"]
    bad = admin.post(f"/api/kb/candidates/{cid}/preview", json={}, headers=csrf(admin)).json()
    assert not bad["ok"] and bad["errors"]                                    # 답변·출처 없음 → 검증 오류 (저장 안 함)
    edits = {"title": "Cloud Armor 요금제 고르기", "questions": ["Cloud Armor 요금제는 어떻게 골라?", "Cloud Armor Enterprise 가 필요해?"],
             "answer": "Cloud Armor 는 Standard 와 Enterprise 요금제가 있고, 보호할 리소스 수와 DDoS 대응 지원이 필요한지에 따라 고릅니다.",
             "risk_area": "misconfig", "tags": ["cloud-armor", "요금"],
             "sources": [{"title": "Cloud Armor 가격", "url": "https://cloud.google.com/armor/pricing"}]}
    good = admin.post(f"/api/kb/candidates/{cid}/preview", json={"edits": edits}, headers=csrf(admin)).json()
    assert good["ok"] and good["entry"]["questions"] == edits["questions"] and good["entry"]["risk_area"] == "misconfig"
    assert good["file"].startswith("entries/learned/") and "Cloud Armor 요금제 고르기" in good["markdown"]
    assert user.post(f"/api/kb/candidates/{cid}/preview", json={}, headers=csrf(user)).status_code == 403
    assert app.state.qa.store.get(cid).status == "pending"                    # 미리보기는 아무것도 바꾸지 않음


def test_kb_usage_counts_validate_and_review_pending(env):
    app, *_ = env
    admin = TestClient(app)
    login(admin, "admin")
    app.state.qa.store.record_hit("check-1-2")
    app.state.qa.store.record_hit("check-1-2")
    items = {e["id"]: e for e in admin.get("/api/kb/entries").json()["items"]}
    assert items["check-1-2"]["hits"] == 2 and items["check-1-2"]["questions"]
    # kb.yaml review_pending: 2026-12-02 보류 항목을 모두 고쳐 해제 → 지금은 '수정 보류' 표시가 없어야 함
    assert not any(e.get("review_note") for e in items.values())
    v = admin.get("/api/kb/validate").json()
    assert v["errors"] == 0 and v["entries"] > 50
    assert admin.get("/api/kb/entries/check-1-2").json()["file"].endswith("entries/checklist/check-1-2.md")
    s = admin.get("/api/admin/summary").json()["settings"]
    assert s["login"] and s["admins"] == 1 and "run.readonly" in s["scopes"] and s["policy_version"] and s["audit_ok"]
    assert "CPO_NAME" in s["legal_missing"]


def test_sensitive_admin_actions_need_recent_login(env):
    app, *_ = env
    kid, admin = TestClient(app), TestClient(app)
    login(kid, "kid", age_14_plus=False, guardian={"name": "홍길동", "contact": "010-1234-5678", "agree": True})
    login(admin, "admin")
    uid = admin.get("/api/admin/guardians").json()["items"][0]["user_id"]
    for s in app.state.auth.sessions._items.values():           # 관리자가 20분 전에 로그인한 것으로
        s.auth_at -= RECENT_AUTH_SECONDS + 5 * 60
    r = admin.post(f"/api/admin/guardians/{uid}/reveal", headers=csrf(admin))
    assert r.status_code == 401 and r.json()["detail"]["code"] == "reauth"
    assert admin.get("/api/admin/guardians").status_code == 200               # 보기만 하는 건 그대로 가능


def test_admin_handles_subject_requests_by_member_number(env):
    app, oauth, gcloud, accounts = env
    user, admin = TestClient(app), TestClient(app)
    login(user, "alice")
    login(admin, "admin")
    uid = user.get("/api/me").json()["user_id"]
    _submit_change(app, uid)
    assert user.get(f"/api/admin/users/{uid}").status_code == 403
    info = admin.get(f"/api/admin/users/{uid}").json()
    assert info["records"]["change_requests"] == 1 and "email" not in json.dumps(info).lower().replace("이메일", "")
    assert admin.request("DELETE", f"/api/admin/users/{uid}", json={"reason": "이메일로 삭제 요청", "confirm": "아니"},
                         headers=csrf(admin)).status_code == 400
    r = admin.request("DELETE", f"/api/admin/users/{uid}", json={"reason": "이메일로 삭제 요청", "confirm": "파기"}, headers=csrf(admin))
    assert r.status_code == 200 and r.json()["erased"]["account"] == 1 and accounts.get(uid) is None
    assert user.get("/api/me").status_code == 401
    acts = [e["action"] for e in app.state.changes.store.audit_log()]
    assert "user_record_viewed" in acts and "admin_erased_user" in acts and "admin_config" in acts


# ---------------------------------------------------------------- 실제 실행 승인: 승인자 역할 · 최근 로그인
def test_live_approval_requires_project_role_and_recent_login():
    from guardian.agents.permission_change.identity import GcloudExecutor

    class RoleGcloud(FakeGcloud):
        def runner_for(self, token):
            base = super().runner_for(token)

            def for_project(project):
                inner = base(project)

                def run(args):
                    if args[:2] == ["projects", "get-iam-policy"]:
                        who = "alice" if token == "tok-alice" else "bob"
                        role = "roles/owner" if who == "alice" else "roles/viewer"
                        return {"bindings": [{"role": role, "members": [f"user:{who}@example.com"]}]}
                    return inner(args)
                return run
            return for_project

    oauth = FakeOAuth()
    oauth.users.update(USERS)
    gcloud = RoleGcloud({"tok-alice": ["alice-proj-1"], "tok-bob": ["bob-proj-1"]})
    calls = []

    class R:
        returncode, stdout, stderr = 0, "", ""
    executor = GcloudExecutor({"alice-proj-1", "bob-proj-1"}, exe="gcloud", run=lambda cmd, **kw: (calls.append(cmd), R)[1])
    cfg = AuthConfig(oauth=oauth, admins=frozenset(), gcloud=gcloud)
    app = create_app("server-proj", runner_factory=lambda p: DemoRunner(), auth=cfg,
                     accounts=AccountStore(":memory:", secret=b"s"), executor=executor)

    def submit_as(client, project):
        uid = client.get("/api/me").json()["user_id"]
        pr = next(s for s in app.state.auth.sessions._items.values() if s.user_id == uid)
        token = ctx.CURRENT.set(ctx.Principal(uid, pr.email, runner_for=gcloud.runner_for(pr.token)))
        try:
            return app.state.changes.submit({"change_type": "enable_firewall_logging", "target": {"rule": "default-allow-ssh"},
                                             "from_item": "1-5", "source": "user", "reason": "로깅"}, project, demo=False)
        finally:
            ctx.CURRENT.reset(token)

    a, b = TestClient(app), TestClient(app)
    login(a, "alice")
    login(b, "bob")
    cr_b = submit_as(b, "bob-proj-1")
    assert cr_b["will_execute"] is True
    body = {"decision": "approve", "spec_hash": cr_b["spec_hash"], "impact_ack": True}
    r = b.post(f"/api/changes/{cr_b['id']}/decision", json=body, headers=csrf(b))
    assert r.status_code == 403 and "역할" in r.json()["detail"]                 # 뷰어는 실제 실행 승인 불가
    assert not calls

    cr_a = submit_as(a, "alice-proj-1")
    for s in app.state.auth.sessions._items.values():                            # 20분 전에 로그인한 것으로
        s.auth_at -= RECENT_AUTH_SECONDS + 5 * 60
    r = a.post(f"/api/changes/{cr_a['id']}/decision", json={"decision": "approve", "spec_hash": cr_a["spec_hash"],
                                                             "impact_ack": True}, headers=csrf(a))
    assert r.status_code == 401 and r.json()["detail"]["code"] == "reauth"
    for s in app.state.auth.sessions._items.values():
        s.auth_at += RECENT_AUTH_SECONDS + 5 * 60
    r = a.post(f"/api/changes/{cr_a['id']}/decision", json={"decision": "approve", "spec_hash": cr_a["spec_hash"],
                                                             "impact_ack": True}, headers=csrf(a))
    assert r.status_code == 200 and r.json()["execution"]["mode"] == "live" and calls     # 소유자는 실행됨
    assert "--impersonate-service-account=guardian-executor@alice-proj-1.iam.gserviceaccount.com" in calls[0]
    assert any(e["action"] == "live_approval_check" for e in app.state.changes.store.audit_log())


def test_change_requests_made_through_the_agent_belong_to_the_user(env):
    app, *_ = env
    a = TestClient(app)
    login(a, "alice")
    uid = a.get("/api/me").json()["user_id"]
    r = a.post("/api/agent/run", json={"request": "1-5 고쳐 줘", "project": "alice-proj-1"}, headers=csrf(a))
    assert r.status_code == 200
    items = a.get("/api/changes?group=pending").json()["items"]
    assert items and all(app.state.changes.store.get(i["id"])["requester"] == uid for i in items)
    assert a.get(f"/api/changes/{items[0]['id']}").status_code == 200


def test_session_cookie_name_is_per_port():
    """같은 호스트(127.0.0.1)에 guardian 을 두 포트로 띄워도 로그인 쿠키가 서로 덮어쓰지 않는다 (쿠키는 포트를 구분하지 않음)."""
    from guardian.web.auth_api import AuthService
    names = set()
    for port in (8765, 8799):
        oauth = GoogleOAuth("cid", "secret", f"http://127.0.0.1:{port}/auth/callback")
        svc = AuthService(AuthConfig(oauth=oauth, admins=frozenset()), AccountStore(":memory:", secret=b"s"))
        names.add((svc.sid_cookie, svc.signup_cookie))
    assert names == {("guardian_sid_8765", "guardian_signup_8765"), ("guardian_sid_8799", "guardian_signup_8799")}


def test_qa_change_context_is_only_my_own_request(env, monkeypatch):
    app, *_ = env
    a, b = TestClient(app), TestClient(app)
    login(a, "alice")
    login(b, "bob")
    alice = a.get("/api/me").json()["user_id"]
    cr = _submit_change(app, alice, "alice-proj-1")

    seen: list[dict | None] = []
    orig_ask = app.state.qa.ask

    def spy_ask(question, context=None):
        seen.append(context)
        return orig_ask(question, context)

    monkeypatch.setattr(app.state.qa, "ask", spy_ask)

    assert b.post("/api/qa/ask", json={"question": "이 변경을 하면 뭐가 달라져?", "change_id": cr["id"]}, headers=csrf(b)).status_code == 200
    assert seen[-1] is None

    assert a.post("/api/qa/ask", json={"question": "이 변경을 하면 뭐가 달라져?", "change_id": cr["id"]}, headers=csrf(a)).status_code == 200
    assert seen[-1] is not None and seen[-1]["change_id"] == cr["id"]


def test_agent_run_and_qa_ask_require_csrf(env):
    app, *_ = env
    a = TestClient(app)
    login(a, "alice")
    assert a.post("/api/agent/run", json={"request": "안녕", "demo": True}).status_code == 403
    assert a.post("/api/qa/ask", json={"question": "TLS가 뭐야?"}).status_code == 403
