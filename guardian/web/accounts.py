"""회원 정보 저장소 (SQLite) — 최소 수집 · 가명 처리 · 탈퇴 시 실제 파기.

저장하는 것 (개인정보 처리방침 3번 항목과 같아야 한다)
  users
    user_id            내부 가명 ID (u-랜덤 32자리). 감사 기록·변경 요청에는 이 값만 남긴다
    account_key        Google 계정 고유번호(sub)를 서버 비밀값으로 HMAC 한 값. sub 원문·이메일·이름·사진은 저장하지 않는다
    status             active | pending_guardian (만 14세 미만 · 법정대리인 확인 전)
    age_group          14_plus | under_14
    *_version, *_at    처리방침·이용약관·수집이용 동의·AI 고지 확인 버전과 시각
    guardian_name/contact/consent_at/verified_at   만 14세 미만일 때만 (법정대리인 동의 증빙)
    created_at, last_login_at

저장하지 않는 것: 이메일(로그인 중에만 서버 메모리), Google 액세스 토큰(서버 메모리, 최대 1시간), IP 주소, 사진.
탈퇴하면 이 행을 DELETE 하고(secure_delete 로 빈 페이지도 덮어씀), 다른 저장소의 그 사람 기록도 함께 지운다.
"""
from __future__ import annotations

import hashlib
import hmac
import os
import secrets
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path

from ..agents.qa.candidates import DEFAULT_DB

POLICY_VERSION = "2026-12-01"      # 처리방침·약관·동의서를 바꾸면 올린다 → 다음 로그인 때 다시 동의받음

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    user_id TEXT PRIMARY KEY,
    account_key TEXT NOT NULL UNIQUE,
    status TEXT NOT NULL,
    age_group TEXT NOT NULL,
    privacy_version TEXT NOT NULL, privacy_at TEXT NOT NULL,
    terms_version TEXT NOT NULL, terms_at TEXT NOT NULL,
    collect_version TEXT NOT NULL, collect_at TEXT NOT NULL,
    ai_notice_at TEXT NOT NULL,
    guardian_name TEXT, guardian_contact TEXT, guardian_consent_at TEXT, guardian_verified_at TEXT,
    created_at TEXT NOT NULL, last_login_at TEXT
);
"""


def _now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def load_secret(db_path: str) -> bytes:
    """계정 키 HMAC 에 쓰는 서버 비밀값. 환경변수 GUARDIAN_SECRET, 없으면 DB 옆 파일(처음 한 번 생성)."""
    env = os.environ.get("GUARDIAN_SECRET")
    if env:
        return env.encode("utf-8")
    if db_path == ":memory:":
        return secrets.token_bytes(32)
    path = Path(db_path).with_name(".guardian_secret")
    if not path.exists():
        path.write_bytes(secrets.token_bytes(32))
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass
    return path.read_bytes()


class AccountStore:
    def __init__(self, db_path: str | None = None, secret: bytes | None = None):
        self.db_path = str(db_path or os.environ.get("GUARDIAN_DB") or DEFAULT_DB)
        if self.db_path != ":memory:":
            Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self._secret = secret or load_secret(self.db_path)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(self.db_path, check_same_thread=False)
        self._conn.execute("PRAGMA secure_delete = ON")
        self._conn.row_factory = sqlite3.Row
        self._conn.executescript(SCHEMA)
        cols = {r[1] for r in self._conn.execute("PRAGMA table_info(users)")}
        for col in ("guardian_verify_method", "guardian_verify_note"):
            if col not in cols:          # 예전 DB 이어서 쓰기
                self._conn.execute(f"ALTER TABLE users ADD COLUMN {col} TEXT")
        self._conn.commit()

    def account_key(self, google_sub: str) -> str:
        return hmac.new(self._secret, f"google:{google_sub}".encode("utf-8"), hashlib.sha256).hexdigest()

    def find(self, google_sub: str) -> dict | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM users WHERE account_key = ?", (self.account_key(google_sub),)).fetchone()
        return dict(row) if row else None

    def get(self, user_id: str) -> dict | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM users WHERE user_id = ?", (user_id,)).fetchone()
        return dict(row) if row else None

    def create(self, google_sub: str, *, under_14: bool, guardian: dict | None = None) -> dict:
        """가입 = 필수 동의(처리방침·약관·수집이용) + AI 고지 확인을 모두 받은 뒤에만 부른다."""
        now = _now()
        row = {"user_id": f"u-{secrets.token_hex(16)}", "account_key": self.account_key(google_sub),
               "status": "pending_guardian" if under_14 else "active", "age_group": "under_14" if under_14 else "14_plus",
               "privacy_version": POLICY_VERSION, "privacy_at": now, "terms_version": POLICY_VERSION, "terms_at": now,
               "collect_version": POLICY_VERSION, "collect_at": now, "ai_notice_at": now,
               "guardian_name": (guardian or {}).get("name") if under_14 else None,
               "guardian_contact": (guardian or {}).get("contact") if under_14 else None,
               "guardian_consent_at": now if under_14 else None, "created_at": now, "last_login_at": now}
        with self._lock:
            self._conn.execute(f"INSERT INTO users ({', '.join(row)}) VALUES ({', '.join('?' * len(row))})", tuple(row.values()))  # noqa: S608 — 열 이름은 코드가 정한 값, 값은 ? 로 바인딩
            self._conn.commit()
        return self.get(row["user_id"])

    def reconsent(self, user_id: str) -> None:
        now = _now()
        with self._lock:
            self._conn.execute("UPDATE users SET privacy_version = ?, privacy_at = ?, terms_version = ?, terms_at = ?, "
                               "collect_version = ?, collect_at = ?, ai_notice_at = ? WHERE user_id = ?",
                               (POLICY_VERSION, now, POLICY_VERSION, now, POLICY_VERSION, now, now, user_id))
            self._conn.commit()

    def touch(self, user_id: str) -> None:
        with self._lock:
            self._conn.execute("UPDATE users SET last_login_at = ? WHERE user_id = ?", (_now(), user_id))
            self._conn.commit()

    # ------------------------------------------------------------ 관리자: 법정대리인 확인
    def pending_guardians(self) -> list[dict]:
        with self._lock:
            rows = self._conn.execute("SELECT user_id, guardian_name, guardian_contact, guardian_consent_at, created_at "
                                      "FROM users WHERE status = 'pending_guardian' ORDER BY created_at").fetchall()
        return [dict(r) for r in rows]

    def verify_guardian(self, user_id: str, method: str = "", note: str = "") -> bool:
        """법정대리인에게 동의를 확인한 방법(전화·이메일·대면 등)과 메모를 증빙으로 남긴다."""
        with self._lock:
            n = self._conn.execute("UPDATE users SET status = 'active', guardian_verified_at = ?, guardian_verify_method = ?, "
                                   "guardian_verify_note = ? WHERE user_id = ? AND status = 'pending_guardian'",
                                   (_now(), method or None, note or None, user_id)).rowcount
            self._conn.commit()
        return bool(n)

    def counts(self) -> dict:
        with self._lock:
            rows = self._conn.execute("SELECT status, COUNT(*) FROM users GROUP BY status").fetchall()
        out = {"active": 0, "pending_guardian": 0}
        out.update({r[0]: r[1] for r in rows})
        return out

    # ------------------------------------------------------------ 탈퇴 (실제 파기)
    def delete(self, user_id: str) -> int:
        with self._lock:
            n = self._conn.execute("DELETE FROM users WHERE user_id = ?", (user_id,)).rowcount
            self._conn.commit()
        return n

    def checkpoint(self) -> None:
        """WAL 을 쓰는 경우 지운 내용이 WAL 파일에 남지 않게 본 DB 로 합치고 비운다 (WAL 이 아니면 아무 일 없음)."""
        with self._lock:
            self._conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
