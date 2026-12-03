"""지식 답변 에이전트 실행 창구 — 웹 API·CLI·챗봇이 이것만 부른다.

    svc = QAService(llm=GeminiText(VertexGemini(project)))
    svc.ask("Secret Manager 버전 고정이 뭐야?")          → {answer, source, citations, candidate_id, ...}
    svc.decide("KC-20261201-0001", "approve", "admin")   → 승인 시 entries/learned/*.md 생성 + 색인 갱신

기준점(threshold)은 knowledge_base/kb.yaml 의 retrieval 값을 쓴다 (`python -m guardian kb eval` 로 측정해 정함).
"""
from __future__ import annotations

import threading
from pathlib import Path
from typing import Callable, Iterable

from ...kb import DEFAULT_ROOT, KnowledgeBase, load
from ..llm import TextLLM
from .candidates import Candidate, CandidateStore
from .graph import QADeps, build_qa_graph
from .redact import Redactor
from .retrieve import KBIndex
from .search import GeminiWebSearch, WebSearcher

DEFAULT_THRESHOLD = 0.2
DEFAULT_STRICT = 0.5


class QAService:
    def __init__(self, kb_root: Path | str = DEFAULT_ROOT, db_path: Path | str | None = None,
                 llm: TextLLM | None = None, searcher: WebSearcher | None = None,
                 store: CandidateStore | None = None, projects: Iterable[str] = (),
                 extra_terms: Callable[[], tuple[list[str], list[str]]] | None = None):
        self.kb_root = Path(kb_root)
        self.llm = llm
        self.store = store or CandidateStore(db_path)
        self.projects = list(projects)
        self._lock = threading.Lock()
        self.reload()
        self.deps = QADeps(
            index=lambda: self.index, redactor=lambda: self.redactor, llm=llm,
            searcher=searcher or (GeminiWebSearch(llm) if llm is not None else None),
            store=self.store, threshold=self.threshold, strict_threshold=self.strict_threshold,
            top_k=self.top_k, extra_terms=extra_terms or (lambda: ([], [])))
        self.graph = build_qa_graph(self.deps)

    def reload(self) -> None:
        """Markdown 파일에서 색인을 다시 만든다 (승인 직후·파일을 손으로 고친 뒤)."""
        kb = load(self.kb_root)
        cfg = (kb.config.get("retrieval") or {}) if isinstance(kb.config.get("retrieval"), dict) else {}
        with self._lock:
            self.kb: KnowledgeBase = kb
            self.index = KBIndex.from_kb(kb)
            self.redactor = Redactor(kb.config.get("forbidden_terms") or [], self.projects)
            self.threshold = float(cfg.get("threshold", DEFAULT_THRESHOLD))
            self.strict_threshold = float(cfg.get("strict_threshold", DEFAULT_STRICT))
            self.top_k = int(cfg.get("top_k", 3))
        if hasattr(self, "deps"):
            self.deps.threshold, self.deps.strict_threshold = self.threshold, self.strict_threshold
            self.deps.top_k = self.top_k

    # ------------------------------------------------------------ 질문
    def ask(self, question: str, context: dict | None = None) -> dict:
        out = self.graph.invoke({"question": question, "context": context})
        source = out.get("source", "none")
        if source == "kb" and self.store is not None:
            for cite in (out.get("citations") or [])[:1]:       # 실제로 답한 항목 → 관리자 화면의 '많이 쓰인 항목'
                if cite.get("id"):
                    self.store.record_hit(cite["id"])
        return {
            "question": out.get("question", ""),
            "answer": out.get("answer", ""),
            "approved": out.get("approved", "") if source == "kb" else "",
            "source": source,
            "badge": {"kb": "지식베이스", "web": "검색 기반 · 미검증 · AI 생성", "none": "답을 찾지 못함"}[source],
            "citations": out.get("citations", []),
            "related": out.get("related", []),
            "candidate_id": out.get("candidate_id"),
            "candidate_merged": bool(out.get("candidate_merged")),
            "can_leave_question": source == "none" and self.store is not None,
            "hits": out.get("hits", []),
            "relevance_reason": out.get("relevance_reason", ""),
            "redacted": out.get("redacted", []),
            "trace": out.get("trace", []),
        }

    def leave_question(self, question: str) -> Candidate:
        """'관리자에게 질문 남기기' — 답 없이 질문만 후보로 (내부 정보는 지우고 저장)."""
        q = self.deps.search_redactor().redact(question).text
        hits = self.index.search(q, 1)
        c, _ = self.store.add_or_merge(q, nearest_id=hits[0].id if hits else None,
                                       nearest_score=hits[0].score if hits else None, actor="user")
        return c

    def preview(self, cid: str, edits: dict | None = None) -> dict:
        return self.store.preview(cid, self.kb_root, edits)

    # ------------------------------------------------------------ 관리자 결정
    def decide(self, cid: str, decision: str, actor: str, reason: str = "", edits: dict | None = None) -> Candidate:
        c = self.store.decide(cid, decision, actor, self.kb_root, reason=reason, edits=edits)
        if c.status == "approved":
            self.reload()
        return c
