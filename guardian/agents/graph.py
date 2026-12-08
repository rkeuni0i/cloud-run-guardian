"""관리자 중심 계층 그래프 ① (기획안 3장 Supervisor 패턴, 17장 권장안: StateGraph 로 직접 구성).

    START → supervisor ─(조건부)→ visibility_agent · misconfig_agent · access_agent · workload_agent · compliance_agent
                │                  (전체 점검이면 Send 로 동시에)                                     │
                ├─(설명 요청)→ qa_agent ──────────────────────────────────────────────────────────────┤
                ├─(개선 요청)→ permission_change_agent (Phase 4 전까지는 초안만 돌려줌) ────────────────┤
                └─(끝)→ END                       하위 에이전트는 끝나면 항상 supervisor 로 (고정 엣지)

안전장치 (기획안 10장 '계층 구조에서 오는 장치'):
  - 툴 격리: supervisor 는 collect_inventory·체크리스트 조회만, 위험 담당은 자기 영역 check 툴만 (registry).
  - 경로 고정: 하위 → 하위 엣지는 없다. 위험 담당이 권한변경을 직접 부를 수 없다.
  - 변경 경로 규칙: 권한변경으로 가는 것은 사용자 문장에 개선 의사가 코드 규칙으로 확인된 경우뿐 (routing.py).
  - 반복 상한: 관리자 차례 수(max_turns) + LangGraph recursion_limit.
  - 문맥 최소화: 위험 담당에는 Task(영역·항목·inventory_ref·사용자 맥락)만 준다. 대화 전체는 주지 않는다.
"""
from __future__ import annotations

import re
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Callable

from langgraph.config import get_stream_writer
from langgraph.graph import END, START, StateGraph
from langgraph.types import Send

from .. import context as ctx
from ..collect import Runner
from ..tools.base import AREA_AGENT, AREAS
from ..tools.inventory import Inventory, collect_inventory
from ..tools.registry import sections_for, select_tools
from .checklist import lookup_checklist
from .llm import TextLLM
from .risk import AREA_SPECS, build_risk_agent
from .state import GuardianState, Task
from .supervisor.aggregate import aggregate
from .supervisor.report import compose_answer
from .supervisor.routing import interpret

MAX_TURNS = 12
RECURSION_LIMIT = 40
INVENTORY_CACHE_SECONDS = 180      # 같은 사람·프로젝트·범위의 자원 수집은 3분 동안 다시 씀 (데모·반복 점검 속도)
SUB_AGENTS = (*AREA_AGENT.values(), "qa_agent", "permission_change_agent")

HELP = ("저는 관리자 에이전트예요. 이렇게 말해 보세요:\n"
        "• '5대 위험 전체 점검해 줘' — 5개 담당 에이전트가 체크리스트 31개 항목을 동시에 점검\n"
        "• '액세스 쪽만 봐 줘', '로그 설정 괜찮아?' — 해당 담당만\n"
        "• 'TLS가 뭐야?' — 지식 답변 에이전트\n"
        "• '1-2 고쳐 줘' — 변경 요청 초안 (실제 변경은 권한변경 에이전트 + 사람 승인, Phase 4 이후)")


def emit(event: dict) -> None:
    """진행 상황 (웹 화면 스트리밍용). 스트리밍 중이 아니면 아무것도 하지 않는다."""
    try:
        get_stream_writer()(event)
    except Exception:  # noqa: BLE001, S110 — 스트리밍 중이 아니면 보낼 곳이 없음
        pass


class InventoryStore:
    """Inventory 는 상태에 넣지 않고 ID 로 가리킨다 (메모리 보관, 최근 10개)."""

    def __init__(self, keep: int = 10):
        self.keep = keep
        self._items: OrderedDict[str, Inventory] = OrderedDict()
        self._lock = threading.Lock()

    def put(self, inv: Inventory) -> str:
        with self._lock:
            self._items[inv.id] = inv
            while len(self._items) > self.keep:
                self._items.popitem(last=False)
        return inv.id

    def get(self, ref: str) -> Inventory:
        inv = self._items.get(ref)
        if inv is None:
            raise KeyError(f"Inventory {ref} 가 만료됐습니다")
        return inv


@dataclass
class GuardianDeps:
    runner_for: Callable[[str], Runner]            # 프로젝트 → 읽기 전용으로 감쌀 gcloud 실행기
    llm: TextLLM | None = None
    qa: object | None = None                       # QAService (지식 답변 에이전트)
    changes: object | None = None                  # PermissionChangeService (권한변경 에이전트)
    inventories: InventoryStore = field(default_factory=InventoryStore)
    max_turns: int = MAX_TURNS
    evidence_dir: str | None = None


def _review_context(reviews: dict, items: list[str]) -> dict | None:
    """점검 결과에 대한 질문이면 해당 Review 요약을 지식 답변 에이전트에 함께 넘긴다."""
    for r in reviews.values():
        for c in r["checks"]:
            if c["item_id"] in items:
                meta = lookup_checklist(c["item_id"]) or {}
                return {"type": "review", "item_id": c["item_id"], "topic": f"{c['item_id']} {c['title']}",
                        "kb_id": meta.get("kb_id"),
                        "summary": f"점검 결과 {c['item_id']} {c['title']}: {c['status']} — {c['evidence'][:300]}\n"
                                   f"담당 에이전트 요약: {r['summary'][:300]}\n왜 필요한가: {meta.get('why', '')[:200]}"}
    for item in items:                            # 점검 전이라도 체크리스트 항목 번호를 물으면 그 항목을 알려 준다
        meta = lookup_checklist(item)
        if meta:
            return {"type": "checklist", "item_id": item, "topic": f"{item} {meta['title']}", "kb_id": meta["kb_id"],
                    "summary": f"체크리스트 {item} {meta['title']} (우선순위 {meta['priority']})"}
    return None


def _drafts_for(reviews: dict, items: list[str]) -> list[dict]:
    """항목을 말하지 않은 '고쳐 줘'는 우선순위가 가장 높은 항목 하나의 추천만 (변경 요청을 한꺼번에 쏟아내지 않게)."""
    recs = [d for r in reviews.values() for d in r.get("recommendations", [])]
    if not items:
        for p in aggregate(reviews)["priorities"]:
            if any(d["from_item"] == p["item_id"] for d in recs):
                items = [p["item_id"]]
                break
    return [d for d in recs if d["from_item"] in items]


def build_guardian_graph(deps: GuardianDeps):
    risk_graphs = {area: build_risk_agent(spec, deps.inventories.get, deps.llm) for area, spec in AREA_SPECS.items()}
    inv_cache: dict[tuple, tuple[float, Inventory]] = {}

    # ------------------------------------------------------------ 🧭 관리자
    def supervisor(state: GuardianState) -> dict:
        turns = state.get("turns", 0) + 1
        phase = state.get("phase", "start")
        if turns > deps.max_turns:
            emit({"node": "supervisor", "text": "반복 상한에 도달해 지금까지의 결과로 답할게요"})
            return {"turns": turns, "phase": "done",
                    "answer": state.get("answer") or "요청을 처리하는 단계가 너무 많아 멈췄어요. 조금 더 구체적으로 말해 주세요."}
        if phase == "start":
            return {"turns": turns, **_start(state)}
        if phase == "dispatch":
            return {"turns": turns, **_finish_review(state)}
        if phase == "qa":
            qa = state.get("qa") or {}
            return {"turns": turns, "phase": "done", "answer": qa.get("answer") or "답을 찾지 못했어요."}
        if phase == "change":
            res = (state.get("change_results") or [{}])[-1]
            return {"turns": turns, "phase": "done", "answer": res.get("message", "")}
        return {"turns": turns, "phase": "done"}

    def _start(state: GuardianState) -> dict:
        req = state["request"]
        it = interpret(req, deps.llm)
        emit({"node": "supervisor", "text": f"요청 해석: {_mode_label(it['mode'])}"
              + (f" · {', '.join(AREAS[a] for a in it['areas'])}" if it["mode"] == "review" else "")})
        base = {"mode": it["mode"], "areas": it["areas"], "items": it["items"], "question": it.get("question", ""),
                "interpreted_by": it["by"]}
        prior = state.get("prior_reviews") or {}
        if it["mode"] == "explain":
            if deps.qa is None:
                return base | {"phase": "done", "answer": "지식 답변 에이전트가 꺼져 있어요."}
            return base | {"phase": "qa"}
        if it["mode"] == "other":
            return base | {"phase": "done", "answer": HELP}
        if it["mode"] == "change":
            draft = {"change_type": None, "target": {}, "source": "user", "from_item": "", "reason": req[:300],
                     "recommended_by": "", "risk": "", "allowlisted": False, "label": "사용자 직접 변경 요청"}
            return base | {"phase": "change", "change_drafts": [draft]}
        if it["mode"] == "remediate" and prior:
            drafts = _drafts_for(prior, it["items"])
            if drafts:
                return base | {"phase": "change", "change_drafts": drafts}
        # review (또는 점검 결과가 아직 없는 remediate → 해당 항목부터 점검)
        areas = it["areas"] or list(AREAS)
        service = state.get("service") or None
        tools = (select_tools(items=it["items"], service=bool(service)) if it["items"]
                 else [t for a in areas for t in select_tools(area=a, service=bool(service))])
        if not tools:
            return base | {"phase": "done", "answer": f"{service} 서비스에는 요청한 항목이 해당하지 않아요 "
                                                      "(프로젝트 공통 항목은 '전체 서비스'로 점검해 주세요)."}
        areas = sorted({t.area for t in tools}, key=list(AREAS).index)
        sections = sections_for(tools)
        key = (ctx.scope_key(), state["project"], service, tuple(sorted(sections)), tuple(sorted(state.get("public") or ())))
        cached = inv_cache.get(key)
        fresh_wanted = bool(re.search(r"새로|다시|최신", req))
        if cached and not fresh_wanted and time.time() - cached[0] < INVENTORY_CACHE_SECONDS:
            inv = cached[1]
            emit({"node": "collect_inventory", "text": f"{int(time.time() - cached[0])}초 전에 수집한 자원을 다시 써요 "
                                                       "('새로 점검해 줘'라고 하면 다시 수집)", "progress": 1.0})
        else:
            emit({"node": "collect_inventory", "text": f"공통 자원 수집 시작 (0/{len(sections)})", "progress": 0.0})
            inv = collect_inventory(state["project"], deps.runner_for(state["project"]), sections=sections,
                                    public=set(state.get("public") or ()), evidence_dir=deps.evidence_dir, service=service,
                                    on_progress=lambda d, n, name: emit({"node": "collect_inventory",
                                                                         "text": f"공통 자원 수집 중 {d}/{n}", "progress": d / n}))
            inv_cache[key] = (time.time(), inv)
        cloud_read = [s for s in inv.sections if s != "evidence"]          # evidence 는 로컬 폴더라 제외
        if not cloud_read and inv.errors and all(e.kind == "auth" for e in inv.errors.values()):
            return base | {"phase": "done", "answer": "Google Cloud 에 로그인되어 있지 않아 점검하지 못했어요. "
                                                      "터미널에서 `gcloud auth login` 후 다시 시도하거나 데모로 체험해 보세요.",
                           "errors": ["auth"]}
        ref = deps.inventories.put(inv)
        emit({"node": "collect_inventory", "text": f"공통 자원 수집: {len(inv.sections)}개 영역"
              + (f" (못 읽은 영역 {len(inv.errors)}개)" if inv.errors else "")})
        if service and not inv.get("run"):
            return base | {"phase": "done", "answer": f"Cloud Run 서비스 {service} 를 이 프로젝트에서 찾지 못했어요. "
                                                      "서비스 목록을 새로 고쳐 다시 골라 주세요."}
        context = ", ".join(sorted(state.get("public") or ())) and \
            f"공개 웹으로 선언된 Cloud Run 서비스: {', '.join(sorted(state.get('public') or ()))} (사용자 선언)"
        if service:
            context = (f"점검 범위: Cloud Run 서비스 {service} 하나 (서비스 관련 항목 {len(tools)}개만, 프로젝트 공통 항목 제외)"
                       + (f". {context}" if context else ""))
        tasks = [Task(agent=AREA_AGENT[a], area=a, scope=[t.item_id for t in tools if t.area == a],
                      inventory_ref=ref, context=context or "").to_dict() for a in areas]
        emit({"node": "supervisor", "text": f"{len(tasks)}개 담당에게 배분: " + ", ".join(AREAS[t["area"]] for t in tasks)
              + (f" · 서비스 {service} 관련 항목 {len(tools)}개" if service else "")})
        return base | {"phase": "dispatch", "inventory_ref": ref, "tasks": tasks}

    def _finish_review(state: GuardianState) -> dict:
        reviews = {a: r for a, r in (state.get("reviews") or {}).items() if a in {t["area"] for t in state["tasks"]}}
        emit({"node": "supervisor", "text": "결과 통합 중 (중복 제거 · 영역 간 연관 · 우선순위 · 점수)"})
        report = aggregate(reviews)
        service = state.get("service") or None
        answer, by = compose_answer(report, state["project"] + (f" · 서비스 {service}" if service else ""), deps.llm)
        report["answered_by"] = by
        report["service"] = service
        out = {"report": report, "priorities": report["priorities"], "correlations": report["correlations"]}
        if state.get("mode") == "remediate":
            drafts = _drafts_for(reviews, state.get("items") or [])
            if drafts:
                return out | {"phase": "change", "change_drafts": drafts, "answer": answer}
        return out | {"phase": "done", "answer": answer}

    def route(state: GuardianState):
        phase = state.get("phase")
        if phase == "dispatch":
            done = set(state.get("reviews") or {})
            pending = [t for t in state["tasks"] if t["area"] not in done]
            return [Send(t["agent"], {"task": t}) for t in pending] or "supervisor"
        if phase == "qa":
            return "supervisor" if state.get("qa") else "qa_agent"
        if phase == "change":
            return "supervisor" if state.get("change_results") else "permission_change_agent"
        return END

    # ------------------------------------------------------------ 하위 에이전트 (끝나면 항상 supervisor 로)
    def make_risk_node(area: str):
        sub = risk_graphs[area]

        def node(payload: dict) -> dict:
            task = payload["task"]
            emit({"node": task["agent"], "text": f"{AREAS[area]} 점검 중… ({len(task['scope'])}개 항목)"})
            out = sub.invoke({"task": task})
            r = out["review"]
            n_fail = sum(c["status"] == "fail" for c in r["checks"])
            emit({"node": task["agent"], "text": f"{AREAS[area]} 완료 (위반 {n_fail})", "done": True})
            return {"reviews": {area: r}}
        node.__name__ = AREA_AGENT[area]
        return node

    def qa_agent(state: GuardianState) -> dict:
        emit({"node": "qa_agent", "text": "지식베이스에서 찾는 중…"})
        q = state.get("question") or state["request"]
        ctx = _review_context({**(state.get("prior_reviews") or {}), **(state.get("reviews") or {})},
                              state.get("items") or [])
        out = deps.qa.ask(q, ctx)
        return {"qa": {k: out.get(k) for k in ("question", "answer", "approved", "source", "badge", "citations", "related",
                                               "candidate_id", "candidate_merged", "can_leave_question")}}

    def permission_change_agent(state: GuardianState) -> dict:
        drafts = state.get("change_drafts") or []
        emit({"node": "permission_change_agent", "text": f"변경 요청 {len(drafts)}건 검토 시작"})
        if deps.changes is None:
            return {"change_results": [{"status": "drafted", "drafts": drafts, "requests": [],
                                        "message": f"변경 요청 초안 {len(drafts)}개를 만들었어요 (권한변경 에이전트 꺼짐). "
                                                   "아무것도 바꾸지 않았어요."}]}
        # 변경 요청 하나마다 별도 thread — 검토까지 진행하고 🙋 승인 대기에서 멈춘다. 관리자는 대화를 계속한다.
        crs = deps.changes.submit_many(drafts, state["project"], demo=bool(state.get("demo")))   # 요청자 = 로그인한 사람 (없으면 user)
        reqs = [{k: c.get(k) for k in ("id", "status", "status_label", "label", "change_type", "target", "direction",
                                         "from_item", "note", "duplicate")} | {"risk": (c.get("requirements") or {}).get("text"),
                                                                    "review_risk": (c.get("review") or {}).get("code_risk")}
                for c in crs]
        for r in reqs:
            emit({"node": "permission_change_agent", "text": f"{r['id']} {r['label'] or ''} → {r['status_label']}"
                  + (" (이미 있던 요청)" if r.get("duplicate") else "")})
        new = [r for r in reqs if not r.get("duplicate")]
        n = {s: sum(r["status"] == s for r in new) for s in ("pending_approval", "admin_request", "unsupported")}
        parts = [f"승인 대기 {n['pending_approval']}건"] if n["pending_approval"] else []
        dups = len(reqs) - len(new)
        parts += [f"이미 승인 대기·진행 중이라 새로 만들지 않은 요청 {dups}건"] if dups else []
        parts += [f"관리자 요청서 {n['admin_request']}건"] if n["admin_request"] else []
        parts += [f"지원 안 함 {n['unsupported']}건"] if n["unsupported"] else []
        degrade = [r for r in reqs if r["direction"] == "degrades"]
        live = getattr(deps.changes, "execute", None) is not None and not state.get("demo")
        msg = (f"권한변경 에이전트가 변경 요청 {len(reqs)}건을 검토했어요: {' · '.join(parts) or '처리됨'}. "
               "[변경 요청] 탭에서 바뀔 내용·영향·되돌리는 방법을 보고 승인하거나 거절해 주세요. "
               + ("승인하면 실행 전용 계정으로 실제로 바꾸고, 재점검한 뒤 실패하면 되돌려요 "
                  "(자동 실행이 안 되는 종류는 카드에 '명령만'이라고 표시돼요)." if live else
                  "데모 데이터라 승인해도 명령만 만들어요." if state.get("demo") else
                  "서버가 --dry-run 으로 켜져 있어 승인해도 명령만 만들어요."))
        if degrade:
            msg += f"\n주의: {degrade[0]['id']} 은(는) 보안을 낮추는 변경이에요 — 더 안전한 대안을 함께 제시했어요."
        if len(drafts) > len(crs):
            msg += f"\n(한 번에 {len(crs)}건까지만 만들었어요. 나머지 {len(drafts) - len(crs)}건은 다시 요청해 주세요.)"
        return {"change_results": [{"status": "submitted", "drafts": drafts, "requests": reqs, "message": msg}],
                "change_requests": [r["id"] for r in reqs]}

    g = StateGraph(GuardianState)
    g.add_node("supervisor", supervisor)
    for area in AREAS:
        g.add_node(AREA_AGENT[area], make_risk_node(area))
    g.add_node("qa_agent", qa_agent)
    g.add_node("permission_change_agent", permission_change_agent)
    g.add_edge(START, "supervisor")
    g.add_conditional_edges("supervisor", route, [*SUB_AGENTS, "supervisor", END])
    for name in SUB_AGENTS:                       # 고정 복귀 엣지
        g.add_edge(name, "supervisor")
    return g.compile(name="guardian_supervisor")


def _mode_label(mode: str) -> str:
    return {"review": "점검", "explain": "설명 (지식 답변)", "remediate": "개선 요청", "change": "직접 변경 요청",
            "other": "안내"}[mode]
