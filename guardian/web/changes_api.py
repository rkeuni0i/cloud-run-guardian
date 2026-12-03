"""🔐 변경 요청 · 승인 · 감사 API (기획안 11장).

  POST /api/changes                      변경 요청 생성 (체크리스트 항목 ID 또는 자연어 문장) → 관리자를 거쳐 권한변경 에이전트가 검토 → 승인 대기
  GET  /api/changes?group=               요청함 (pending · in_progress · done · closed)
  GET  /api/changes/{id}                 상세 (명세 · 검토 · 영향 · 승인 기록 · 감사 기록)
  POST /api/changes/{id}/decision        승인·거절·보류 + 사유 + spec_hash + 영향 확인 + CSRF → 해당 thread 를 Command(resume) 로 재개
  GET  /api/changes/{id}/events          진행 기록 (SSE)
  GET  /api/audit                        감사 기록 + 해시 체인 검증

승인은 사람만: 승인 API 는 이 화면에서만 들어온다. 1단계(127.0.0.1)에서는 화면을 연 사람이 승인자다.
"""
from __future__ import annotations

import json
import re

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from .. import context as ctx
from ..agents.permission_change.service import ChangeError, PermissionChangeService
from .kb_api import ACTOR_RE, CHANGE_ID_RE, check_csrf

GROUPS = ("pending", "in_progress", "done", "closed")
# 실제 실행을 승인할 수 있는 역할 (본인 계정에 직접 부여된 것만 인정)
APPROVER_ROLES = {
    "*": {"roles/owner", "roles/editor"},
    "enable_firewall_logging": {"roles/compute.securityAdmin", "roles/compute.admin", "roles/compute.networkAdmin"},
    "enable_api": {"roles/serviceusage.serviceUsageAdmin"},
    "pin_image_digest": {"roles/run.admin", "roles/run.developer"},
    "set_max_instances": {"roles/run.admin", "roles/run.developer"},
    "harden_bucket": {"roles/storage.admin"},
}
ITEM_RE = re.compile(r"^[1-5]-\d{1,2}$")


class CreateIn(BaseModel):
    item_id: str | None = Field(default=None, max_length=5)
    request: str | None = Field(default=None, max_length=300)
    project: str | None = Field(default=None, max_length=30)
    thread_id: str | None = Field(default=None, max_length=64)
    demo: bool = False


class DecisionIn(BaseModel):
    decision: str = Field(pattern=r"^(approve|reject|hold)$")
    by: str = Field(default="admin", max_length=40)
    reason: str = Field(default="", max_length=500)
    spec_hash: str = Field(max_length=80)
    impact_ack: bool = False


def _summary(c: dict) -> dict:
    return {k: c.get(k) for k in ("id", "created_at", "updated_at", "project", "demo", "source", "label", "change_type",
                                   "target", "from_item", "recommended_by", "direction", "status", "status_label", "note")} | {
        "risk": ((c.get("review") or {}).get("code_risk")) or ((c.get("requirements") or {}).get("execution") == "admin_request" and "조직"),
        "requirement": (c.get("requirements") or {}).get("text")}


def register(app: FastAPI, changes: PermissionChangeService, allowed_project, *, login: bool = False,
             is_admin=lambda: True) -> None:
    """로그인 모드에서는 자기가 만든 변경 요청만 보고 승인할 수 있다 (다른 사람 요청은 '없음'으로 보임)."""

    def mine() -> str | None:
        return ctx.actor() if login else None

    def owned(cr_id: str) -> dict:
        c = changes.store.get(cr_id) if CHANGE_ID_RE.match(cr_id) else None
        if not c or (login and c["requester"] != ctx.actor()):
            raise HTTPException(404, "변경 요청이 없어요.")
        return c

    def approver_can_change(project: str, kind: str) -> tuple[bool, str]:
        """실제 실행을 승인하는 사람은 그 프로젝트에서 이 변경을 직접 할 수 있는 사람이어야 한다.
        (실행 계정의 권한을 빌려 '내 권한 밖의 변경'을 하는 권한 상승을 막음) — 본인 토큰(읽기 전용)으로 IAM 정책을 읽어 확인."""
        p = ctx.current()
        if not login or p is None:
            return True, "로컬 모드: 서버를 띄운 사람이 승인자"
        try:
            policy = p.runner_for(project)(["projects", "get-iam-policy", project]) or {}
        except Exception as e:  # noqa: BLE001
            return False, f"내 권한을 확인하지 못해 실제 실행 승인은 할 수 없어요 ({str(e)[:120]})"
        allowed = APPROVER_ROLES["*"] | APPROVER_ROLES.get(kind, set())
        me = f"user:{p.email}".lower()
        mine_roles = {b.get("role") for b in policy.get("bindings") or [] if me in [m.lower() for m in b.get("members") or []]}
        hit = sorted(mine_roles & allowed)
        if hit:
            return True, f"승인자 역할 확인: {', '.join(hit)}"
        return False, ("이 프로젝트에서 이 변경을 직접 할 수 있는 역할(소유자·편집자 또는 해당 관리자 역할)이 내 계정에 직접 "
                       "부여돼 있지 않아 실제 실행을 승인할 수 없어요. (그룹으로 받은 권한은 확인할 수 없어요)")

    @app.get("/api/changes")
    def list_changes(group: str | None = None) -> dict:
        if group and group not in GROUPS:
            raise HTTPException(400, f"group 은 {', '.join(GROUPS)} 중 하나예요.")
        ex = changes.execute
        return {"counts": changes.store.counts(requester=mine()),
                "execution": {"live": ex is not None, "projects": sorted(ex.projects) if ex is not None else []},
                "items": [_summary(c) for c in changes.list(group, requester=mine())]}

    @app.get("/api/changes/{cr_id}")
    def get_change(cr_id: str) -> dict:
        owned(cr_id)
        return changes.get(cr_id)

    @app.post("/api/changes/{cr_id}/decision")
    def decide(cr_id: str, body: DecisionIn, request: Request) -> dict:
        check_csrf(request)
        owned(cr_id)
        decision = body.model_dump()
        if body.decision == "approve":
            cr = changes.get(cr_id)
            live, _ = changes.will_execute(cr)
            if live:            # 실제로 실행되는 승인: 최근 로그인 + 승인자 권한 확인
                recent = getattr(app.state, "require_recent_auth", None)
                if recent:
                    recent()
                ok, why = approver_can_change(cr["project"], cr["change_type"])
                audit = getattr(app.state, "audit", None)
                if audit:
                    audit(ctx.actor(), "live_approval_check", {"cr": cr_id, "ok": ok, "why": why[:160]})
                if not ok:
                    raise HTTPException(403, why)
        if login:
            decision["by"] = ctx.actor()        # 결정한 사람 = 로그인한 본인 (가명 ID). 화면이 보낸 이름은 쓰지 않음
        elif not ACTOR_RE.match(body.by):
            raise HTTPException(400, "결정한 사람은 이름·역할로 적어 주세요 (이메일 X, 40자 이내).")
        try:
            return changes.decide(cr_id, decision)
        except ChangeError as e:
            raise HTTPException(409, str(e)) from e

    @app.post("/api/changes/{cr_id}/rereview")
    def rereview(cr_id: str, request: Request) -> dict:
        """[재검토] — 지금 클라우드 설정으로 다시 검토 (설정 변경 없음, 조회만). 새 내용으로 다시 승인해야 한다."""
        check_csrf(request)
        owned(cr_id)
        try:
            return changes.rereview(cr_id, ctx.actor() if login else "local")
        except ChangeError as e:
            raise HTTPException(409, str(e)) from e

    @app.post("/api/changes/{cr_id}/recheck")
    def recheck(cr_id: str, request: Request) -> dict:
        """[재검토] (실행이 끝난 요청) — 지금 설정으로 그 항목을 다시 점검 (조회만). 되돌린 뒤 다시 위반인지 확인용."""
        check_csrf(request)
        owned(cr_id)
        try:
            return changes.recheck(cr_id, ctx.actor() if login else "local")
        except ChangeError as e:
            raise HTTPException(409, str(e)) from e

    @app.post("/api/changes")
    def create(body: CreateIn, request: Request) -> dict:
        """그래프 노드·체크리스트 항목의 [개선 요청 만들기] — 관리자 에이전트를 거친다 (변경 경로 규칙)."""
        check_csrf(request)
        if body.item_id:
            if not ITEM_RE.match(body.item_id):
                raise HTTPException(400, "체크리스트 항목 번호 형식이 아니에요 (예: 1-2).")
            text = f"{body.item_id} 고쳐 줘"
        elif body.request and body.request.strip():
            text = body.request.strip()
        else:
            raise HTTPException(400, "item_id 또는 request 가 필요해요.")
        project = app.state.default_project if body.demo else allowed_project(body.project)
        thread = body.thread_id if body.thread_id and re.fullmatch(r"[0-9a-f]{32}", body.thread_id) else None
        out = app.state.agents.run(text, project, demo=body.demo, thread_id=thread)
        res = (out.get("change_results") or [{}])[-1]
        return {"answer": out.get("answer"), "mode": out.get("mode"), "requests": res.get("requests", []),
                "thread_id": out.get("thread_id")}

    @app.get("/api/changes/{cr_id}/events")
    def events(cr_id: str) -> StreamingResponse:
        owned(cr_id)

        def gen():
            for e in changes.store.audit_log(cr_id):
                yield f"data: {json.dumps({k: e[k] for k in ('at', 'actor', 'action', 'detail')}, ensure_ascii=False)}\n\n"
            c = changes.store.get(cr_id)
            yield f"data: {json.dumps({'action': 'status', 'status': c['status'], 'label': c['status_label']}, ensure_ascii=False)}\n\n"
        return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-store"})

    @app.get("/api/audit")
    def audit(cr_id: str | None = None, limit: int = 200) -> dict:
        if cr_id and not CHANGE_ID_RE.match(cr_id):
            raise HTTPException(400, "변경 요청 ID 형식이 아니에요.")
        if login:       # 전체 감사 기록은 관리자만, 일반 사용자는 자기 요청 것만
            if cr_id:
                owned(cr_id)
            elif not is_admin():
                raise HTTPException(403, "전체 감사 기록은 관리자만 볼 수 있어요.")
        return {"verify": changes.store.verify_chain(), "items": changes.store.audit_log(cr_id, max(1, min(limit, 1000)))}
