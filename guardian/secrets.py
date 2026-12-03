"""평문 비밀(키, 비밀번호, 토큰) 탐지 패턴.

DATA-01 규칙과 fixture 수집 스크립트(가리기)가 같은 기준을 쓰도록 한 곳에 모아 둔다.
"""
from __future__ import annotations

import re

# 이름만 보고 비밀일 가능성이 높은 환경변수
SENSITIVE_NAME = re.compile(
    r"(API[_-]?KEY|SECRET|PASSWORD|PASSWD|PWD|TOKEN|CREDENTIAL|PRIVATE[_-]?KEY|DATABASE_URL|DSN)",
    re.IGNORECASE,
)

# 값의 형태만 보고 비밀임을 알 수 있는 패턴
SECRET_VALUE_PATTERNS: dict[str, re.Pattern[str]] = {
    "Google API 키": re.compile(r"^AIza[0-9A-Za-z_\-]{35}$"),
    "OpenAI 형식 키": re.compile(r"^sk-[A-Za-z0-9_\-]{20,}$"),
    "개인 키(PEM)": re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    "비밀번호가 포함된 접속 URL": re.compile(r"^[a-z][a-z0-9+.\-]*://[^:/\s]+:[^@/\s]+@", re.IGNORECASE),
}


def match_value(value: str) -> str | None:
    """값이 알려진 비밀 형태면 그 종류 이름을, 아니면 None을 돌려준다."""
    for label, pattern in SECRET_VALUE_PATTERNS.items():
        if pattern.search(value):
            return label
    return None


def looks_secret(name: str, value: str) -> bool:
    """환경변수 이름이나 값이 비밀처럼 보이는지. 빈 값은 비밀로 보지 않는다."""
    if not value:
        return False
    return bool(SENSITIVE_NAME.search(name)) or match_value(value) is not None
