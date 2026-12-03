"""결과 통합 (관리자 에이전트, 코드): 중복 제거 · 영역 간 연관 · 우선순위(P0~P2) · 점수.

모두 코드 규칙이다. 위험 담당 LLM 이 조정한 우선순위는 사유와 함께 반영하되 원래 값도 남긴다.
"""
from __future__ import annotations

import json

from ...tools.base import AREAS
from ..checklist import priority_of

PRIO_RANK = {"P0": 0, "P1": 1, "P2": 2}
PRIO_WEIGHT = {"P0": 3, "P1": 2, "P2": 1}
AREA_ORDER = {a: i for i, a in enumerate(AREAS)}

# 영역 간 연관 (코드 규칙): (조건 항목들 — 모두 위반, 설명)
CORRELATIONS = [
    ({"1-2", "3-2"}, "탐지 불가 위험",
     "Data Access 로그가 꺼진 채 기본 역할(편집자)이 남아 있어, 계정이 뚫려도 무엇을 읽고 바꿨는지 추적하기 어렵습니다."),
    ({"1-7", "3-2"}, "탐지 불가 위험",
     "위험 변경 알림이 없어 편집자 권한으로 IAM·방화벽을 바꿔도 아무도 모릅니다."),
    ({"3-3", "4-4"}, "함께 처리",
     "런타임 서비스 계정 분리(3-3)와 빌드 계정 분리(4-4)를 함께 해야 기본 Compute 계정의 편집자(3-2)를 뺄 수 있습니다."),
    ({"2-4", "1-3"}, "보이지 않는 공개",
     "공개된 Cloud Run 이 있는데 프로젝트 전체의 공개 자원 목록은 볼 수 없습니다."),
    ({"3-5", "1-2"}, "비밀 유출 추적 불가",
     "평문 비밀이 있고, 비밀 저장소 접근 기록(Data Access)도 꺼져 있습니다."),
    ({"2-7", "4-1"}, "공급망",
     "이미지가 태그로 참조되고 취약점 스캔도 꺼져 있어, 바뀐 이미지가 검사 없이 배포될 수 있습니다."),
]


def _checks(reviews: dict) -> list[dict]:
    return [c for r in reviews.values() for c in r["checks"]]


def score(checks: list[dict]) -> float | None:
    """가중 통과율 (P0=3·P1=2·P2=1). 수동·해당 없음·오류는 빼고 계산."""
    judged = [c for c in checks if c["status"] in ("pass", "fail")]
    total = sum(PRIO_WEIGHT[priority_of(c["item_id"])] for c in judged)
    if not total:
        return None
    ok = sum(PRIO_WEIGHT[priority_of(c["item_id"])] for c in judged if c["status"] == "pass")
    return round(100 * ok / total, 1)


def aggregate(reviews: dict) -> dict:
    checks = _checks(reviews)
    status = {c["item_id"]: c["status"] for c in checks}

    priorities = []
    for area, r in reviews.items():
        for c in r["checks"]:
            if c["status"] != "fail":
                continue
            base = priority_of(c["item_id"])
            note = (r.get("item_notes") or {}).get(c["item_id"]) or {}
            priorities.append({"item_id": c["item_id"], "title": c["title"], "area": area, "agent": r["agent"],
                               "base_priority": base, "priority": note.get("priority", base),
                               "adjust_reason": note.get("reason", ""), "evidence": c["evidence"],
                               "resources": c.get("resources", [])})
    priorities.sort(key=lambda p: (PRIO_RANK[p["priority"]], AREA_ORDER.get(p["area"], 9),
                                   [int(x) for x in p["item_id"].split("-")]))

    correlations = [{"items": sorted(items), "kind": kind, "text": text} for items, kind, text in CORRELATIONS
                    if all(status.get(i) == "fail" for i in items)]

    resources: dict[str, list[str]] = {}        # 같은 자원이 여러 항목에 걸리면 한 번에 보이게
    for p in priorities:
        for res in p["resources"]:
            resources.setdefault(res, []).append(p["item_id"])
    shared = {k: v for k, v in resources.items() if len(v) > 1}

    seen, recs = set(), []
    for r in reviews.values():
        for d in r.get("recommendations", []):
            key = (d["change_type"], json.dumps(d["target"], sort_keys=True, ensure_ascii=False))
            if key not in seen:
                seen.add(key)
                recs.append(d)
    recs.sort(key=lambda d: (PRIO_RANK[priority_of(d["from_item"])], d["from_item"]))

    by_area = {}
    for area, r in reviews.items():
        cs = r["checks"]
        by_area[area] = {"label": AREAS[area], "agent": r["agent"], "score": score(cs), "risk": r["risk"],
                         "summary": r["summary"], "interpreted_by": r.get("interpreted_by", "code"),
                         "counts": {s: sum(c["status"] == s for c in cs) for s in ("pass", "fail", "manual", "na", "error")}}
    manual = [{"item_id": c["item_id"], "title": c["title"], "evidence": c["evidence"]}
              for c in checks if c["status"] in ("manual", "error")]
    return {"score": score(checks), "by_area": by_area, "priorities": priorities, "correlations": correlations,
            "shared_resources": shared, "manual": manual, "recommendations": recs,
            "counts": {s: sum(c["status"] == s for c in checks) for s in ("pass", "fail", "manual", "na", "error")}}
