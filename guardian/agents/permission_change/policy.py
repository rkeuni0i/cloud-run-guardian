"""정책 검사(policy_check, 코드) · 승인 정책(approval) — 기획안 8장·9장.

보안 방향(개선/중립/저하)은 코드가 판정한다: '바꾼 뒤' 상태를 Inventory 사본에 적용하고
같은 check 툴을 다시 돌려 위반이 줄었는지 늘었는지 비교한다. 에이전트(LLM)는 이 판정을 뒤집을 수 없다.

위험도별 승인 방식 (9장):
  낮음   1회 승인 + "영향 범위를 확인했습니다"                      → 즉시 실행
  중간   1회 승인 + 영향 확인 + 사유                               → 카나리(트래픽 0% → 확인 → 전환)
  높음   사유 + 2인 승인(요청자 ≠ 승인자)                           → 1인 환경에서는 실행 안 함 (계획·명령만)
  조직   —                                                         → 관리자 요청서 초안
승인은 spec_hash(명세 + 상태 지문)에 묶이고 24시간 뒤 만료된다.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta

from ...tools.inventory import Inventory
from ...tools.registry import run_checks, tool_for_item
from .changes import ChangeHandler, simulate

RISK_ORDER = ["낮음", "중간", "높음"]
APPROVAL_TTL = timedelta(hours=24)


def spec_hash(change_type: str, target: dict, params: dict, fingerprint: str) -> str:
    body = json.dumps({"change_type": change_type, "target": target, "params": params, "fingerprint": fingerprint},
                      sort_keys=True, ensure_ascii=False)
    return "sha256:" + hashlib.sha256(body.encode("utf-8")).hexdigest()


def _failing(results) -> dict:
    out = {}
    for r in results:
        bad = r.status == "fail"
        out[r.item_id] = {"status": r.status, "resources": sorted(r.resources) if bad else [],
                          "missing": sorted(_problems(r)) if bad else []}
    return out


def _problems(r) -> set[str]:
    """자원 단위로는 안 보이는 세부 위반도 센다.
    예: 1-2 '로그가 꺼진 서비스', 1-7 '알림 없는 변경 종류', 2-4 '서비스별 규칙(IAM-01/NET-01)', 2-2·2-6 '자원별 문제'."""
    f = r.facts or {}
    out = set(f.get("missing") or []) if isinstance(f.get("missing"), list) else set()
    for x in f.get("findings") or []:
        if isinstance(x, dict) and not x.get("passed", True):
            out.add(f"{x.get('rule')}:{x.get('service')}")
    if isinstance(f.get("problems"), dict):
        out |= {f"{k}:{p}" for k, v in f["problems"].items() for p in v}
    return out


def direction(inv: Inventory, handler: ChangeHandler, target: dict, params: dict) -> dict:
    """바꾸기 전·후로 관련 check 툴을 다시 돌려 비교 → improves | neutral | degrades."""
    tools = [tool_for_item(i) for i in handler.related]
    before = _failing(run_checks(inv, tools))
    after = _failing(run_checks(simulate(inv, handler, target, params), tools))
    worse, better = [], []
    for item in before:
        b, a = before[item], after[item]
        new_bad = (set(a["resources"]) - set(b["resources"])) | (set(a["missing"]) - set(b["missing"]))
        fixed = (set(b["resources"]) - set(a["resources"])) | (set(b["missing"]) - set(a["missing"]))
        if (a["status"] == "fail" and b["status"] != "fail") or new_bad:
            worse.append(item)
        elif (b["status"] == "fail" and a["status"] != "fail") or fixed:
            better.append(item)
    result = "degrades" if worse else ("improves" if better else "neutral")
    return {"direction": result, "rules_before": before, "rules_after": after, "worse": worse, "better": better}


def base_risk(kind_risk: str, dir_: str) -> str:
    """카탈로그 위험도에서 출발. 보안 저하는 항상 '높음'."""
    if dir_ == "degrades":
        return "높음"
    return kind_risk


def adjust_risk(code_risk: str, agent_risk: str | None, dir_: str) -> str:
    """에이전트 조정은 한 단계까지만. 보안 저하는 '높음' 아래로 내릴 수 없다 (8장 '에이전트의 한계')."""
    if agent_risk not in RISK_ORDER or code_risk not in RISK_ORDER:
        return code_risk
    ci, ai = RISK_ORDER.index(code_risk), RISK_ORDER.index(agent_risk)
    ai = max(ci - 1, min(ci + 1, ai))
    if dir_ == "degrades":
        ai = max(ai, RISK_ORDER.index("높음"))
    return RISK_ORDER[ai]


def requirements(risk: str, dir_: str, *, single_user: bool = True, canary: bool = False) -> dict:
    if risk == "조직":
        return {"approvals": 0, "reason_required": False, "ack_required": False, "execution": "admin_request",
                "text": "조직 정책·관리자 영역 → 관리자 요청서 초안"}
    if risk == "높음" or dir_ == "degrades":
        if single_user:      # 17장 권장안: 1인 환경의 '높음'은 실행하지 않고 대안·명령만
            return {"approvals": 1, "reason_required": True, "ack_required": True, "execution": "plan_only",
                    "text": "사유 필수"}
        return {"approvals": 2, "reason_required": True, "ack_required": True, "execution": "staged",
                "text": "사유 필수 + 2인 승인(요청자 ≠ 승인자)"}
    if risk == "중간":
        return {"approvals": 1, "reason_required": True, "ack_required": True, "execution": "canary" if canary else "staged",
                "text": "1회 승인 + 영향 확인 + 사유" + (" · 트래픽 0% 카나리 → 확인 → 전환" if canary else "")}
    return {"approvals": 1, "reason_required": False, "ack_required": True, "execution": "immediate",
            "text": "1회 승인 + '영향 범위를 확인했습니다' 체크"}


def check_decision(req: dict, decision: dict, current_hash: str, prior: list[dict], requester: str) -> str | None:
    """승인 요청이 정책에 맞는지. 맞지 않으면 사유 문자열."""
    d = decision.get("decision")
    if d not in ("approve", "reject", "hold"):
        return "결정은 approve · reject · hold 중 하나예요"
    if not str(decision.get("by") or "").strip():
        return "결정한 사람이 필요해요"
    if decision.get("spec_hash") != current_hash:
        return "검토한 내용과 지금 명세가 달라요 (spec_hash 불일치) — 화면을 새로 고쳐 다시 검토해 주세요"
    if d in ("reject", "hold"):
        return None if str(decision.get("reason") or "").strip() else "거절·보류에도 사유를 남겨 주세요"
    if req["ack_required"] and not decision.get("impact_ack"):
        return "'영향 범위를 확인했습니다'를 체크해 주세요"
    if req["reason_required"] and not str(decision.get("reason") or "").strip():
        return "이 위험도에서는 승인 사유가 필요해요"
    approved_by = {a["by"] for a in prior if a["decision"] == "approve"}
    if len(approved_by) >= 1 and req["approvals"] >= 2:
        if decision["by"] in approved_by:
            return "2차 승인은 1차 승인자와 다른 사람이 해야 해요"
        if decision["by"] == requester:
            return "2차 승인은 요청자와 다른 사람이 해야 해요"
    return None


def approval_expired(approved_at: str, now: datetime | None = None) -> bool:
    at = datetime.fromisoformat(approved_at)
    now = now or datetime.now(at.tzinfo)
    return now - at > APPROVAL_TTL
