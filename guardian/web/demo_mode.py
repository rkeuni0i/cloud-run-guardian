"""공개 데모 모드 (`python -m guardian web --demo-only`) — 인터넷에 열어 두는 읽기 전용 체험판.

하는 것
- 방문자마다 익명 ID 를 쿠키로 붙여, 분석 결과·변경 요청·대화가 방문자끼리 섞이지 않게 한다
  (로그인 모드의 사용자별 분리를 그대로 쓴다. 이메일·이름은 받지 않는다).
- 모든 조회는 데모 데이터(DemoRunner)로만 한다. 서버에 클라우드 자격 증명이 없어도 된다.

하지 않는 것
- 로그인·가입·관리자·지식 후보·설정 폴더 업로드 경로는 열지 않는다 (404).
- LLM·웹 검색·실제 실행은 켜지 않는다 (__main__ 에서 끈 채로 만든다).
"""
from __future__ import annotations

import hashlib
import secrets

from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from .. import context as ctx
from ..tools.demo import DemoRunner

COOKIE = "guardian_demo"
COOKIE_MAX_AGE = 6 * 3600
# 공개 데모에서 닫는 경로: 계정·관리자·지식베이스 쓰기·파일 업로드
BLOCKED_PREFIXES = ("/admin", "/api/admin", "/api/kb/candidates", "/api/analyze/upload", "/account", "/api/me",
                    "/login", "/auth/", "/signup", "/api/signup", "/logout")


def _cookie(scope: Scope) -> str | None:
    for k, v in scope.get("headers") or []:
        if k == b"cookie":
            for part in v.decode("latin-1").split(";"):
                name, _, val = part.strip().partition("=")
                if name == COOKIE and 20 <= len(val) <= 64 and val.replace("-", "").replace("_", "").isalnum():
                    return val
    return None


def _https(scope: Scope) -> bool:
    """브라우저가 https 로 왔는지. Cloud Run 은 앞단에서 TLS 를 끝내고 X-Forwarded-Proto 로 알려 준다.
    (이 헤더를 꾸며도 쿠키가 더 엄격해질 뿐이라 믿어도 안전하다)"""
    if scope.get("scheme") == "https":
        return True
    return any(k == b"x-forwarded-proto" and v.split(b",")[0].strip() == b"https" for k, v in scope.get("headers", []))


class DemoGate:
    """닫힌 경로를 막고, 방문자별 익명 Principal 을 요청 문맥에 넣는다."""

    def __init__(self, app: ASGIApp, *, secure_cookie: bool = False):
        self.app = app
        self.secure = secure_cookie
        self.runner = DemoRunner()          # 정해진 응답만 돌려주므로 방문자끼리 같이 써도 된다

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        path = scope.get("path", "")
        if path.startswith(BLOCKED_PREFIXES):
            return await JSONResponse({"detail": "공개 데모에서는 쓸 수 없는 기능이에요."}, status_code=404)(scope, receive, send)

        visitor = _cookie(scope)
        new = visitor is None
        if new:
            visitor = secrets.token_urlsafe(24)
        user_id = "demo-" + hashlib.sha256(visitor.encode()).hexdigest()[:16]
        principal = ctx.Principal(user_id, "", False, runner_for=lambda _p: self.runner)

        async def send_with_cookie(message):
            if new and message["type"] == "http.response.start":
                attrs = f"{COOKIE}={visitor}; Path=/; Max-Age={COOKIE_MAX_AGE}; HttpOnly; SameSite=Lax"
                if self.secure or _https(scope):
                    attrs += "; Secure"
                message.setdefault("headers", []).append((b"set-cookie", attrs.encode("latin-1")))
            await send(message)

        token = ctx.CURRENT.set(principal)
        try:
            await self.app(scope, receive, send_with_cookie)
        finally:
            ctx.CURRENT.reset(token)
