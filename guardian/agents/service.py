"""관리자 에이전트 실행 창구 — 웹(/api/agent/run)·CLI(python -m guardian agent)가 이것만 부른다.

    svc = AgentService(runner_for=gcloud_runner, llm=..., qa=...)
    for ev in svc.stream("액세스 쪽만 봐 줘", project="<PROJECT_ID>"):   # 진행 상황 → 마지막에 결과
        ...

대화(thread)마다 지난 점검 결과를 기억해, 다음 요청("1-2 고쳐 줘", "1-2는 왜 필요해?")에 맥락으로 쓴다.
기억은 이 PC 서버 메모리에만 (최근 20개 대화).
"""
from __future__ import annotations

import threading
import uuid
from collections import OrderedDict
from typing import Callable, Iterator

from .. import context as ctx
from ..collect import Runner
from ..tools.demo import DEMO_PROJECT, DemoRunner
from .graph import RECURSION_LIMIT, GuardianDeps, build_guardian_graph
from .supervisor.report import build_risk_tree

MAX_THREADS = 20


class AgentService:
    def __init__(self, runner_for: Callable[[str], Runner], llm=None, qa=None, evidence_dir: str | None = None,
                 demo_runner_for: Callable[[str], Runner] | None = None, changes=None):
        self.changes = changes
        self.deps = GuardianDeps(runner_for=runner_for, llm=llm, qa=qa, evidence_dir=evidence_dir, changes=changes)
        self.graph = build_guardian_graph(self.deps)
        self.demo_deps = GuardianDeps(runner_for=demo_runner_for or (lambda p: DemoRunner()), llm=llm, qa=qa,
                                      evidence_dir=evidence_dir, changes=changes)
        self.demo_graph = build_guardian_graph(self.demo_deps)
        self._threads: OrderedDict[str, dict] = OrderedDict()
        self._lock = threading.Lock()

    @staticmethod
    def _key(thread_id: str) -> str:
        return f"{ctx.scope_key()}:{thread_id}"       # 사용자별로 대화 기억을 나눈다

    def _memory(self, thread_id: str) -> dict:
        with self._lock:
            return dict(self._threads.get(self._key(thread_id)) or {})

    def _remember(self, thread_id: str, data: dict) -> None:
        key = self._key(thread_id)
        with self._lock:
            self._threads[key] = data
            self._threads.move_to_end(key)
            while len(self._threads) > MAX_THREADS:
                self._threads.popitem(last=False)

    def forget(self, user_id: str) -> int:
        """탈퇴: 그 사용자의 대화 기억(점검 결과 요약)을 메모리에서 지운다."""
        with self._lock:
            keys = [k for k in self._threads if k.startswith(f"{user_id}:")]
            for k in keys:
                del self._threads[k]
        return len(keys)

    def stream(self, request: str, project: str, *, public: set[str] | None = None, thread_id: str | None = None,
               demo: bool = False, service: str | None = None) -> Iterator[dict]:
        """진행 이벤트({type: progress, node, text})들 → 마지막에 {type: result, ...}.
        service: Cloud Run 서비스 하나만 점검 (서비스 관련 항목만)."""
        thread_id = thread_id or uuid.uuid4().hex
        mem = self._memory(thread_id)
        project = DEMO_PROJECT if demo else project
        graph = self.demo_graph if demo else self.graph
        if service is None and mem.get("service"):           # 같은 대화의 후속 요청("1-2 고쳐 줘")은 같은 범위로
            service = mem["service"]
        state_in = {"request": request[:500], "project": project, "public": sorted(public or ()), "demo": demo,
                    "service": service or "",
                    "prior_reviews": mem.get("reviews") or {}, "turns": 0, "phase": "start"}
        final: dict = {}
        for mode, chunk in graph.stream(state_in, {"recursion_limit": RECURSION_LIMIT}, stream_mode=["custom", "values"]):
            if mode == "custom":
                yield {"type": "progress", **chunk}
            else:
                final = chunk
        reviews = final.get("reviews") or {}
        if reviews:
            self._remember(thread_id, {"reviews": reviews, "project": project, "service": service or ""})
        report = final.get("report")
        label = project + (f" · {service}" if service else "") + (" (데모)" if demo else "")
        yield {
            "type": "result", "thread_id": thread_id, "project": project, "demo": demo, "service": service or None,
            "mode": final.get("mode"), "interpreted_by": final.get("interpreted_by"),
            "answer": final.get("answer", ""), "report": report,
            "graph_risk": build_risk_tree(label, report, reviews) if report else None,
            "qa": final.get("qa"), "change_results": final.get("change_results") or [],
            "turns": final.get("turns", 0),
        }

    def run(self, request: str, project: str, **kw) -> dict:
        events = list(self.stream(request, project, **kw))
        out = events[-1]
        out["progress"] = [e for e in events[:-1]]
        return out
