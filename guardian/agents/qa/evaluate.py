"""평가 질문 세트(knowledge_base/eval/questions.yaml)로 기준점을 측정해 정한다 (기획안 7장·16장).

목표 (기획안 15장 성공 지표):
  - 지식베이스로 답해야 할 질문(paraphrase)을 지식베이스로 맞게 답한 비율 ≥ 90%
  - 함정(near_miss)·범위 밖(out_of_kb) 질문에 지식베이스로 답해 버린 비율 ≤ 5%

  python -m guardian kb eval                  # 코드 규칙만 (LLM 호출 없음) + 기준점 추천
  python -m guardian kb eval --llm --project <PROJECT_ID>   # 적합성 확인까지 Gemini 로 (질문 수만큼 호출)
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .retrieve import KBIndex
from .search import SearchError, SearchResult

TARGET_KB = 0.90
TARGET_WRONG = 0.05


class _NoSearch:
    """평가에서는 웹 검색을 하지 않는다 — 'KB로 답했는가'만 본다."""

    def search(self, query: str) -> SearchResult:
        raise SearchError("평가 중에는 검색하지 않음")


@dataclass
class EvalReport:
    total: int = 0
    paraphrase: int = 0
    kb_correct: int = 0             # paraphrase → 맞는 항목으로 KB 답변
    kb_wrong_item: int = 0          # paraphrase → 다른 항목으로 KB 답변
    traps: int = 0                  # near_miss + out_of_kb
    trap_answered: int = 0          # 함정인데 KB 로 답함
    failures: list[dict] = field(default_factory=list)

    @property
    def kb_rate(self) -> float:
        return self.kb_correct / self.paraphrase if self.paraphrase else 0.0

    @property
    def trap_rate(self) -> float:
        return self.trap_answered / self.traps if self.traps else 0.0

    @property
    def passed(self) -> bool:
        return self.kb_rate >= TARGET_KB and self.trap_rate <= TARGET_WRONG

    def to_dict(self) -> dict:
        return {"total": self.total, "kb_rate": round(self.kb_rate, 3), "trap_rate": round(self.trap_rate, 3),
                "kb_correct": self.kb_correct, "paraphrase": self.paraphrase, "kb_wrong_item": self.kb_wrong_item,
                "trap_answered": self.trap_answered, "traps": self.traps, "passed": self.passed,
                "failures": self.failures}


def run_eval(svc, questions: list[dict]) -> EvalReport:
    """svc: QAService (searcher 는 _NoSearch 로 끼워 둔 것)."""
    rep = EvalReport()
    for item in questions:
        kind, q = item.get("kind"), item.get("q", "")
        ok = {item.get("expect"), *(item.get("also") or [])} - {None}
        out = svc.ask(q)
        got = out["citations"][0]["id"] if out["source"] == "kb" and out["citations"] else None
        top = out["hits"][0] if out["hits"] else {"id": None, "score": 0.0}
        rep.total += 1
        if kind == "paraphrase":
            rep.paraphrase += 1
            if got in ok:
                rep.kb_correct += 1
                continue
            rep.kb_wrong_item += got is not None
            rep.failures.append({"kind": kind, "q": q, "expect": sorted(ok), "got": got,
                                 "top": top["id"], "score": top["score"], "why": out["relevance_reason"]})
        else:
            rep.traps += 1
            if got is not None:
                rep.trap_answered += 1
                rep.failures.append({"kind": kind, "q": q, "expect": None, "got": got,
                                     "top": top["id"], "score": top["score"], "why": out["relevance_reason"]})
    return rep


def recommend_thresholds(index: KBIndex, questions: list[dict]) -> dict:
    """코드만으로 계산할 수 있는 값 추천.

    threshold: 이보다 낮으면 지식베이스를 건너뛰고 바로 검색. 정답 후보를 1개까지만 잃는 가장 높은 값.
    strict_threshold: LLM 이 없을 때 KB 로 답하는 최소 점수. 함정 오답 ≤ 5% 안에서 정답이 가장 많은 값.
    """
    from .graph import EXACT_MATCH, intent_mismatch
    para = [x for x in questions if x.get("kind") == "paraphrase"]
    traps = [x for x in questions if x.get("kind") != "paraphrase"]
    hits = {x["q"]: index.search(x["q"], 3) for x in questions}

    def ok_ids(x):
        return {x.get("expect"), *(x.get("also") or [])} - {None}

    def reachable(t):
        return sum(any(h.id in ok_ids(x) and h.score >= t for h in hits[x["q"]]) for x in para)

    base = reachable(0.0)
    grid = [round(0.05 + i * 0.01, 2) for i in range(46)]
    threshold = max([t for t in grid if reachable(t) >= base - 1] or [0.1])

    def code_answer(x, s):
        top = hits[x["q"]][0] if hits[x["q"]] else None
        if not top or top.score < max(s, threshold):
            return None
        e = index.get(top.id)
        if top.score >= EXACT_MATCH:
            return top.id
        return None if intent_mismatch(x["q"], f"{e.title}\n{e.answer}") else top.id

    best = None
    for s in [round(0.3 + i * 0.02, 2) for i in range(31)]:
        correct = sum(code_answer(x, s) in ok_ids(x) for x in para)
        wrong = sum(code_answer(x, s) is not None for x in traps) + \
            sum(code_answer(x, s) not in ok_ids(x) | {None} for x in para)
        rate = wrong / max(1, len(traps))
        if rate <= TARGET_WRONG and (best is None or correct > best[1]):
            best = (s, correct, rate)
    return {"threshold": threshold, "reachable_at_threshold": reachable(threshold), "reachable_top3": base,
            "paraphrase": len(para), "strict_threshold": best[0] if best else 0.9,
            "code_only_correct": best[1] if best else 0, "code_only_wrong_rate": round(best[2], 3) if best else None}
