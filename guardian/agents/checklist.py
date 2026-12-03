"""체크리스트 조회 (관리자 에이전트의 '체크리스트 조회' 툴 · 위험 담당의 판단 근거).

체크리스트 원문은 지식베이스의 checklist 항목(check-<번호>.md)이다: 제목 · 우선순위(P0~P2) · '왜 필요한가'.
"""
from __future__ import annotations

import re
from functools import lru_cache

from ..kb import load

_WHY_RE = re.compile(r"\*\*왜 필요한가\*\*:\s*(.+)")


@lru_cache(maxsize=1)
def _items() -> dict[str, dict]:
    out = {}
    for e in load().entries:
        if e.category != "checklist":
            continue
        item = e.id.removeprefix("check-")
        prio = next((t for t in e.tags if re.fullmatch(r"P[0-2]", t)), "P2")
        m = _WHY_RE.search(e.answer)
        out[item] = {"item_id": item, "title": e.title, "priority": prio, "area": e.risk_area,
                     "why": m.group(1).strip() if m else e.summary, "kb_id": e.id}
    return out


def lookup_checklist(item_id: str) -> dict | None:
    return _items().get(item_id)


def priority_of(item_id: str) -> str:
    return (lookup_checklist(item_id) or {}).get("priority", "P2")


def all_items() -> dict[str, dict]:
    return dict(_items())
