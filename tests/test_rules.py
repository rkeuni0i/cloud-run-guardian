"""실습에서 직접 고친 실제 서비스 설정으로 규칙을 검증한다.

수정 전 리비전 = 위반이어야 하고, 수정 후 리비전 = 통과여야 한다.
fixture 는 scripts/fetch_fixtures.py 로 받은 실제 gcloud JSON (비밀 값은 가려짐).
"""
from __future__ import annotations

from pathlib import Path

import pytest

from guardian.engine import evaluate
from guardian.models import Context
from guardian.snapshot import load_fixture

FIX = Path(__file__).parent / "fixtures"


def result(service: str, revision: str | None = None, public: set[str] | None = None) -> dict[str, bool]:
    snap = load_fixture(FIX / service, revision)
    return {f.rule_id: f.passed for f in evaluate(snap, Context(public_services=public or set()))}


# (서비스, 리비전, 규칙, 기대: 통과=True / 위반=False, 설명)
CASES = [
    # IAM-02 기본 Compute 계정 — 오늘 교체한 실제 전/후
    ("cafe-core", "cafe-core-00006-d9r", "IAM-02", False, "교체 전: 기본 Compute 계정"),
    ("cafe-core", "cafe-core-00007-xol", "IAM-02", True, "교체 후: cafe-core-runtime"),
    ("syncspace-360", "syncspace-360-00006-9g4", "IAM-02", False, "교체 전"),
    ("syncspace-360", "syncspace-360-00007-bud", "IAM-02", True, "교체 후"),
    ("gemini-chat", "gemini-chat-00001-8dj", "IAM-02", False, "교체 전"),
    ("gemini-chat", "gemini-chat-00002-lip", "IAM-02", True, "교체 후"),
    ("minutes-agent", None, "IAM-02", True, "처음부터 전용 계정(agent-runtime)"),
    # DATA-01 평문 비밀 — gemini-chat 평문 키 → 시크릿 참조
    ("gemini-chat", "gemini-chat-00001-8dj", "DATA-01", False, "평문 GEMINI_API_KEY (새 키 형식이라 이름으로 탐지)"),
    ("gemini-chat", "gemini-chat-00002-lip", "DATA-01", True, "시크릿 GEMINI_API_KEY:1 참조"),
    ("cafe-core", "cafe-core-00006-d9r", "DATA-01", True, "환경변수 없음"),
    ("minutes-agent", None, "DATA-01", True, "PUBLIC_URL 등 비밀 아닌 값만"),
    # SUP-02 태그 vs digest — 서비스 템플릿 기준 (수정 전 템플릿은 아래 재구성 테스트 참고)
    ("cafe-core", None, "SUP-02", True, "digest 로 고정해 재배포한 현재 템플릿"),
    ("gemini-chat", None, "SUP-02", True, "소스 배포는 원래 digest"),
    # IAM-01 공개 호출 — 의도(Context) 없이는 위반, 공개 서비스로 지정하면 통과
    ("cafe-core", None, "IAM-01", False, "allUsers + 공개 지정 없음"),
    ("minutes-agent", None, "IAM-01", True, "호출자가 Google 서비스 에이전트뿐"),
    # NET-01 ingress all
    ("syncspace-360", None, "NET-01", False, "ingress all + 공개 지정 없음"),
]


@pytest.mark.parametrize("service,revision,rule_id,expected,why", CASES,
                         ids=[f"{c[2]}-{c[1] or c[0]}" for c in CASES])
def test_real_before_after(service, revision, rule_id, expected, why):
    assert result(service, revision)[rule_id] is expected, why


def test_context_declares_intended_public_service():
    """같은 설정이라도 '공개 웹'이라고 사람이 알려 주면 IAM-01/NET-01 은 통과."""
    before = result("cafe-core")
    after = result("cafe-core", public={"cafe-core"})
    assert (before["IAM-01"], before["NET-01"]) == (False, False)
    assert (after["IAM-01"], after["NET-01"]) == (True, True)


def test_sup02_reconstructed_before_template():
    """[재구성] 교체 전 cafe-core 서비스 템플릿은 gcr.io/...:latest 였다 (2026-11-30 실습 중 gcloud describe 로 기록).

    템플릿은 이후 digest 로 재배포되어 원본 JSON 을 다시 받을 수 없으므로, 현재 JSON 에 그 값만 되돌려 검증한다.
    또한 리비전(running_image)은 같은 시점에도 digest 였다는 점을 함께 확인한다.
    """
    import json
    service = json.loads((FIX / "cafe-core" / "service.json").read_text(encoding="utf-8"))
    service["spec"]["template"]["spec"]["containers"][0]["image"] = "gcr.io/sample-project-01/cafe-core:latest"
    iam = json.loads((FIX / "cafe-core" / "iam-policy.json").read_text(encoding="utf-8"))
    rev = json.loads((FIX / "cafe-core" / "revision-cafe-core-00006-d9r.json").read_text(encoding="utf-8"))

    from guardian.snapshot import from_json
    snap = from_json(service, iam, rev)
    sup02 = {f.rule_id: f for f in evaluate(snap)}["SUP-02"]
    assert sup02.passed is False
    assert "@sha256:" in snap.running_image  # 리비전은 이미 digest 로 고정돼 있었음


def test_every_rule_reports_once():
    assert sorted(result("cafe-core")) == ["DATA-01", "IAM-01", "IAM-02", "NET-01", "SUP-02"]


def test_deterministic():
    """같은 입력이면 항상 같은 결과 (LLM 과 다른 룰 엔진의 핵심 성질)."""
    snap = load_fixture(FIX / "gemini-chat", "gemini-chat-00001-8dj")
    assert evaluate(snap) == evaluate(snap)
