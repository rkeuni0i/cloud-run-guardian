"""요청마다 '누가' 쓰고 있는지 (로그인한 사용자) 를 코드 깊은 곳까지 전달한다.

웹 서버 미들웨어가 요청이 들어올 때 CURRENT 를 정하고, 그 요청 안에서 실행되는 모든 코드
(점검 툴의 gcloud 실행, LangGraph 노드, 변경 요청 기록) 가 같은 값을 본다.
contextvars 는 스레드풀·LangGraph 작업으로 복사되므로 다른 사용자의 요청과 섞이지 않는다.

로그인 기능을 끈 로컬 모드(내 PC 전용)에서는 CURRENT 가 None 이고, 모든 것이 예전처럼 동작한다.
"""
from __future__ import annotations

from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Any, Callable


@dataclass(frozen=True)
class Principal:
    user_id: str                       # 내부 가명 ID (예: u-3f9a…). 감사 기록·변경 요청에는 이 값만 남긴다
    email: str                         # 화면 표시·관리자 판별용. DB 밖으로 내보내지 않는다
    is_admin: bool = False
    runner_for: Callable[[str], Any] | None = field(default=None, compare=False, repr=False)  # 본인 권한 gcloud
    auth_at: float = 0.0               # Google 로그인한 시각 (중요한 관리자 작업 전 '최근 로그인' 확인)


CURRENT: ContextVar[Principal | None] = ContextVar("guardian_principal", default=None)


def current() -> Principal | None:
    return CURRENT.get()


def actor(default: str = "user") -> str:
    """기록에 남길 행위자: 로그인했으면 가명 ID, 아니면 default."""
    p = CURRENT.get()
    return p.user_id if p else default


def scope_key() -> str:
    """사용자별로 나눠 둘 캐시의 키 (로컬 모드는 'local')."""
    p = CURRENT.get()
    return p.user_id if p else "local"
