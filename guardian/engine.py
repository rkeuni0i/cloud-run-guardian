"""스냅숏 종류(KIND)에 맞는 규칙들을 실행한다."""
from __future__ import annotations

from typing import Iterable

from .models import Context, Finding, Snapshot
from .rules import REGISTRY


def evaluate(snapshot: Snapshot, ctx: Context | None = None) -> list[Finding]:
    """스냅숏 하나에 그 종류의 규칙을 모두 적용한다."""
    ctx = ctx or Context()
    return [fn(snapshot, ctx) for fn in REGISTRY[snapshot.KIND]]


def evaluate_all(snapshots: Iterable[Snapshot], ctx: Context | None = None) -> list[Finding]:
    """여러 리소스(Cloud Run, Cloud SQL, 서브넷 …)를 한꺼번에 점검한다."""
    ctx = ctx or Context()
    return [f for s in snapshots for f in evaluate(s, ctx)]


def failures(findings: list[Finding]) -> list[Finding]:
    return [f for f in findings if not f.passed]
