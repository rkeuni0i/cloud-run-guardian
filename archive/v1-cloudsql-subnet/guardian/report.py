"""여러 리소스의 점검 결과를 사람이 읽는 텍스트 리포트로 만든다."""
from __future__ import annotations

import unicodedata
from collections import Counter, defaultdict

from .models import Finding, Snapshot
from .scoring import SEVERITY_WEIGHT, CategoryScore

KIND_LABEL = {"cloudrun": "Cloud Run", "cloudsql": "Cloud SQL", "subnet": "서브넷"}


def _pad(text: str, width: int) -> str:
    """한글처럼 2칸을 차지하는 글자를 고려해 오른쪽을 공백으로 채운다 (터미널 표 정렬용)."""
    shown = sum(2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1 for ch in text)
    return text + " " * max(width - shown, 0)


def _bar(value: float, width: int = 20) -> str:
    filled = round(value / 100 * width)
    return "█" * filled + "░" * (width - filled)


def render_text(project: str, snapshots: list[Snapshot], findings: list[Finding],
                total: float | None, categories: list[CategoryScore], warnings: list[str]) -> str:
    lines: list[str] = []
    counts = Counter(s.KIND for s in snapshots)
    inventory = " · ".join(f"{label} {counts.get(kind, 0)}" for kind, label in KIND_LABEL.items())
    n_rules = len({f.rule_id for f in findings})
    lines.append(f"Cloud Run Guardian 보안 점검 — 프로젝트 {project}")
    lines.append(f"점검 리소스: {inventory}   (적용 규칙 {n_rules}개 · 판정 {len(findings)}건)")
    lines.append("")

    if total is None:
        lines.append("보안 점수: 점검할 리소스가 없습니다.")
    else:
        lines.append(f"보안 점수: {total:.1f} / 100  {_bar(total)}")
    lines.append("")
    lines.append(f"  {_pad('영역', 22)}{_pad('배점', 6)}{_pad('점수', 8)}통과/위반")
    for c in categories:
        if c.score is None:
            lines.append(f"  {_pad(c.label, 22)}{c.weight:<6}{'-':<8}(점검 대상 없음)")
        else:
            lines.append(f"  {_pad(c.label, 22)}{c.weight:<6}{c.score:<8.1f}{c.passed} / {c.failed}")
    lines.append("")

    failed = [f for f in findings if not f.passed]
    if not failed:
        lines.append("위반 항목 없음 ✔")
    else:
        lines.append(f"위반 항목 {len(failed)}건 (심각도 순)")
        by_rule: dict[str, list[Finding]] = defaultdict(list)
        for f in failed:
            by_rule[f.rule_id].append(f)
        order = sorted(by_rule.values(),
                       key=lambda fs: (-max(SEVERITY_WEIGHT[f.severity] for f in fs), fs[0].rule_id))
        for fs in order:
            top = max(fs, key=lambda f: SEVERITY_WEIGHT[f.severity])
            lines.append("")
            lines.append(f"[{top.severity.value}] {top.rule_id} {top.title} — 리소스 {len(fs)}개")
            for f in fs[:10]:
                lines.append(f"   - {f.resource}: {f.evidence}")
            if len(fs) > 10:
                lines.append(f"   … 외 {len(fs) - 10}개")
            if top.recommendation:
                lines.append("   수정 예시:")
                lines.extend(f"     {ln}" for ln in top.recommendation.splitlines())

    if warnings:
        lines.append("")
        lines.append("주의 — 조회하지 못한 영역:")
        lines.extend(f"   - {w}" for w in warnings)
    return "\n".join(lines)
