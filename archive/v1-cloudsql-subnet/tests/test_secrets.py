"""평문 비밀 탐지 패턴 단위 테스트 (가짜 값만 사용)."""
from __future__ import annotations

import pytest

from guardian.secrets import looks_secret, match_value

FAKE_GOOGLE_KEY = "AIza" + "A" * 35


@pytest.mark.parametrize("value,kind", [
    (FAKE_GOOGLE_KEY, "Google API 키"),
    ("sk-" + "a" * 30, "OpenAI 형식 키"),
    ("postgres://app:hunter2@10.0.0.5:5432/db", "비밀번호가 포함된 접속 URL"),
    ("-----BEGIN PRIVATE KEY-----\nMIIE...", "개인 키(PEM)"),
])
def test_value_patterns(value, kind):
    assert match_value(value) == kind


@pytest.mark.parametrize("value", [
    "asia-northeast3",
    "https://example.run.app",          # 비밀번호 없는 URL
    "postgres://10.0.0.5:5432/db",      # 사용자:비밀번호 없음
    "gemini-1.5-flash",
])
def test_non_secret_values(value):
    assert match_value(value) is None


@pytest.mark.parametrize("name,value,expected", [
    ("GEMINI_API_KEY", "AQ.Anything", True),   # 새 키 형식 — 이름으로 잡아야 함
    ("DB_PASSWORD", "x", True),
    ("JWT_SECRET", "x", True),
    ("PROJECT_ID", "sample-project-01", False),
    ("PUBLIC_URL", "https://example.run.app", False),
    ("API_KEY", "", False),                    # 빈 값은 비밀 아님
    ("SOMETHING", FAKE_GOOGLE_KEY, True),      # 이름이 평범해도 값이 키 형태면 탐지
])
def test_looks_secret(name, value, expected):
    assert looks_secret(name, value) is expected
