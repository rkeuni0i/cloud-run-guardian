"""보안 성숙도 점수 (100점 만점) — 기획안 2.2절 배점 기준.

영역 점수 = 배점 × (통과한 결과의 심각도 가중치 합 ÷ 전체 결과의 심각도 가중치 합)
총점      = 점검 결과가 있는 영역들의 점수 합 ÷ 그 영역들의 배점 합 × 100
          (점검할 리소스가 없는 영역은 빼고 100점으로 환산한다)

심각도 가중치: 심각한 위반일수록 점수를 많이 깎는다.

참고: 지금 규칙은 Cloud Run 5개뿐이라 '가용성·감사 로깅' 영역은 점검 대상이 없어 환산에서 빠진다.
"""
from __future__ import annotations

from dataclasses import dataclass

from .models import Finding, Severity

SEVERITY_WEIGHT = {Severity.CRITICAL: 4, Severity.HIGH: 3, Severity.MEDIUM: 2, Severity.LOW: 1}

# (영역 키, 이름, 배점)
CATEGORY_TABLE = (
    ("IAM", "IAM·인증/인가", 30),
    ("NETWORK", "네트워크·경계 방어", 25),
    ("DATA", "데이터·시크릿 보호", 20),
    ("SUPPLY", "컨테이너 공급망", 15),
    ("OPS", "가용성·감사 로깅", 10),
)


@dataclass(frozen=True)
class CategoryScore:
    key: str
    label: str
    weight: int
    score: float | None   # None = 점검할 리소스 없음
    passed: int
    failed: int


def score(findings: list[Finding]) -> tuple[float | None, list[CategoryScore]]:
    categories = []
    for key, label, weight in CATEGORY_TABLE:
        fs = [f for f in findings if f.category == key]
        if not fs:
            categories.append(CategoryScore(key, label, weight, None, 0, 0))
            continue
        total_w = sum(SEVERITY_WEIGHT[f.severity] for f in fs)
        pass_w = sum(SEVERITY_WEIGHT[f.severity] for f in fs if f.passed)
        categories.append(CategoryScore(
            key, label, weight,
            score=round(weight * pass_w / total_w, 1),
            passed=sum(f.passed for f in fs),
            failed=sum(not f.passed for f in fs),
        ))
    present = [c for c in categories if c.score is not None]
    if not present:
        return None, categories
    total = sum(c.score for c in present) / sum(c.weight for c in present) * 100
    return round(total, 1), categories
