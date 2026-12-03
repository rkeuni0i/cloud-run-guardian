"""규칙 등록소.

규칙 함수 위에 @rule(리소스종류, 점수영역) 을 붙이면 REGISTRY[리소스종류] 에 등록된다.
등록소는 규칙이 돌려준 Finding 에 category / resource_type 을 채워 넣는다.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import replace
from functools import wraps
from typing import Callable

from ..models import Context, Finding

RuleFn = Callable[[object, Context], Finding]
REGISTRY: dict[str, list[RuleFn]] = defaultdict(list)

CATEGORIES = ("IAM", "NETWORK", "DATA", "SUPPLY", "OPS")


def rule(kind: str, category: str):
    if category not in CATEGORIES:
        raise ValueError(f"알 수 없는 점수 영역: {category}")

    def decorator(fn: RuleFn) -> RuleFn:
        @wraps(fn)
        def registered(snapshot, ctx: Context) -> Finding:
            return replace(fn(snapshot, ctx), category=category, resource_type=kind)

        REGISTRY[kind].append(registered)
        return fn  # 원래 함수는 그대로 (직접 호출해서 테스트할 수 있게)

    return decorator


# 규칙 모듈을 import 해야 등록된다 (rule 이 먼저 정의돼야 하므로 맨 아래에 둔다)
# Cloud SQL·서브넷 규칙(cloudsql, network)은 archive/v1-cloudsql-subnet/ 에 보관 중
from . import cloudrun  # noqa: E402,F401
