"""로그인 · 가입 동의 · 내 정보 · 탈퇴 · 관리자 API, 그리고 모든 요청 앞의 접근 검사(미들웨어).

  GET  /login                  로그인 화면           GET  /auth/google · /auth/callback   Google 로그인
  GET  /signup                 동의 화면 (처음 한 번) POST /api/signup · /api/signup/cancel
  GET  /account                내 정보 · 탈퇴        GET /api/me · DELETE /api/me (탈퇴 = 실제 파기)
  POST /logout                 로그아웃 (토큰 철회)
  GET  /admin                  관리자 화면           /api/admin/*  (관리자 이메일만)
  GET  /privacy · /terms       개인정보 처리방침 · 이용약관 (로그인 없이 열람)

로그인 기능을 켜지 않은 로컬 모드에서는 /privacy · /terms · /admin · /account 만 있고 미들웨어는 통과시킨다.
"""
from __future__ import annotations

import secrets
import time
from pathlib import Path
from typing import Callable

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from pydantic import BaseModel, Field

from .. import context as ctx
from .. import llm_usage
from .accounts import POLICY_VERSION, AccountStore
from urllib.parse import urlparse

from .auth import (RECENT_AUTH_SECONDS, REQUIRED_SCOPES, SESSION_COOKIE, SIGNUP_COOKIE, AuthConfig, AuthError, Pending, SessionStore,
                   pkce_pair, render_legal)
from .kb_api import check_csrf

STATIC = Path(__file__).parent / "static"
PUBLIC_PREFIXES = ("/static/",)
PUBLIC_PATHS = {"/login", "/auth/google", "/auth/callback", "/signup", "/api/signup", "/api/signup/cancel",
                "/privacy", "/terms", "/api/csrf", "/favicon.ico"}
PENDING_ALLOWED = {"/account", "/api/me", "/logout"}     # 법정대리인 확인 전에도 쓸 수 있는 곳
SAFE_NEXT = ("/", "/admin", "/account")


class GuardianIn(BaseModel):
    name: str = Field(default="", max_length=40)
    contact: str = Field(default="", max_length=100)
    agree: bool = False


class SignupIn(BaseModel):
    agree_privacy: bool = False
    agree_terms: bool = False
    agree_collect: bool = False
    ack_ai: bool = False
    age_14_plus: bool | None = None
    guardian: GuardianIn | None = None


class DeleteIn(BaseModel):
    confirm: str = Field(max_length=10)


VERIFY_METHODS = {"phone": "전화", "email": "이메일", "in_person": "대면", "document": "서면(동의서)", "other": "기타"}


class GuardianVerifyIn(BaseModel):
    method: str = Field(pattern=r"^(phone|email|in_person|document|other)$")
    note: str = Field(default="", max_length=200)


class ReasonIn(BaseModel):
    reason: str = Field(min_length=2, max_length=300)


class AdminEraseIn(BaseModel):
    reason: str = Field(min_length=2, max_length=300)
    confirm: str = Field(max_length=10)


def _days_since(iso: str | None) -> int | None:
    if not iso:
        return None
    from datetime import datetime, timezone
    try:
        return max(0, (datetime.now(timezone.utc) - datetime.fromisoformat(iso)).days)
    except ValueError:
        return None


def mask_name(name: str | None) -> str:
    """홍길동 → 홍*동, 김철 → 김*"""
    n = (name or "").strip()
    if len(n) <= 1:
        return "*" if n else "-"
    if len(n) == 2:
        return n[0] + "*"
    return n[0] + "*" * (len(n) - 2) + n[-1]


def mask_contact(contact: str | None) -> str:
    """010-1234-5678 → 010-****-5678, parent@example.com → p*****@example.com"""
    c = (contact or "").strip()
    if not c:
        return "-"
    if "@" in c:
        local, _, domain = c.partition("@")
        return (local[:1] + "*" * max(len(local) - 1, 3)) + "@" + domain
    digits = [i for i, ch in enumerate(c) if ch.isdigit()]
    keep = set(digits[:3] + digits[-4:]) if len(digits) > 7 else set(digits[-2:])
    return "".join(ch if (not ch.isdigit() or i in keep) else "*" for i, ch in enumerate(c))


class AuthMiddleware:
    """순수 ASGI 미들웨어: 세션 확인 → 로그인 사용자(Principal)를 contextvar 에 → 끝나면 되돌림."""

    def __init__(self, app, *, auth: "AuthService | None"):
        self.app, self.auth = app, auth

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or self.auth is None:
            return await self.app(scope, receive, send)
        request = Request(scope)
        path = request.url.path
        session = self.auth.sessions.get(request.cookies.get(self.auth.sid_cookie))
        public = path in PUBLIC_PATHS or path.startswith(PUBLIC_PREFIXES)
        if session is None and not public:
            resp = (JSONResponse({"detail": "로그인이 필요해요."}, status_code=401) if path.startswith("/api/")
                    else RedirectResponse("/login", status_code=303))
            return await resp(scope, receive, send)
        if session and session.status != "active" and not public and path not in PENDING_ALLOWED:
            resp = (JSONResponse({"detail": "법정대리인 동의 확인 후 이용할 수 있어요."}, status_code=403)
                    if path.startswith("/api/") else RedirectResponse("/account", status_code=303))
            return await resp(scope, receive, send)
        principal = None
        if session:
            gc = self.auth.cfg.gcloud
            principal = ctx.Principal(session.user_id, session.email, session.is_admin,
                                      runner_for=gc.runner_for(session.token) if gc else None, auth_at=session.auth_at)
        token = ctx.CURRENT.set(principal)
        try:
            await self.app(scope, receive, send)
        finally:
            ctx.CURRENT.reset(token)


class AuthService:
    def __init__(self, cfg: AuthConfig, accounts: AccountStore):
        self.cfg, self.accounts = cfg, accounts
        self.sessions = SessionStore()
        self.logins = Pending()
        self.signups = Pending()
        # 쿠키는 포트를 구분하지 않아서, 같은 호스트에 guardian 을 두 개(예: 8765·8799) 띄우면 서로의 로그인 쿠키를 덮어쓴다.
        # 그래서 쿠키 이름에 포트를 붙여 서버마다 따로 둔다.
        port = urlparse(cfg.oauth.redirect_uri).port
        self.sid_cookie = f"{SESSION_COOKIE}_{port}" if port else SESSION_COOKIE
        self.signup_cookie = f"{SIGNUP_COOKIE}_{port}" if port else SIGNUP_COOKIE

    def is_admin_email(self, email: str) -> bool:
        return email.lower() in self.cfg.admins

    def set_session_cookie(self, resp, sid: str) -> None:
        resp.set_cookie(self.sid_cookie, sid, httponly=True, samesite="lax", secure=self.cfg.secure_cookies, path="/")

    def start_session(self, resp, user: dict, email: str, token: str, expires_at: float):
        s = self.sessions.create(user_id=user["user_id"], email=email, is_admin=self.is_admin_email(email),
                                 token=token, token_expires_at=expires_at, status=user["status"])
        self.set_session_cookie(resp, s.sid)
        self.accounts.touch(user["user_id"])
        return s


def _page(name: str) -> HTMLResponse:
    return HTMLResponse((STATIC / name).read_text(encoding="utf-8"), headers={"Cache-Control": "no-store"})


def register(app: FastAPI, *, auth: AuthService | None, accounts: AccountStore | None,
             erase_user: Callable[[str], dict], local_admin: bool, extra_summary: Callable[[], dict]) -> None:
    def _audit(action: str, detail: dict) -> None:
        """관리자의 개인정보 처리 행위(법정대리인 확인 등)를 감사 기록에 가명 번호로 남긴다."""
        fn = getattr(app.state, "audit", None)
        if fn:
            fn(ctx.actor("admin"), action, detail)

    def require_recent_auth() -> None:
        """파기·연락처 열람·지식 승인 같은 관리자 작업은 Google 로그인 후 30분 이내에만 (세션 탈취 피해 줄이기)."""
        p = ctx.current()
        if auth is None or p is None:
            return
        if auth.sessions.clock() - p.auth_at > RECENT_AUTH_SECONDS:
            raise HTTPException(401, {"message": "보안을 위해 다시 로그인해 주세요 (중요한 관리자 작업은 로그인 후 30분 안에만 할 수 있어요).",
                                      "code": "reauth"})

    app.state.require_recent_auth = require_recent_auth

    def require_admin() -> None:
        p = ctx.current()
        if auth is None:
            if not local_admin:
                raise HTTPException(403, "관리자만 볼 수 있어요.")
            return
        if not p or not p.is_admin:
            raise HTTPException(403, "관리자만 볼 수 있어요.")

    # ------------------------------------------------------------ 공개 문서
    @app.get("/privacy", response_class=HTMLResponse)
    def privacy() -> HTMLResponse:
        return HTMLResponse(render_legal(STATIC / "privacy.html"))

    @app.get("/terms", response_class=HTMLResponse)
    def terms() -> HTMLResponse:
        return HTMLResponse(render_legal(STATIC / "terms.html"))

    # ------------------------------------------------------------ 관리자 화면
    @app.get("/admin", response_class=HTMLResponse)
    def admin_page() -> HTMLResponse:
        try:
            require_admin()
        except HTTPException:
            return HTMLResponse("<!doctype html><meta charset=utf-8><title>권한 없음</title>"
                                "<p>관리자만 볼 수 있는 화면이에요. <a href='/'>돌아가기</a></p>", status_code=403)
        if auth is None:                 # 로컬 모드: 같은 사람이 점검도 하므로 점검 화면 링크를 둔다
            return _page("admin.html")
        html = (STATIC / "admin.html").read_text(encoding="utf-8")
        html = html.replace('<a href="/">점검 화면</a>', "").replace('class="brand" href="/"', 'class="brand" href="/admin"')
        return HTMLResponse(html, headers={"Cache-Control": "no-store"})

    @app.get("/api/admin/summary")
    def admin_summary() -> dict:
        require_admin()
        return {"users": accounts.counts() if accounts else None, "login": auth is not None, **extra_summary()}

    @app.get("/api/admin/llm-usage")
    def admin_llm_usage(days: int = 7) -> dict:
        """LLM 호출 기록 요약: 용도별 호출 수 · 실패 · 토큰 · 응답 시간(p50/p95) · 추정 비용. 내용·사용자는 남기지 않음."""
        require_admin()
        days = max(1, min(int(days), llm_usage.RETENTION_DAYS))
        return {"days": days, **llm_usage.USAGE.summary(since=time.time() - days * 86400),
                "pricing": llm_usage.PRICING_NOTE}

    @app.get("/api/admin/guardians")
    def admin_guardians() -> dict:
        """목록에는 가린 값만. 원래 값은 /reveal 로 한 건씩 (열람 기록이 남음)."""
        require_admin()
        items = accounts.pending_guardians() if accounts else []
        return {"methods": VERIFY_METHODS,
                "items": [g | {"guardian_name": mask_name(g.get("guardian_name")),
                               "guardian_contact": mask_contact(g.get("guardian_contact")),
                               "days_waiting": _days_since(g.get("guardian_consent_at") or g.get("created_at"))} for g in items]}

    @app.post("/api/admin/guardians/{user_id}/reveal")
    def admin_reveal_guardian(user_id: str, request: Request) -> dict:
        """법정대리인 연락을 위해 원래 이름·연락처를 본다. 누가 언제 봤는지 감사 기록에 남긴다."""
        check_csrf(request)
        require_admin()
        require_recent_auth()
        g = next((x for x in (accounts.pending_guardians() if accounts else []) if x["user_id"] == user_id), None)
        if not g:
            raise HTTPException(404, "확인 대기 중인 가입이 없어요.")
        _audit("guardian_contact_viewed", {"user": user_id})
        return {"user_id": user_id, "guardian_name": g["guardian_name"], "guardian_contact": g["guardian_contact"]}

    @app.post("/api/admin/guardians/{user_id}/verify")
    def admin_verify_guardian(user_id: str, body: GuardianVerifyIn, request: Request) -> dict:
        """법정대리인에게 직접 확인한 방법을 증빙으로 남기고 이용을 허용한다."""
        check_csrf(request)
        require_admin()
        require_recent_auth()
        if not accounts or not accounts.verify_guardian(user_id, body.method, body.note.strip()):
            raise HTTPException(404, "확인 대기 중인 가입이 없어요.")
        if auth:
            auth.sessions.set_status(user_id, "active")
        _audit("guardian_verified", {"user": user_id, "method": body.method})     # 메모(개인정보 가능)는 기록에 넣지 않음
        return {"ok": True}

    @app.post("/api/admin/guardians/{user_id}/reject")
    def admin_reject_guardian(user_id: str, body: ReasonIn, request: Request) -> dict:
        """법정대리인 동의를 확인하지 못함 → 가입 정보 전부 파기 (사유 필수)."""
        check_csrf(request)
        require_admin()
        require_recent_auth()
        if not accounts or not any(g["user_id"] == user_id for g in accounts.pending_guardians()):
            raise HTTPException(404, "확인 대기 중인 가입이 없어요.")
        _audit("guardian_rejected", {"user": user_id, "reason": body.reason.strip()})
        return {"ok": True, "erased": erase_user(user_id)}

    # ------------------------------------------------------------ 정보주체 요청 (보호책임자 업무: 열람·삭제)
    @app.get("/api/admin/users/{user_id}")
    def admin_user(user_id: str) -> dict:
        """회원 번호로 저장된 정보와 기록 건수를 본다 (본인이 화면을 쓸 수 없을 때의 열람 요청 처리)."""
        require_admin()
        u = accounts.get(user_id) if accounts else None
        if not u:
            raise HTTPException(404, "그 회원 번호로 가입된 정보가 없어요.")
        _audit("user_record_viewed", {"user": user_id})
        changes = getattr(app.state, "changes", None)
        return {"user_id": u["user_id"], "status": u["status"], "age_group": u["age_group"],
                "created_at": u["created_at"], "last_login_at": u["last_login_at"],
                "consents": {k: u.get(k) for k in ("privacy_version", "privacy_at", "terms_version", "terms_at",
                                                    "collect_version", "collect_at", "ai_notice_at")},
                "guardian": {"name": mask_name(u.get("guardian_name")), "contact": mask_contact(u.get("guardian_contact")),
                             "verified_at": u.get("guardian_verified_at"),
                             "method": VERIFY_METHODS.get(u.get("guardian_verify_method") or "")}
                if u["age_group"] == "under_14" else None,
                "records": {"change_requests": len(changes.store.list(requester=user_id)) if changes else 0},
                "not_stored": "이메일 · 이름 · 사진 · IP"}

    @app.delete("/api/admin/users/{user_id}")
    def admin_erase_user(user_id: str, body: AdminEraseIn, request: Request) -> dict:
        """정보주체의 삭제 요청 처리 — 탈퇴와 같은 파기. 사유와 확인 문구 필수."""
        check_csrf(request)
        require_admin()
        require_recent_auth()
        if body.confirm != "파기":
            raise HTTPException(400, "확인 문구로 '파기'를 입력해 주세요.")
        if not accounts or not accounts.get(user_id):
            raise HTTPException(404, "그 회원 번호로 가입된 정보가 없어요.")
        _audit("admin_erased_user", {"user": user_id, "reason": body.reason.strip()})
        return {"ok": True, "erased": erase_user(user_id)}

    # ------------------------------------------------------------ 내 정보 · 탈퇴
    @app.get("/account", response_class=HTMLResponse)
    def account_page() -> HTMLResponse:
        return _page("account.html")

    @app.get("/api/me")
    def me() -> dict:
        p = ctx.current()
        if auth is None or p is None:
            return {"login": False, "local": True, "is_admin": local_admin}
        user = accounts.get(p.user_id) or {}
        consents = {k: user.get(k) for k in ("privacy_version", "privacy_at", "terms_version", "terms_at",
                                             "collect_version", "collect_at", "ai_notice_at")}
        return {"login": True, "user_id": p.user_id, "email": p.email, "is_admin": p.is_admin,
                "status": user.get("status"), "age_group": user.get("age_group"), "created_at": user.get("created_at"),
                "consents": consents, "guardian": {"name": user.get("guardian_name"), "contact": user.get("guardian_contact"),
                                                    "consent_at": user.get("guardian_consent_at"),
                                                    "verified_at": user.get("guardian_verified_at")}
                if user.get("age_group") == "under_14" else None}

    @app.delete("/api/me")
    def delete_me(body: DeleteIn, request: Request):
        check_csrf(request)
        p = ctx.current()
        if auth is None or p is None:
            raise HTTPException(400, "로그인 기능이 꺼진 로컬 모드에는 회원 정보가 없어요.")
        if body.confirm != "탈퇴":
            raise HTTPException(400, "확인 문구로 '탈퇴'를 입력해 주세요.")
        report = erase_user(p.user_id)
        resp = JSONResponse({"ok": True, "erased": report})
        resp.delete_cookie(auth.sid_cookie, path="/")
        resp.headers["Clear-Site-Data"] = '"cookies", "storage", "cache"'   # 브라우저 저장소(공개 지정 등)까지 지움
        return resp

    if auth is None:
        return

    # ------------------------------------------------------------ 로그인
    @app.get("/login", response_class=HTMLResponse)
    def login_page(request: Request):
        s = auth.sessions.get(request.cookies.get(auth.sid_cookie))
        if s:
            return RedirectResponse("/admin" if s.is_admin else "/", status_code=303)
        return _page("login.html")

    @app.get("/auth/google")
    def auth_google(next: str = "/"):  # noqa: A002 — 쿼리 이름
        verifier, challenge = pkce_pair()
        nonce = secrets.token_urlsafe(24)
        state = auth.logins.put({"verifier": verifier, "nonce": nonce, "next": next if next in SAFE_NEXT else "/"})
        return RedirectResponse(auth.cfg.oauth.authorize_url(state, nonce, challenge), status_code=303)

    @app.get("/auth/callback")
    def auth_callback(request: Request, state: str = "", code: str = "", error: str = ""):
        pending = auth.logins.pop(state)          # 한 번만 쓸 수 있음 (재전송 공격 방지)
        if error or not pending or not code:
            return RedirectResponse("/login?error=" + ("denied" if error else "expired"), status_code=303)
        try:
            tokens = auth.cfg.oauth.exchange(code, pending["verifier"])
            claims = auth.cfg.oauth.verify(tokens.get("id_token", ""))
            if claims.get("nonce") != pending["nonce"]:
                raise AuthError("nonce 불일치")
            if not claims.get("email_verified"):
                raise AuthError("이메일 확인이 안 된 Google 계정")
            granted = set((tokens.get("scope") or "").split())
            if not all(s in granted for s in REQUIRED_SCOPES):     # 읽기 권한을 빼고 동의하면 점검할 수 없음
                raise AuthError("scope")
        except AuthError as e:
            reason = "scope" if str(e) == "scope" else "failed"
            return RedirectResponse(f"/login?error={reason}", status_code=303)
        token, expires_at = tokens["access_token"], time.time() + int(tokens.get("expires_in", 3600)) - 60
        email, sub = claims["email"], claims["sub"]
        user = auth.accounts.find(sub)
        if user is None or user["privacy_version"] != POLICY_VERSION:
            ticket = auth.signups.put({"sub": sub, "email": email, "token": token, "expires_at": expires_at,
                                       "user_id": user["user_id"] if user else None, "next": pending["next"]})
            resp = RedirectResponse("/signup", status_code=303)
            resp.set_cookie(auth.signup_cookie, ticket, httponly=True, samesite="lax", secure=auth.cfg.secure_cookies,
                            path="/", max_age=600)
            return resp
        nxt = pending["next"] if user["status"] == "active" else "/account"
        if nxt == "/" and auth.is_admin_email(email):
            nxt = "/admin"                       # 관리자는 로그인하자마자 관리자 화면으로
        resp = RedirectResponse(nxt, status_code=303, headers={"Cache-Control": "no-store"})
        auth.start_session(resp, user, email, token, expires_at)
        return resp

    @app.get("/signup", response_class=HTMLResponse)
    def signup_page(request: Request):
        if not auth.signups.peek(request.cookies.get(auth.signup_cookie)):
            return RedirectResponse("/login?error=expired", status_code=303)
        return _page("signup.html")

    @app.get("/api/signup")
    def signup_info(request: Request) -> dict:
        t = auth.signups.peek(request.cookies.get(auth.signup_cookie))
        if not t:
            raise HTTPException(401, "가입 시간이 지났어요. 다시 로그인해 주세요.")
        return {"email": t["email"], "reconsent": bool(t["user_id"]), "policy_version": POLICY_VERSION}

    @app.post("/api/signup")
    def signup(body: SignupIn, request: Request):
        check_csrf(request)
        ticket_id = request.cookies.get(auth.signup_cookie)
        t = auth.signups.peek(ticket_id)
        if not t:
            raise HTTPException(401, "가입 시간이 지났어요. 다시 로그인해 주세요.")
        if not (body.agree_privacy and body.agree_terms and body.agree_collect and body.ack_ai):
            raise HTTPException(400, "필수 항목에 모두 동의해야 가입할 수 있어요.")
        if t["user_id"]:                             # 처리방침이 바뀌어 다시 동의
            auth.accounts.reconsent(t["user_id"])
            user = auth.accounts.get(t["user_id"])
        else:
            if body.age_14_plus is None:
                raise HTTPException(400, "만 14세 이상인지 선택해 주세요.")
            guardian = None
            if not body.age_14_plus:
                g = body.guardian
                if not g or not g.agree or len(g.name.strip()) < 2 or len(g.contact.strip()) < 5:
                    raise HTTPException(400, "만 14세 미만은 법정대리인 이름·연락처와 법정대리인 동의가 필요해요.")
                guardian = {"name": g.name.strip(), "contact": g.contact.strip()}
            user = auth.accounts.create(t["sub"], under_14=not body.age_14_plus, guardian=guardian)
        auth.signups.pop(ticket_id)
        nxt = t["next"] if user["status"] == "active" else "/account"
        if nxt == "/" and auth.is_admin_email(t["email"]):
            nxt = "/admin"                       # 가입(동의)을 마친 관리자도 바로 관리자 화면으로
        resp = JSONResponse({"ok": True, "next": nxt, "status": user["status"]})
        resp.delete_cookie(auth.signup_cookie, path="/")
        auth.start_session(resp, user, t["email"], t["token"], t["expires_at"])
        return resp

    @app.post("/api/signup/cancel")
    def signup_cancel(request: Request):
        """동의하지 않음 → 아무것도 저장하지 않고 Google 토큰도 철회."""
        check_csrf(request)
        t = auth.signups.pop(request.cookies.get(auth.signup_cookie))
        if t:
            auth.cfg.oauth.revoke(t["token"])
        resp = JSONResponse({"ok": True})
        resp.delete_cookie(auth.signup_cookie, path="/")
        return resp

    @app.post("/logout")
    def logout(request: Request):
        check_csrf(request)
        s = auth.sessions.delete(request.cookies.get(auth.sid_cookie, ""))
        if s:
            auth.cfg.oauth.revoke(s.token)
        resp = JSONResponse({"ok": True})
        resp.delete_cookie(auth.sid_cookie, path="/")
        return resp
