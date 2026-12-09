"""평가 질문 세트(knowledge_base/eval/questions.yaml)로 기준점을 측정해 정한다 (기획안 7장·16장).

목표 (기획안 15장 성공 지표):
  - 지식베이스로 답해야 할 질문(paraphrase)을 지식베이스로 맞게 답한 비율 ≥ 90%
  - 함정(near_miss)·범위 밖(out_of_kb) 질문에 지식베이스로 답해 버린 비율 ≤ 5%

  python -m guardian kb eval                  # 코드 규칙만 (LLM 호출 없음) + 기준점 추천
  python -m guardian kb eval --llm --project <PROJECT_ID>   # 적합성 확인까지 Gemini 로 (질문 수만큼 호출)
  python -m guardian kb eval --gate           # 회귀 게이트: 기준선(eval/baseline.json)보다 나빠지면 종료 코드 1 (CI)
  python -m guardian kb eval --update-baseline   # 좋아졌을 때 기준선을 지금 값으로 올림

회귀 게이트는 LLM 없이 결정적으로 계산되는 값만 본다 (같은 코드·지식베이스면 언제나 같은 결과).
목표(90% / 5%)는 LLM 적합성 확인까지 했을 때의 목표라 코드 규칙만으로는 넘지 못한다 —
그래서 CI 는 '목표 달성'이 아니라 '지금보다 나빠지지 않음'을 확인한다.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from .retrieve import KBIndex
from .search import SearchError, SearchResult

TARGET_KB = 0.90
TARGET_WRONG = 0.05

# 회귀 게이트 지표: 이름 → (방향, 설명). "min" 은 기준선 이상, "max" 는 기준선 이하여야 통과.
GATE_METRICS: dict[str, tuple[str, str]] = {
    "top1_correct": ("min", "검색 1위가 정답 항목인 질문 수"),
    "top3_correct": ("min", "검색 상위 3개 안에 정답 항목이 있는 질문 수"),
    "candidate_correct": ("min", "상위 3개 중 지금 기준점 이상인 정답 후보가 있는 질문 수"),
    "kb_correct": ("min", "LLM 없이 지식베이스로 맞게 답한 질문 수"),
    "kb_wrong_item": ("max", "다른 항목으로 잘못 답한 질문 수"),
    "trap_answered": ("max", "함정·범위 밖 질문에 지식베이스로 답한 수"),
}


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
    top1_correct: int = 0           # paraphrase → 검색 1위가 정답 항목 (답변 여부와 무관, 검색 품질)
    top3_correct: int = 0           # paraphrase → 검색 상위 3개 안에 정답 항목
    candidate_correct: int = 0      # paraphrase → 상위 3개 중 지금 기준점 이상인 정답 후보 (적합성 확인으로 넘어갈 수 있음)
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
                "top1_correct": self.top1_correct, "top3_correct": self.top3_correct,
                "candidate_correct": self.candidate_correct,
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
            ids = [h["id"] for h in out["hits"][:3]]
            rep.top1_correct += bool(ids) and ids[0] in ok
            rep.top3_correct += any(i in ok for i in ids)
            rep.candidate_correct += any(h["id"] in ok and h["score"] >= svc.threshold for h in out["hits"][:3])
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


# ------------------------------------------------------------------ 회귀 게이트 (CI)
def baseline_path(root: Path | str) -> Path:
    return Path(root) / "eval" / "baseline.json"


def gate_metrics(rep: EvalReport) -> dict:
    """회귀 게이트에서 비교할 값 (모두 개수 — 비율은 질문 수가 바뀌면 의미가 흐려진다)."""
    d = rep.to_dict()
    return {k: d[k] for k in GATE_METRICS} | {"paraphrase": rep.paraphrase, "traps": rep.traps}


def compare_baseline(current: dict, baseline: dict) -> dict:
    """기준선과 비교 → regressions(나빠짐) · improvements(좋아짐). 질문 수가 다르면 그것도 회귀로 본다
    (질문을 바꾸면 --update-baseline 으로 기준선을 같이 바꿔야 한다 — 몰래 쉬운 질문 세트로 바뀌는 것 방지)."""
    base = baseline.get("metrics", baseline)
    regressions, improvements = [], []
    for key in ("paraphrase", "traps"):
        if key in base and current[key] != base[key]:
            regressions.append(f"평가 질문 수가 바뀜 ({key} {base[key]} → {current[key]}): "
                               "질문을 바꿨다면 --update-baseline 으로 기준선도 같이 갱신")
    for key, (direction, label) in GATE_METRICS.items():
        if key not in base:
            continue
        now, was = current[key], base[key]
        worse = now < was if direction == "min" else now > was
        better = now > was if direction == "min" else now < was
        if worse:
            regressions.append(f"{label}: {was} → {now}")
        elif better:
            improvements.append(f"{label}: {was} → {now}")
    return {"passed": not regressions, "regressions": regressions, "improvements": improvements}


def load_baseline(root: Path | str) -> dict | None:
    p = baseline_path(root)
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def write_baseline(root: Path | str, current: dict, thresholds: dict) -> Path:
    p = baseline_path(root)
    p.write_text(json.dumps({
        "note": "python -m guardian kb eval --gate 의 기준선 (LLM 없음, 결정적). "
                "좋아졌을 때만 python -m guardian kb eval --update-baseline 으로 갱신.",
        "thresholds": thresholds, "metrics": current}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return p
