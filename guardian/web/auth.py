"""Google 로그인 (OAuth 2.0 + OpenID Connect) · 세션 · 본인 권한 gcloud 실행.

흐름
  /auth/google      state(위조 방지) · nonce(재사용 방지) · PKCE(코드 가로채기 방지)를 만들고 Google 로 보낸다
  /auth/callback    state 확인 → 코드를 토큰으로 교환(client_secret + PKCE) → ID 토큰 서명·발급자·대상·만료·nonce 검증
                    → 처음이면 /signup (동의 절차), 아니면 세션 발급
  세션              서버 메모리에만. 쿠키에는 무작위 세션 ID 만 (HttpOnly · SameSite=Lax · https 면 Secure)
                    로그인할 때마다 새 ID (세션 고정 공격 방지) · 30분 미사용 또는 Google 토큰 만료(최대 1시간) 시 끝
  권한              Google 토큰 범위는 cloud-platform.read-only → 이 화면이 사용자 대신 설정을 바꾸는 것은 원천적으로 불가능
                    gcloud 는 빈 설정 폴더 + 사용자 토큰으로만 실행 → 서버 주인의 gcloud 계정이 섞이지 않는다
  저장              이메일·토큰은 DB 에 저장하지 않는다 (accounts.py 참고)
"""
from __future__ import annotations

import base64
import hashlib
import html
import json
import os
import secrets
import shutil
import subprocess
import tempfile
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlencode

import httpx

from .. import context as ctx

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
REVOKE_URL = "https://oauth2.googleapis.com/revoke"
READ_ONLY_SCOPE = "https://www.googleapis.com/auth/cloud-platform.read-only"
RUN_READ_SCOPE = "https://www.googleapis.com/auth/run.readonly"
# Google API 마다 받아 주는 범위가 다르다. 쓰기 권한이 있는 cloud-platform 은 요청하지 않고, 읽기 전용 범위만 모은다.
#   cloud-platform.read-only : 프로젝트 목록·IAM 정책(Resource Manager), 로그 설정, 버킷 목록
#   run.readonly             : Cloud Run 서비스·리비전·호출 권한 (Cloud Run 은 cloud-platform.read-only 를 받지 않음)
#   compute.readonly         : 방화벽·서브넷·VM (5대 위험 점검)
#   devstorage.read_only     : Cloud Storage 버킷 설정
# IAM 서비스 계정·Secret Manager·Cloud SQL·SCC·Asset 은 읽기 전용 범위가 없어 '수동 확인'으로 남는다.
REQUIRED_SCOPES = (READ_ONLY_SCOPE, RUN_READ_SCOPE)
SCOPES = ("openid", "email", READ_ONLY_SCOPE, RUN_READ_SCOPE,
          "https://www.googleapis.com/auth/compute.readonly",
          "https://www.googleapis.com/auth/devstorage.read_only")   # 이름·사진(profile)은 받지 않는다 (최소 수집)
ISSUERS = ("accounts.google.com", "https://accounts.google.com")

SESSION_COOKIE = "guardian_sid"
SIGNUP_COOKIE = "guardian_signup"
IDLE_SECONDS = 30 * 60
RECENT_AUTH_SECONDS = 30 * 60          # 실제 실행 승인·파기·연락처 열람·지식 승인은 로그인 30분 이내에만 (2026-12-02 15→30분)
PENDING_SECONDS = 10 * 60


class AuthError(Exception):
    """로그인 실패 (사용자에게는 원인만 짧게 보여 준다)."""


# ---------------------------------------------------------------- Google OAuth
@dataclass
class GoogleOAuth:
    client_id: str
    client_secret: str
    redirect_uri: str
    verify_id_token: Callable[[str, str], dict] | None = None    # 테스트에서 바꿔 끼움
    http_post: Callable[..., Any] = httpx.post

    @classmethod
    def from_client_file(cls, path: str | Path, redirect_uri: str) -> "GoogleOAuth":
        """Google 콘솔에서 내려받은 OAuth 클라이언트 JSON ('웹 애플리케이션' 유형)."""
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        web = data.get("web")
        if not web or not web.get("client_id") or not web.get("client_secret"):
            raise AuthError("OAuth 클라이언트 파일 형식이 아니에요 ('웹 애플리케이션' 유형 JSON 이 필요합니다)")
        uris = web.get("redirect_uris") or []
        if uris and redirect_uri not in uris:
            raise AuthError(f"리디렉션 URI {redirect_uri} 가 OAuth 클라이언트에 등록돼 있지 않아요 (등록된 값: {', '.join(uris)})")
        return cls(web["client_id"], web["client_secret"], redirect_uri)

    def authorize_url(self, state: str, nonce: str, code_challenge: str) -> str:
        return AUTH_URL + "?" + urlencode({
            "client_id": self.client_id, "redirect_uri": self.redirect_uri, "response_type": "code",
            "scope": " ".join(SCOPES), "state": state, "nonce": nonce,
            "code_challenge": code_challenge, "code_challenge_method": "S256",
            "access_type": "online", "prompt": "select_account", "include_granted_scopes": "false"})

    def exchange(self, code: str, verifier: str) -> dict:
        r = self.http_post(TOKEN_URL, data={
            "code": code, "client_id": self.client_id, "client_secret": self.client_secret,
            "redirect_uri": self.redirect_uri, "grant_type": "authorization_code", "code_verifier": verifier}, timeout=15)
        if r.status_code != 200:
            raise AuthError("Google 에서 로그인 토큰을 받지 못했어요")
        return r.json()

    def verify(self, id_token: str) -> dict:
        """서명(Google 공개키) · 발급자 · 대상(client_id) · 만료를 검증한 클레임."""
        if self.verify_id_token:
            claims = self.verify_id_token(id_token, self.client_id)
        else:
            from google.auth.transport import requests as g_requests
            from google.oauth2 import id_token as g_id_token
            try:
                claims = g_id_token.verify_oauth2_token(id_token, g_requests.Request(), self.client_id, clock_skew_in_seconds=10)
            except ValueError as e:
                raise AuthError("ID 토큰 검증 실패") from e
        if claims.get("iss") not in ISSUERS or claims.get("aud") != self.client_id:
            raise AuthError("ID 토큰 발급자·대상이 맞지 않아요")
        return claims

    def revoke(self, token: str) -> None:
        try:
            self.http_post(REVOKE_URL, data={"token": token}, timeout=10)
        except Exception:  # noqa: BLE001 — 철회 실패해도 서버 쪽 세션은 이미 지움 (토큰은 최대 1시간 뒤 만료)
            pass


def pkce_pair() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest()).rstrip(b"=").decode("ascii")
    return verifier, challenge


# ---------------------------------------------------------------- 본인 권한으로 gcloud 실행
from ..collect import GCLOUD_TIMEOUT  # noqa: E402 — 조회 1번의 시간 상한 (로컬 실행기와 같은 값)


class TokenGcloud:
    """사용자 액세스 토큰으로만 gcloud 를 실행한다.
    - CLOUDSDK_CONFIG: 이 서버 전용 빈 설정 폴더 → 서버 주인의 로그인 정보가 절대 쓰이지 않음
    - 토큰은 실행할 때마다 임시 파일에 쓰고 끝나면 바로 지운다 (명령줄·환경변수에 토큰 값을 넣지 않음)"""

    def __init__(self, exe: str | None = None, run: Callable[..., Any] = subprocess.run):
        self.exe = exe or shutil.which("gcloud") or "gcloud"
        self.config_dir = tempfile.mkdtemp(prefix="guardian-gcloud-")
        self._run = run

    def runner_for(self, token: str) -> Callable[[str], Callable[[list[str]], Any]]:
        def for_project(project: str):
            def run(args: list[str]) -> Any:
                fd, path = tempfile.mkstemp(prefix="tok-", dir=self.config_dir)
                try:
                    with os.fdopen(fd, "w", encoding="utf-8") as f:
                        f.write(token)
                    env = {**os.environ, "CLOUDSDK_CONFIG": self.config_dir,
                           "CLOUDSDK_AUTH_ACCESS_TOKEN_FILE": path, "CLOUDSDK_CORE_DISABLE_PROMPTS": "1"}
                    env.pop("GOOGLE_APPLICATION_CREDENTIALS", None)
                    cmd = [self.exe, *args, f"--project={project}", "--format=json"]
                    try:
                        # stdin 을 닫아 둬서 gcloud 가 무엇을 묻더라도 기다리지 않게 (예: 꺼진 API 를 켤지)
                        out = self._run(cmd, capture_output=True, text=True, encoding="utf-8", env=env,
                                        stdin=subprocess.DEVNULL, timeout=GCLOUD_TIMEOUT)
                    except subprocess.TimeoutExpired:
                        raise RuntimeError(f"gcloud {' '.join(args[:3])} 가 {GCLOUD_TIMEOUT}초 안에 끝나지 않았어요") from None
                finally:
                    try:
                        os.remove(path)
                    except OSError:
                        pass
                if out.returncode != 0:
                    raise RuntimeError(out.stderr.strip().splitlines()[-1] if out.stderr.strip() else f"exit {out.returncode}")
                return json.loads(out.stdout or "null")
            return run
        return for_project


# ---------------------------------------------------------------- 세션
@dataclass
class Session:
    sid: str
    user_id: str
    email: str
    is_admin: bool
    token: str
    token_expires_at: float
    status: str = "active"
    last_seen: float = field(default_factory=time.time)
    auth_at: float = field(default_factory=time.time)     # Google 로그인 시각 (세션 시작)


class SessionStore:
    def __init__(self, clock: Callable[[], float] = time.time):
        self._items: dict[str, Session] = {}
        self._lock = threading.Lock()
        self.clock = clock

    def create(self, **kw) -> Session:
        now = self.clock()
        s = Session(sid=secrets.token_urlsafe(32), last_seen=now, auth_at=now, **kw)
        with self._lock:
            self._items[s.sid] = s
        return s

    def get(self, sid: str | None) -> Session | None:
        if not sid:
            return None
        now = self.clock()
        with self._lock:
            s = self._items.get(sid)
            if not s:
                return None
            if now - s.last_seen > IDLE_SECONDS or now >= s.token_expires_at:
                del self._items[sid]
                return None
            s.last_seen = now
            return s

    def delete(self, sid: str) -> Session | None:
        with self._lock:
            return self._items.pop(sid, None)

    def set_status(self, user_id: str, status: str) -> None:
        with self._lock:
            for s in self._items.values():
                if s.user_id == user_id:
                    s.status = status

    def delete_user(self, user_id: str) -> list[Session]:
        with self._lock:
            gone = [s for s in self._items.values() if s.user_id == user_id]
            for s in gone:
                del self._items[s.sid]
        return gone


class Pending:
    """로그인 시작(state) · 가입 대기(동의 전) 를 잠깐만 들고 있는 곳 (10분)."""

    def __init__(self, clock: Callable[[], float] = time.time):
        self._items: dict[str, tuple[float, dict]] = {}
        self._lock = threading.Lock()
        self.clock = clock

    def put(self, data: dict) -> str:
        key = secrets.token_urlsafe(32)
        with self._lock:
            now = self.clock()
            for k in [k for k, (t, _) in self._items.items() if now - t > PENDING_SECONDS]:
                del self._items[k]
            self._items[key] = (now, data)
        return key

    def peek(self, key: str | None) -> dict | None:
        with self._lock:
            item = self._items.get(key or "")
        if not item or self.clock() - item[0] > PENDING_SECONDS:
            return None
        return item[1]

    def pop(self, key: str | None) -> dict | None:
        with self._lock:
            item = self._items.pop(key or "", None)
        if not item or self.clock() - item[0] > PENDING_SECONDS:
            return None
        return item[1]


# ---------------------------------------------------------------- 설정
@dataclass
class AuthConfig:
    oauth: GoogleOAuth
    admins: frozenset[str]                  # 관리자 Google 이메일 (소문자)
    secure_cookies: bool = False            # https 로 열 때 True
    gcloud: object | None = None      # runner_for(token) 이 있는 것: TokenRest (기본, REST) 또는 TokenGcloud

    @staticmethod
    def parse_admins(text: str | None) -> frozenset[str]:
        return frozenset(a.strip().lower() for a in (text or "").split(",") if a.strip())


def legal_values() -> dict[str, str]:
    """처리방침·약관에 넣을 운영자·보호책임자 정보 (환경변수). 비어 있으면 '[입력 필요]' 로 보인다."""
    keys = {"SERVICE_NAME": ("GUARDIAN_SERVICE_NAME", "Cloud Run Guardian"),
            "OPERATOR": ("GUARDIAN_OPERATOR", "[운영자 이름 입력 필요]"),
            "CPO_NAME": ("GUARDIAN_CPO_NAME", "[보호책임자 이름 입력 필요]"),
            "CPO_TITLE": ("GUARDIAN_CPO_TITLE", "[직책 입력 필요]"),
            "CPO_CONTACT": ("GUARDIAN_CPO_CONTACT", "[연락처 입력 필요]")}
    return {k: os.environ.get(env) or default for k, (env, default) in keys.items()}


def render_legal(path: Path) -> str:
    text = path.read_text(encoding="utf-8")
    for k, v in legal_values().items():
        text = text.replace("{{" + k + "}}", html.escape(v))
    return text
