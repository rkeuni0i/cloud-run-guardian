"""📚 지식 답변 · 지식베이스 · 지식 후보 API (기획안 11장).

  POST /api/qa/ask                         질문 (+ 선택: 그래프에서 고른 점검 결과 맥락) → 답변·출처·후보 ID
  GET  /api/kb/entries · /api/kb/entries/{id}   지식베이스 목록·항목 보기
  GET  /api/kb/candidates?status=          지식 후보 목록 (질문 횟수 많은 순)
  GET  /api/kb/candidates/{id}             후보 상세 + 결정 기록
  POST /api/kb/candidates                  '관리자에게 질문 남기기' (CSRF)
  POST /api/kb/candidates/{id}/decision    관리자 전용: 승인·수정 후 승인·보류·거절 (CSRF)
  GET  /api/csrf                           CSRF 토큰 발급 (SameSite=Strict 쿠키 + 같은 값을 헤더로)

1단계(내 PC, 127.0.0.1)에서는 이 화면을 연 사람이 곧 관리자다. 다중 사용자 단계(Phase 7)에서는
IAP 로그인 + 역할 확인으로 바꾼다 (kb_admin=False 면 결정 API 는 403).
"""
from __future__ import annotations

import hmac
import json
import re
import secrets
from pathlib import Path
from typing import Callable

from fastapi import FastAPI, HTTPException, Request, Response
from pydantic import BaseModel, Field

from .. import context as ctx
from ..agents.qa.candidates import CandidateError
from ..agents.qa.service import QAService
from ..kb import CATEGORIES, RISK_AREAS
from ..knowledge import KNOWLEDGE
from .analysis import AnalysisStore

CSRF_COOKIE = "guardian_csrf"
CSRF_HEADER = "x-csrf-token"
ACTOR_RE = re.compile(r"^[\w가-힣 .\-]{1,40}$")
ENTRY_ID_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
CAND_ID_RE = re.compile(r"^KC-\d{8}-\d{4}$")
CHANGE_ID_RE = re.compile(r"^CR-\d{8}-\d{4}$")


class FindingContext(BaseModel):
    analysis_id: str = Field(max_length=64)
    rule_id: str = Field(max_length=16)
    service: str | None = Field(default=None, max_length=63)


class AskIn(BaseModel):
    question: str = Field(min_length=1, max_length=500)
    finding: FindingContext | None = None        # 그래프·검토 카드에서 "이 항목은 무슨 뜻이야?"
    change_id: str | None = Field(default=None, max_length=20)   # 승인 화면에서 "이 변경에 대해 묻기"


class LeaveIn(BaseModel):
    question: str = Field(min_length=2, max_length=500)


class SourceIn(BaseModel):
    title: str = Field(default="", max_length=200)
    url: str = Field(max_length=500, pattern=r"^https://")


class EditsIn(BaseModel):
    id: str | None = Field(default=None, max_length=60)
    title: str | None = Field(default=None, max_length=120)
    questions: list[str] | None = Field(default=None, max_length=8)
    answer: str | None = Field(default=None, max_length=8000)
    risk_area: str | None = Field(default=None, max_length=20)
    tags: list[str] | None = Field(default=None, max_length=10)
    sources: list[SourceIn] | None = Field(default=None, max_length=10)


class PreviewIn(BaseModel):
    edits: "EditsIn | None" = None


class DecisionIn(BaseModel):
    decision: str = Field(pattern=r"^(approve|approve_edited|hold|reject)$")
    actor: str = Field(default="관리자", max_length=40)      # 로그인 모드에서는 무시하고 '관리자'로 기록
    reason: str = Field(default="", max_length=500)
    edits: EditsIn | None = None


def finding_summary(store: AnalysisStore, f: FindingContext) -> dict | None:
    """그래프에서 고른 점검 결과 → 지식 답변 에이전트에 넘길 맥락 (Review 요약 자리)."""
    a = store.get(f.analysis_id)
    rule = f.rule_id.upper()
    k = KNOWLEDGE.get(rule)
    if not a or not k:
        return None
    lines = [f"사용자가 보고 있는 점검 결과: 규칙 {rule} ({k['plain_title']})"]
    pair = a.find(rule, f.service) if f.service else None
    if pair:
        finding, _ = pair
        lines.append(f"대상 서비스: {f.service} · 결과: {'통과' if finding.passed else '위반'} "
                     f"({finding.severity.value}) · 근거: {finding.evidence}")
    return {"type": "finding", "rule_id": rule, "service": f.service, "summary": "\n".join(lines),
            "topic": f"{rule} {k['plain_title']}"}       # 검색 보조어 (서비스 이름은 넣지 않음)


def check_csrf(request: Request) -> None:
    """상태를 바꾸는 요청(승인·결정·질문 남기기)은 CSRF 토큰(쿠키 = 헤더)과 Origin 을 확인한다."""
    cookie = request.cookies.get(CSRF_COOKIE, "")
    header = request.headers.get(CSRF_HEADER, "")
    if not cookie or not header or not hmac.compare_digest(cookie, header):
        raise HTTPException(403, "CSRF 토큰이 없거나 맞지 않아요. 화면을 새로 고침해 주세요.")
    origin = request.headers.get("origin")
    if origin and not same_site(request, origin):
        raise HTTPException(403, "다른 사이트에서 온 요청은 받지 않아요.")


def same_site(request: Request, origin: str) -> bool:
    """Origin 이 이 앱인지: 요청 Host 와 같거나, 설정한 공개 주소(--public-url)와 같으면.
    `gcloud run services proxy` 처럼 Host 를 run.app 주소로 바꿔 전달하는 프록시 뒤에서는
    브라우저 Origin(127.0.0.1:포트)이 Host 와 달라지므로 공개 주소로 맞춰 본다."""
    if origin.split("://", 1)[-1] == request.headers.get("host", ""):
        return True
    public = getattr(request.app.state, "public_origin", None)
    return bool(public) and origin.rstrip("/") == public


def change_context(changes, change_id: str) -> dict | None:
    """승인 화면의 "이거 바꾸면 뭐가 달라져?" → 변경 요청 내용을 지식 답변 에이전트에 맥락으로."""
    cr = changes.get(change_id) if changes else None
    if not cr or not cr.get("preview"):
        return None
    pv, rv = cr["preview"], cr.get("review") or {}
    meta = None
    if cr.get("from_item"):
        from ..agents.checklist import lookup_checklist
        meta = lookup_checklist(cr["from_item"])
    return {"type": "change", "change_id": cr["id"], "topic": f"{cr.get('label') or ''} {meta['title'] if meta else ''}".strip(),
            "kb_id": meta["kb_id"] if meta else None,
            "summary": (f"승인 대기 중인 변경 요청 {cr['id']}: {cr.get('label')}\n"
                        f"바뀌는 것: {json.dumps(pv.get('from'), ensure_ascii=False)} → {json.dumps(pv.get('to'), ensure_ascii=False)}\n"
                        f"보안 방향: {rv.get('direction_label', '')} · 영향: {' / '.join(pv.get('impacts') or [])} · 비용: {pv.get('cost', '')}")[:1500]}


def register(app: FastAPI, qa: QAService, store: AnalysisStore, *, is_admin: Callable[[], bool] = lambda: True,
             login: bool = False) -> None:
    def require_admin() -> None:
        if not is_admin():
            raise HTTPException(403, "지식 후보는 관리자만 볼 수 있어요.")

    @app.get("/api/csrf")
    def csrf(request: Request, response: Response) -> dict:
        token = request.cookies.get(CSRF_COOKIE) or secrets.token_urlsafe(32)
        response.set_cookie(CSRF_COOKIE, token, httponly=True, samesite="strict", secure=False, path="/")
        return {"token": token}

    # ------------------------------------------------------------ 질문
    @app.post("/api/qa/ask")
    def ask(body: AskIn, request: Request) -> dict:
        check_csrf(request)
        context = finding_summary(store, body.finding) if body.finding else None
        if body.change_id and CHANGE_ID_RE.match(body.change_id):
            changes = getattr(app.state, "changes", None)
            cr = changes.store.get(body.change_id) if changes else None
            # 로그인 모드: 내가 만든 변경 요청만 맥락으로 (다른 사람 요청 내용이 답변에 섞이지 않게)
            if cr and (not login or cr.get("requester") == ctx.actor()):
                context = change_context(changes, body.change_id) or context
        out = qa.ask(body.question, context)
        out.pop("hits", None)       # 화면에는 필요 없음 (CLI·테스트용)
        return out

    # ------------------------------------------------------------ 지식베이스 보기
    def review_pending() -> dict[str, str]:
        """kb.yaml 의 review_pending: UI 확정 등 이유로 고치기를 미뤄 둔 항목 {id: 메모}."""
        out = {}
        for x in qa.kb.config.get("review_pending") or []:
            if isinstance(x, dict) and x.get("id"):
                out[str(x["id"])] = str(x.get("note") or "")
        return out

    @app.get("/api/kb/entries")
    def entries(category: str | None = None) -> dict:
        items = [e for e in qa.kb.active if not category or e.category == category]
        usage = qa.store.usage() if (qa.store is not None and is_admin()) else {}
        pending = review_pending()
        return {"categories": CATEGORIES, "risk_areas": RISK_AREAS, "total": len(qa.kb.active),
                "items": [{"id": e.id, "title": e.title, "category": e.category, "risk_area": e.risk_area,
                           "version": e.version, "summary": e.summary[:160], "questions": list(e.questions),
                           "hits": (usage.get(e.id) or {}).get("hits", 0), "last_hit": (usage.get(e.id) or {}).get("last_at"),
                           "review_note": pending.get(e.id)} for e in items]}

    @app.get("/api/kb/validate")
    def kb_validate() -> dict:
        """지식베이스 파일 전체 검증 결과 (파일을 손으로 고친 뒤 형식 오류 확인)."""
        if login:
            require_admin()
        from ..kb import load as kb_load, validate as kb_validate_all
        kb = kb_load(qa.kb_root)
        issues = kb_validate_all(kb)
        return {"entries": len(kb.entries), "errors": sum(i.level == "error" for i in issues),
                "warnings": sum(i.level != "error" for i in issues),
                "items": [{"level": i.level, "where": i.where, "message": i.message} for i in issues][:200],
                "review_pending": review_pending()}

    @app.get("/api/kb/entries/{entry_id}")
    def entry(entry_id: str) -> dict:
        e = qa.kb.get(entry_id) if ENTRY_ID_RE.match(entry_id) else None
        if not e:
            raise HTTPException(404, "지식베이스 항목이 없어요.")
        file = None
        if getattr(e, "path", None):
            try:
                file = "knowledge_base/" + Path(e.path).resolve().relative_to(Path(qa.kb_root).resolve()).as_posix()
            except ValueError:
                file = None
        return e.meta() | {"answer": e.answer, "file": file}

    # ------------------------------------------------------------ 지식 후보
    @app.get("/api/kb/candidates")
    def candidates(status: str | None = None) -> dict:
        if status and status not in ("pending", "held", "approved", "rejected"):
            raise HTTPException(400, "status 는 pending · held · approved · rejected 중 하나예요.")
        if login:
            require_admin()       # 다른 사용자가 남긴 질문이 모여 있으므로 관리자만
        return {"counts": qa.store.counts(), "admin": is_admin(),
                "items": [c.to_dict() for c in qa.store.list(status)]}

    @app.get("/api/kb/candidates/{cid}")
    def candidate(cid: str) -> dict:
        if login:
            require_admin()
        c = qa.store.get(cid) if CAND_ID_RE.match(cid) else None
        if not c:
            raise HTTPException(404, "지식 후보가 없어요.")
        return c.to_dict() | {"events": qa.store.events(cid)}

    @app.post("/api/kb/candidates")
    def leave_question(body: LeaveIn, request: Request) -> dict:
        check_csrf(request)
        c = qa.leave_question(body.question)
        return {"candidate_id": c.id, "ask_count": c.ask_count}

    @app.post("/api/kb/candidates/{cid}/preview")
    def preview(cid: str, body: PreviewIn, request: Request) -> dict:
        """승인하면 만들어질 지식베이스 항목과 검증 결과 (파일은 쓰지 않음)."""
        check_csrf(request)
        if not is_admin():
            raise HTTPException(403, "지식 후보는 관리자만 볼 수 있어요.")
        if not CAND_ID_RE.match(cid):
            raise HTTPException(404, "지식 후보가 없어요.")
        try:
            return qa.preview(cid, body.edits.model_dump(exclude_none=True) if body.edits else None)
        except CandidateError as e:
            raise HTTPException(400, {"message": str(e), "issues": e.issues}) from e

    @app.post("/api/kb/candidates/{cid}/decision")
    def decide(cid: str, body: DecisionIn, request: Request) -> dict:
        check_csrf(request)
        if not is_admin():
            raise HTTPException(403, "지식 후보는 관리자만 결정할 수 있어요.")
        if not CAND_ID_RE.match(cid):
            raise HTTPException(404, "지식 후보가 없어요.")
        recent = getattr(app.state, "require_recent_auth", None)
        if recent:
            recent()            # 지식베이스에 바로 반영되는 결정 → 최근 로그인 확인
        # 로그인 모드: 결정한 사람은 화면이 보낸 이름이 아니라 로그인한 관리자. 파일에는 역할 이름, 누구인지는 감사 기록(가명 번호)에
        actor = "관리자" if login else body.actor
        if not ACTOR_RE.match(actor):
            raise HTTPException(400, "결정한 사람은 이름·역할로 적어 주세요 (이메일 X, 40자 이내).")
        edits = body.edits.model_dump(exclude_none=True) if body.edits else None
        try:
            c = qa.decide(cid, body.decision, actor, reason=body.reason, edits=edits)
        except CandidateError as e:
            raise HTTPException(400, {"message": str(e), "issues": e.issues}) from e
        audit = getattr(app.state, "audit", None)
        if login and audit:     # 지식베이스 파일에는 역할 이름만, 누가 결정했는지는 감사 기록에 가명 번호로
            audit(ctx.actor("admin"), "kb_decision", {"candidate": cid, "decision": body.decision, "entry": c.entry_id})
        return c.to_dict()


def make_extra_terms(store: AnalysisStore, project_ids: Callable[[], list[str]]):
    """웹 검색 전에 지울 이름: (화면에 열린 분석의 서비스 이름, 알고 있는 프로젝트 ID)."""
    def terms() -> tuple[list[str], list[str]]:
        try:
            projects = list(project_ids())
        except Exception:  # noqa: BLE001 — 목록을 못 읽어도 질문 답변은 계속
            projects = []
        return store.service_names(), projects
    return terms
