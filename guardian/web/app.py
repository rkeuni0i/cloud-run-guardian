"""FastAPI 서버 — 그래프 + 챗봇 화면.

  python -m guardian web --project <PROJECT_ID>     → http://127.0.0.1:8000

- 내 PC(127.0.0.1)에서만 열린다. 내 gcloud 로그인 권한으로 '조회'만 한다.
- 프로젝트 ID 는 gcloud projects list 에 실제로 나온 것만 받는다. 서비스 이름도 목록에 있는 것만 쓴다.
- 업로드 파일은 디스크에 저장하지 않고 메모리에서 읽는다.
- 화면 파일은 static/ 에서 제공하고, 인라인 스크립트를 막는 보안 헤더(CSP)를 붙인다.
"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Callable

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, RedirectResponse, StreamingResponse
from pydantic import BaseModel, Field

from .. import context as ctx
from ..collect import Runner, cloud_runner, collect
from ..upload import MAX_FILE_BYTES, MAX_FILES, parse_files
from .analysis import AnalysisStore, demo_snapshots, focus_answer, wants_advice
from .chat import NAME_RE, ChatEngine

from fastapi.staticfiles import StaticFiles

STATIC = Path(__file__).parent / "static"
PROJECT_RE = re.compile(r"^[a-z][a-z0-9-]{4,28}[a-z0-9]$")

SECURITY_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
        "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
    ),
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
}


class Focus(BaseModel):
    analysis_id: str = Field(max_length=64)
    rule_id: str = Field(max_length=16)
    service: str | None = Field(default=None, max_length=63)


class HistoryItem(BaseModel):
    role: str = Field(max_length=8)          # user | bot
    text: str = Field(max_length=2000)


class ChatIn(BaseModel):
    message: str = Field(default="", max_length=500)
    public: list[str] = Field(default_factory=list, max_length=50)
    project: str | None = Field(default=None, max_length=30)
    focus: Focus | None = None
    analysis_id: str | None = Field(default=None, max_length=64)
    history: list[HistoryItem] = Field(default_factory=list, max_length=12)


class ProjectIn(BaseModel):
    project: str = Field(max_length=30)
    public: list[str] = Field(default_factory=list, max_length=50)
    service: str | None = Field(default=None, max_length=63)      # 비우면 전체 서비스, 주면 그 서비스만 분석


class RerunIn(BaseModel):
    analysis_id: str = Field(max_length=64)
    public: list[str] = Field(default_factory=list, max_length=50)


class AgentIn(BaseModel):
    request: str = Field(min_length=1, max_length=500)
    project: str | None = Field(default=None, max_length=30)
    public: list[str] = Field(default_factory=list, max_length=50)
    thread_id: str | None = Field(default=None, max_length=64)
    demo: bool = False
    service: str | None = Field(default=None, max_length=63)      # "" = 전체 서비스, 이름 = 그 서비스만, 없음 = 대화의 이전 범위


THREAD_RE = re.compile(r"^[0-9a-f]{32}$")


_LLM_REASONS = {
    "401": "AI 접속 인증이 만료됐어요. 잠시 후 다시 물어봐 주세요",
    "403": "AI 사용 권한이 없어요 (관리자 확인 필요)",
    "429": "AI 호출이 많아요. 잠시 후 다시 물어봐 주세요",
}


def _llm_reason(e: Exception) -> str:
    """화면에 날것의 오류 JSON 대신 짧은 이유만 보여 준다 (자세한 내용은 서버 로그)."""
    msg = str(e)
    m = re.search(r"Vertex AI 오류 (\d{3})", msg)
    if m:
        return _LLM_REASONS.get(m.group(1), f"AI 오류 {m.group(1)}")
    return msg.splitlines()[0][:100] if msg else type(e).__name__


def _clean_public(items) -> set[str]:
    return {p for p in items if isinstance(p, str) and NAME_RE.match(p)}


class ScopedAnalysisStore:
    """사용자마다 따로 둔 분석 결과 보관함. 다른 사람의 분석 ID 로는 열 수 없다."""

    def __init__(self):
        self._stores: dict[str, AnalysisStore] = {}

    def _mine(self) -> AnalysisStore:
        return self._stores.setdefault(ctx.scope_key(), AnalysisStore())

    def __getattr__(self, name):
        return getattr(self._mine(), name)

    def drop(self, key: str) -> int:
        s = self._stores.pop(key, None)
        return len(getattr(s, "_items", {}) or {}) if s else 0


def create_app(project: str, runner: Runner | None = None,
               runner_factory: Callable[[str], Runner] | None = None, llm=None, qa=None,
               kb_admin: bool = True, changes=None, auth=None, accounts=None, executor=None,
               demo_only: bool = False, secure_cookies: bool = False,
               public_origin: str | None = None) -> FastAPI:
    """runner / runner_factory: 테스트에서 가짜 gcloud 를 끼우기 위한 자리.
    llm: VertexGemini (없으면 규칙 기반 챗봇만 사용).
    qa: 지식 답변 에이전트(QAService). 없으면 llm 으로 만든다 (llm 도 없으면 지식베이스만 쓰는 모드).
    kb_admin: 로컬 모드(로그인 없음)에서 화면을 연 사람이 관리자인지.
    auth: AuthConfig — 주면 Google 로그인 필수 · 사용자 본인 권한으로 조회 · 관리자는 이메일 목록으로.
    demo_only: 공개 데모 — 방문자별 익명 분리, 데모 데이터로만 조회, 계정·관리자·업로드 경로 닫음 (demo_mode.py).
    public_origin: 공개 주소의 origin (예: http://127.0.0.1:8765) — Host 를 바꾸는 프록시 뒤에서 CSRF Origin 확인용."""
    base_factory = runner_factory or ((lambda p: runner) if runner else cloud_runner)
    login = auth is not None
    if demo_only:
        if login or executor is not None:
            raise ValueError("공개 데모는 로그인·실제 실행 없이만 켤 수 있어요.")
        kb_admin = False

    def factory(p: str) -> Runner:
        """로그인했으면 그 사람 토큰으로 (읽기 전용 범위), 아니면 서버의 gcloud 로."""
        pr = ctx.current()
        if pr is not None and pr.runner_for is not None:
            return pr.runner_for(p)
        if login:
            raise RuntimeError("로그인한 사용자의 Google 권한이 없어요. 다시 로그인해 주세요.")
        return base_factory(p)

    def is_admin() -> bool:
        pr = ctx.current()
        return bool(pr and pr.is_admin) if login else kb_admin

    from .. import __version__
    app = FastAPI(title="Cloud Run Guardian", version=__version__, docs_url=None, redoc_url=None, openapi_url=None)
    store = ScopedAnalysisStore()
    engines: dict[tuple[str, str], ChatEngine] = {}
    projects_caches: dict[str, dict] = {}

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        for k, v in SECURITY_HEADERS.items():
            response.headers.setdefault(k, v)
        if request.url.path.startswith("/static/"):
            response.headers["Cache-Control"] = "no-cache"      # 화면 파일을 고치면 바로 반영 (ETag 로 바뀐 것만 다시 받음)
        return response

    app.mount("/static", StaticFiles(directory=STATIC), name="static")

    # ------------------------------------------------------------ 도우미
    def projects_cache() -> dict:
        return projects_caches.setdefault(ctx.scope_key(), {"at": 0.0, "items": None})

    def list_projects() -> list[dict]:
        cache = projects_cache()
        if cache["items"] is None or time.time() - cache["at"] > 300:
            items = factory(project)(["projects", "list"]) or []
            cache["items"] = [{"id": p["projectId"], "name": p.get("name", p["projectId"])}
                              for p in items if PROJECT_RE.match(p.get("projectId", ""))]
            cache["at"] = time.time()
        return cache["items"]

    def default_project() -> str:
        """로컬 모드: 서버를 켤 때 고른 프로젝트. 로그인 모드: 그 사람이 볼 수 있는 프로젝트 중 하나."""
        if not login:
            return project
        try:
            ids = [x["id"] for x in list_projects()]
        except RuntimeError:
            return project
        return project if project in ids or not ids else ids[0]

    def allowed_project(p: str | None) -> str:
        p = p or default_project()
        if p == project and not login:
            return p
        if not PROJECT_RE.match(p) or p not in {x["id"] for x in list_projects()}:
            raise HTTPException(400, "접근할 수 있는 프로젝트 목록에 없는 ID예요.")
        return p

    def engine_for(p: str) -> ChatEngine:
        key = (ctx.scope_key(), p)
        if key not in engines:
            engines[key] = ChatEngine(p, lambda args, _p=p: factory(_p)(args), qa=lambda q: app.state.qa.ask(q))
        return engines[key]

    def gcloud_error(e: Exception) -> HTTPException:
        msg = str(e)
        if login and re.search(r"scope|access scopes", msg, re.I):
            return HTTPException(502, "Google 에서 받은 읽기 권한 범위로는 이 정보를 조회할 수 없어요. 로그아웃 후 다시 로그인하면서 "
                                      "요청한 '보기' 권한에 모두 동의해 주세요.")
        hint = "로그아웃 후 다시 로그인해 보세요" if login else "터미널에서 `gcloud auth login` 후 다시 시도하거나 데모를 이용해 보세요"
        return HTTPException(502, f"Google Cloud 조회 실패: {msg}. {hint}.")

    def run_project_analysis(p: str, public: set[str], service: str | None = None):
        got = collect(p, factory(p), only=service)
        if got.warnings and not got.snapshots:
            raise RuntimeError(got.warnings[0])
        return store.add("project", f"{p} · {service}" if service else p, p, got.snapshots, public,
                         warnings=got.warnings, stats={"services": len(got.snapshots)})

    services_cache: dict[tuple[str, str], tuple[float, list[dict]]] = {}

    def list_project_services(p: str) -> list[dict]:
        """서비스 고르기 목록 (사용자·프로젝트별 2분 캐시)."""
        from ..collect import list_services
        key = (ctx.scope_key(), p)
        hit = services_cache.get(key)
        if hit and time.time() - hit[0] < 120:
            return hit[1]
        items = list_services(p, factory(p))
        services_cache[key] = (time.time(), items)
        return items

    def resolve_for_llm(p: str | None) -> str:
        try:
            return allowed_project(p)
        except HTTPException as e:
            raise RuntimeError(str(e.detail)) from e

    # ------------------------------------------------------------ 📚 지식 답변 에이전트
    from . import kb_api
    if qa is None:
        from ..agents.llm import GeminiText
        from ..agents.qa.service import QAService
        known_projects = lambda: [project, *[x["id"] for x in (projects_cache()["items"] or [])]]  # noqa: E731 — 캐시만 (gcloud 호출 없음)
        qa = QAService(llm=GeminiText(llm) if llm is not None and hasattr(llm, "post") else None,
                       projects=[project], extra_terms=kb_api.make_extra_terms(store, known_projects))
    kb_api.register(app, qa, store, is_admin=is_admin, login=login)
    app.state.qa = qa

    agent = None
    if llm is not None:
        from .llm import GuardianAgent
        agent = GuardianAgent(llm, store, run_project_analysis, resolve_for_llm, qa=qa)

    # ------------------------------------------------------------ 🧭 관리자 에이전트 (5대 위험 · 계층형 LangGraph)
    from ..agents.permission_change.service import PermissionChangeService
    from ..agents.service import AgentService
    from . import changes_api
    agent_llm = getattr(qa, "llm", None)
    if changes is None:
        changes = PermissionChangeService(factory, llm=agent_llm, execute=executor)
    app.state.changes = changes
    if not demo_only and getattr(changes.store, "db_path", None):
        from .. import llm_usage            # LLM 호출 기록을 같은 DB 에 (llm_calls 표, 90일 보관)
        llm_usage.USAGE.attach_db(changes.store.db_path)
    app.state.default_project = project
    app.state.public_origin = public_origin
    app.state.agents = AgentService(factory, llm=agent_llm, qa=qa, changes=changes)
    # 공개 데모도 방문자(익명 ID)별로 자기 변경 요청만 보이게 로그인 모드처럼 나눈다
    changes_api.register(app, changes, allowed_project, login=login or demo_only, is_admin=is_admin)

    # ------------------------------------------------------------ 로그인 · 관리자 · 탈퇴
    from . import auth_api
    auth_service = None
    if login:
        from .accounts import AccountStore
        accounts = accounts or AccountStore()
        auth_service = auth_api.AuthService(auth, accounts)
    app.state.auth = auth_service
    app.state.audit = lambda actor, action, detail: changes.store.audit(actor, action, None, detail)

    def erase_user(user_id: str) -> dict:
        """탈퇴 = 그 사용자의 모든 기록을 실제로 파기 (숨기기 아님). 어디서 무엇을 지웠는지 돌려준다."""
        report = {"account": accounts.delete(user_id) if accounts else 0}
        report |= changes.erase_actor(user_id)
        if app.state.qa.store is not None:
            report |= app.state.qa.store.erase_actor(user_id)
        report["agent_threads"] = app.state.agents.forget(user_id)
        report["analyses"] = store.drop(user_id)
        mine = [k for k in engines if k[0] == user_id]
        for k in mine:
            engines.pop(k, None)
        report["chat_engines"] = len(mine)
        report["project_cache"] = int(projects_caches.pop(user_id, None) is not None)
        svc_keys = [k for k in services_cache if k[0] == user_id]
        for k in svc_keys:
            services_cache.pop(k, None)
        report["services_cache"] = len(svc_keys)
        report["sessions"] = 0
        if auth_service:
            for s in auth_service.sessions.delete_user(user_id):
                auth.oauth.revoke(s.token)
                report["sessions"] += 1
        if accounts:
            accounts.checkpoint()
        changes.store.audit("system", "account_deleted", None, {"user": user_id, "erased": report})
        return report

    def admin_extra() -> dict:
        from .accounts import POLICY_VERSION
        from .auth import SCOPES, legal_values
        legal = legal_values()
        missing = [k for k, v in legal.items() if v.startswith("[")]
        chain = changes.store.verify_chain()
        return {"candidates": app.state.qa.store.counts() if app.state.qa.store is not None else None,
                "kb_entries": len(app.state.qa.kb.active),
                "settings": {
                    "login": login,
                    "admins": len(auth.admins) if login else None,
                    "scopes": [s.rsplit("/", 1)[-1] for s in SCOPES] if login else None,
                    "llm": {"enabled": llm is not None, "model": getattr(llm, "model", None),
                            "location": getattr(llm, "location", None)},
                    "web_search": app.state.qa.deps.searcher is not None,
                    "policy_version": POLICY_VERSION,
                    "legal_missing": missing,           # 처리방침에 '[입력 필요]' 로 보이는 항목
                    "audit_ok": chain["ok"], "audit_rows": chain["rows"],
                    "execution": {"live": changes.execute is not None,
                                  "projects": sorted(changes.execute.projects) if changes.execute is not None else [],
                                  "ready": {p: changes.execute.ready(p)[0] for p in changes.execute.projects}
                                  if changes.execute is not None and hasattr(changes.execute, "ready") else {}}}}

    if login:      # 관리자 목록이 바뀌면 감사 기록에 남긴다 (이메일 대신 목록의 해시만)
        import hashlib
        digest = hashlib.sha256(",".join(sorted(auth.admins)).encode("utf-8")).hexdigest()[:16]
        last = next((e for e in reversed(changes.store.audit_log(limit=1000)) if e["action"] == "admin_config"), None)
        if not last or (last.get("detail") or {}).get("admins_hash") != digest:
            changes.store.audit("system", "admin_config", None, {"admins": len(auth.admins), "admins_hash": digest,
                                                                 "changed": last is not None})

    auth_api.register(app, auth=auth_service, accounts=accounts, erase_user=erase_user,
                      local_admin=kb_admin, extra_summary=admin_extra)
    if auth_service:
        app.add_middleware(auth_api.AuthMiddleware, auth=auth_service)
    if demo_only:
        from .demo_mode import DemoGate
        app.add_middleware(DemoGate, secure_cookie=secure_cookies)

    @app.post("/api/agent/run")
    def agent_run(body: AgentIn, request: Request) -> StreamingResponse:
        """진행 상황을 SSE 로 흘려보내고 마지막에 결과를 보낸다 (설정 변경 없음)."""
        kb_api.check_csrf(request)
        p = project if body.demo else allowed_project(body.project)
        thread = body.thread_id if body.thread_id and THREAD_RE.match(body.thread_id) else None
        if body.service and not NAME_RE.match(body.service):
            raise HTTPException(400, "서비스 이름 형식이 아니에요.")
        service = "" if body.demo else body.service

        def events():
            try:
                for ev in app.state.agents.stream(body.request, p, public=_clean_public(body.public),
                                                  thread_id=thread, demo=body.demo, service=service):
                    yield f"data: {json.dumps(ev, ensure_ascii=False)}\n\n"
            except Exception as e:  # noqa: BLE001 — 스트림 안의 오류도 화면에 알린다
                yield f"data: {json.dumps({'type': 'error', 'text': f'에이전트 실행 실패: {str(e)[:200]}'}, ensure_ascii=False)}\n\n"

        return StreamingResponse(events(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})

    # ------------------------------------------------------------ 화면
    @app.get("/")
    def index():
        # 로그인 모드의 관리자는 서비스 운영(지식베이스·회원·감사 기록)만 맡는다 → 점검 화면 대신 관리자 화면으로.
        # (클라우드 점검·변경 승인은 프로젝트 역할이 있는 사용자 계정이 한다. 로컬 모드는 그대로 점검 화면.)
        pr = ctx.current()
        if login and pr is not None and pr.is_admin:
            return RedirectResponse("/admin", status_code=303, headers={"Cache-Control": "no-store"})
        # no-store: 브라우저가 예전 화면을 서버에 묻지 않고 다시 쓰면 관리자 이동·로그인 확인이 건너뛰어진다
        return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-store"})

    @app.get("/api/info")
    def info() -> dict:
        pr = ctx.current()
        return {"project": project, "readonly": True, "rules": 5, "demo_only": demo_only,
                "upload_limits": {"files": MAX_FILES, "file_bytes": MAX_FILE_BYTES},
                "llm": {"enabled": llm is not None, "model": getattr(llm, "model", None)},
                "user": {"login": login, "email": pr.email if pr else None, "is_admin": is_admin()},
                "kb": {"entries": len(app.state.qa.kb.active), "admin": is_admin(),
                       "web_search": app.state.qa.deps.searcher is not None}}

    @app.get("/api/projects")
    def projects() -> dict:
        try:
            items = list_projects()
        except RuntimeError as e:
            raise gcloud_error(e) from e
        if not login and project not in {x["id"] for x in items}:
            items = [{"id": project, "name": project}, *items]
        return {"default": default_project(), "items": items}

    # ------------------------------------------------------------ 분석
    @app.post("/api/analyze/project")
    def analyze_project(body: ProjectIn) -> dict:
        p = allowed_project(body.project)
        service = body.service if body.service and NAME_RE.match(body.service) else None
        try:
            a = run_project_analysis(p, _clean_public(body.public), service)
        except RuntimeError as e:
            raise gcloud_error(e) from e
        return a.payload()

    @app.get("/api/services")
    def project_services(project: str | None = None) -> dict:
        p = allowed_project(project)
        try:
            return {"project": p, "items": list_project_services(p)}
        except RuntimeError as e:
            raise gcloud_error(e) from e

    @app.post("/api/analyze/upload")
    async def analyze_upload(files: list[UploadFile] = File(...), paths: list[str] = Form(default=[]),
                             public: str = Form(default="")) -> dict:
        if len(files) > MAX_FILES * 3:
            raise HTTPException(413, "파일이 너무 많아요.")
        items: list[tuple[str, bytes]] = []
        for i, f in enumerate(files):
            name = paths[i] if i < len(paths) and paths[i] else (f.filename or f"file{i}")
            data = await f.read(MAX_FILE_BYTES + 1)
            items.append((name[:300], data))
        result = parse_files(items)
        top = items[0][0].replace("\\", "/").split("/")[0] if items else "업로드"
        a = store.add("upload", f"폴더 · {top}", "<PROJECT>", result.snapshots,
                      _clean_public(public.split(",")), iam_unknown=result.iam_unknown,
                      warnings=result.warnings, stats=result.stats)
        return a.payload()

    @app.post("/api/analyze/demo")
    def analyze_demo(body: RerunIn | None = None) -> dict:
        a = store.add("demo", f"데모 · {project}", project, demo_snapshots(),
                      _clean_public(body.public if body else []))
        return a.payload()

    @app.post("/api/analyze/rerun")
    def rerun(body: RerunIn) -> dict:
        a = store.get(body.analysis_id)
        if not a:
            raise HTTPException(404, "분석 결과가 만료됐어요. 다시 분석해 주세요.")
        a.evaluate(_clean_public(body.public))
        return a.payload()

    # ------------------------------------------------------------ 챗봇
    @app.post("/api/chat")
    def chat(body: ChatIn) -> dict:
        public = _clean_public(body.public)
        if agent is not None:
            try:
                p = allowed_project(body.project) if body.project else default_project()
            except HTTPException:
                p = project
            try:
                focus = body.focus.model_dump() if body.focus else None
                analysis_id = body.analysis_id or (body.focus.analysis_id if body.focus else None)
                return {"messages": agent.handle(body.message, [h.model_dump() for h in body.history],
                                                 project=p, analysis_id=analysis_id, focus=focus, public=public),
                        "engine": "llm"}
            except Exception as e:  # LLM 실패 → 규칙 기반으로 자동 전환
                note = {"type": "error", "text": f"Gemini 응답을 받지 못해 규칙 기반 답변으로 대신할게요. ({_llm_reason(e)})"}
                fallback = _rule_based(body, public)
                return {"messages": [note, *fallback], "engine": "rules"}
        return {"messages": _rule_based(body, public), "engine": "rules"}

    def _rule_based(body: ChatIn, public: set[str]) -> list[dict]:
        if body.focus:
            a = store.get(body.focus.analysis_id)
            if a and wants_advice(body.message):
                return focus_answer(a, body.focus.rule_id.upper(), body.focus.service, body.message)
        try:
            p = allowed_project(body.project)
        except HTTPException as e:
            return [{"type": "error", "text": e.detail}]
        return engine_for(p).handle(body.message, public)

    return app
