"""python -m guardian kb {validate|stats|list|show|eval|ask|candidates|decide}"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from ..web.llm import add_llm_args
from . import CATEGORIES, DEFAULT_ROOT, RISK_AREAS, load, load_eval, stats, validate


def add_parser(sub) -> None:
    kb = sub.add_parser("kb", help="지식베이스(Markdown) 검증·통계·조회")
    kb.add_argument("--root", default=None, help="지식베이스 폴더 (기본: knowledge_base/)")
    kb_sub = kb.add_subparsers(dest="kb_cmd", required=True)
    kb_sub.add_parser("validate", help="형식·연결·내부 정보 검사 (오류가 있으면 종료 코드 1)")
    kb_sub.add_parser("stats", help="항목 수·분류별 통계")
    ls = kb_sub.add_parser("list", help="항목 목록")
    ls.add_argument("--category", choices=list(CATEGORIES))
    show = kb_sub.add_parser("show", help="항목 하나 보기")
    show.add_argument("id")
    ev = kb_sub.add_parser("eval", help="평가 질문으로 유사도 기준점 측정 (기본: LLM 호출 없음)")
    gate = ev.add_mutually_exclusive_group()
    gate.add_argument("--gate", action="store_true",
                      help="회귀 게이트: eval/baseline.json 보다 나빠지면 종료 코드 1 (CI, LLM 없이만)")
    gate.add_argument("--update-baseline", action="store_true", help="기준선을 지금 값으로 저장 (LLM 없이만)")
    ask = kb_sub.add_parser("ask", help="지식 답변 에이전트에게 질문 (기본: 지식베이스만, --llm 이면 적합성 확인·검색까지)")
    ask.add_argument("question")
    cand = kb_sub.add_parser("candidates", help="지식 후보 목록 (검색 답변 → 관리자 승인 대기)")
    cand.add_argument("--status", choices=["pending", "held", "approved", "rejected"])
    dec = kb_sub.add_parser("decide", help="지식 후보 결정 (승인 시 entries/learned/*.md 생성)")
    dec.add_argument("candidate_id")
    dec.add_argument("decision", choices=["approve", "hold", "reject"])
    dec.add_argument("--by", required=True, help="결정한 사람 (이메일 말고 이름·역할, 예: admin)")
    dec.add_argument("--reason", default="")
    for sp in (ev, ask):
        sp.add_argument("--llm", action="store_true", help="Vertex AI Gemini 사용 (요금 발생, 설정 변경 없음)")
        sp.add_argument("--project", default=os.environ.get("GUARDIAN_LLM_PROJECT") or None,
                        help="--llm 일 때 Vertex AI 를 부를 프로젝트 (환경변수 GUARDIAN_LLM_PROJECT)")
        add_llm_args(sp)
    for sp in kb_sub.choices.values():
        sp.add_argument("--json", action="store_true", help="JSON으로 출력")


def _llm(args: argparse.Namespace):
    if not getattr(args, "llm", False):
        return None
    if not args.project:
        raise SystemExit("--llm 을 쓰려면 --project 가 필요합니다")
    from ..agents.llm import GeminiText
    from ..web.llm import VertexGemini
    return GeminiText(VertexGemini(args.project, model=args.llm_model, location=args.llm_location))


def _eval_gate(args: argparse.Namespace, root: Path, ev, rep, svc) -> int:
    """kb eval --gate / --update-baseline. 기준선과 비교해 나빠진 지표가 있으면 1."""
    current = ev.gate_metrics(rep)
    thresholds = {"threshold": svc.threshold, "strict_threshold": svc.strict_threshold}
    if args.update_baseline:
        p = ev.write_baseline(root, current, thresholds)
        print(json.dumps({"baseline": str(p), "metrics": current}, ensure_ascii=False, indent=2) if args.json
              else f"기준선 저장: {p}\n" + "\n".join(f"  {k}: {v}" for k, v in current.items()))
        return 0
    baseline = ev.load_baseline(root)
    if baseline is None:
        print(f"기준선 파일이 없습니다: {ev.baseline_path(root)} — 먼저 python -m guardian kb eval --update-baseline")
        return 1
    cmp = ev.compare_baseline(current, baseline)
    if args.json:
        print(json.dumps({"mode": "code", "gate": cmp, "current": current, "baseline": baseline.get("metrics"),
                          "thresholds": thresholds, "result": rep.to_dict()}, ensure_ascii=False, indent=2))
        return 0 if cmp["passed"] else 1
    base = baseline.get("metrics", {})
    print(f"평가 회귀 게이트 · 질문 {rep.total}개 · LLM 없음 · 기준점 {svc.threshold} / 엄격 {svc.strict_threshold}\n")
    for key, (direction, label) in ev.GATE_METRICS.items():
        sign = "≥" if direction == "min" else "≤"
        print(f"  {label}: {current[key]}  (기준선 {sign} {base.get(key, '-')})")
    for line in cmp["improvements"]:
        print(f"\n  ↑ 좋아짐 — {line}")
    if cmp["improvements"] and cmp["passed"]:
        print("  기준선을 올리려면: python -m guardian kb eval --update-baseline")
    if cmp["passed"]:
        print("\n✅ 기준선보다 나빠진 지표 없음")
        return 0
    print("\n❌ 나빠진 지표:")
    for line in cmp["regressions"]:
        print(f"  - {line}")
    return 1


def _qa_commands(args: argparse.Namespace, root: Path) -> int:
    from ..agents.qa.candidates import CandidateError
    from ..agents.qa import evaluate as ev
    from ..agents.qa.evaluate import TARGET_KB, TARGET_WRONG, _NoSearch, recommend_thresholds, run_eval
    from ..agents.qa.service import QAService
    if args.kb_cmd == "eval":
        if (args.gate or args.update_baseline) and args.llm:
            raise SystemExit("--gate · --update-baseline 은 LLM 없이만 씁니다 (결과가 매번 같아야 비교할 수 있음)")
        llm = _llm(args)
        svc = QAService(root, db_path=":memory:", llm=llm, searcher=_NoSearch())
        questions = load_eval(root)
        rec = recommend_thresholds(svc.index, questions)
        rep = run_eval(svc, questions)
        if args.gate or args.update_baseline:
            return _eval_gate(args, root, ev, rep, svc)
        if args.json:
            print(json.dumps({"mode": "llm" if llm else "code", "current": {"threshold": svc.threshold,
                              "strict_threshold": svc.strict_threshold}, "result": rep.to_dict(),
                              "recommended": rec}, ensure_ascii=False, indent=2))
            return 0 if rep.passed else 1
        mode = f"LLM 적합성 확인 ({llm.model})" if llm else "코드 규칙만 (LLM 없음)"
        print(f"평가 질문 {rep.total}개 · 방식: {mode} · 기준점 {svc.threshold} / 엄격 {svc.strict_threshold}\n")
        print(f"  KB로 답해야 할 질문을 맞게 답함: {rep.kb_correct}/{rep.paraphrase} = {rep.kb_rate:.0%}"
              f"  (목표 ≥ {TARGET_KB:.0%}) {'✅' if rep.kb_rate >= TARGET_KB else '❌'}")
        print(f"  함정·범위 밖 질문에 KB로 답함:   {rep.trap_answered}/{rep.traps} = {rep.trap_rate:.0%}"
              f"  (목표 ≤ {TARGET_WRONG:.0%}) {'✅' if rep.trap_rate <= TARGET_WRONG else '❌'}")
        print(f"  다른 항목으로 잘못 답함:          {rep.kb_wrong_item}건")
        if rep.failures:
            print("\n틀린 질문:")
            for f in rep.failures:
                print(f"  [{f['kind']}] {f['q']}\n      기대 {f['expect'] or '검색'} · 답한 항목 {f['got'] or '-'}"
                      f" · 1위 {f['top']} ({f['score']:.2f})")
        print(f"\n추천 기준점 (kb.yaml retrieval): threshold {rec['threshold']} "
              f"(정답 후보 {rec['reachable_at_threshold']}/{rec['paraphrase']} 유지, 상위 3개 기준 {rec['reachable_top3']}) · "
              f"strict_threshold {rec['strict_threshold']} (LLM 없을 때 정답 {rec['code_only_correct']}개)")
        if not llm:
            print("LLM 적합성 확인까지 측정하려면: python -m guardian kb eval --llm --project <PROJECT_ID>")
        return 0 if rep.passed else 1
    if args.kb_cmd == "ask":
        svc = QAService(root, llm=_llm(args))
        out = svc.ask(args.question)
        if args.json:
            print(json.dumps(out, ensure_ascii=False, indent=2))
            return 0
        print(f"[{out['badge']}]", " · ".join(c.get("id") or c.get("url") for c in out["citations"]))
        print(out["answer"])
        if out["candidate_id"]:
            print(f"\n→ 지식 후보 {out['candidate_id']} 로 저장됨 (관리자 승인 후 지식베이스에 추가)")
        if out["related"]:
            print("관련 항목: " + ", ".join(f"{r['id']} ({r['title']})" for r in out["related"]))
        return 0
    svc = QAService(root)
    if args.kb_cmd == "candidates":
        items = svc.store.list(args.status)
        if args.json:
            print(json.dumps([c.to_dict() for c in items], ensure_ascii=False, indent=2))
        else:
            for c in items:
                print(f"{c.id}  {c.status:<8} 질문 {c.ask_count}회  {c.question}"
                      + (f"  → {c.entry_id}" if c.entry_id else ""))
            print(f"\n{' · '.join(f'{k} {v}' for k, v in svc.store.counts().items())}")
        return 0
    try:
        c = svc.decide(args.candidate_id, args.decision, args.by, reason=args.reason)
    except CandidateError as e:
        print(f"결정하지 못했습니다: {e}")
        for i in e.issues:
            print(f"  - {i}")
        return 1
    print(f"{c.id} → {c.status}" + (f" · entries/learned/{c.entry_id}.md 생성" if c.entry_id else ""))
    return 0


def run(args: argparse.Namespace) -> int:
    root = Path(args.root) if args.root else DEFAULT_ROOT
    if args.kb_cmd in ("eval", "ask", "candidates", "decide"):
        return _qa_commands(args, root)
    kb = load(root)
    if args.kb_cmd == "validate":
        issues = validate(kb)
        errors = [i for i in issues if i.level == "error"]
        if args.json:
            print(json.dumps([vars(i) for i in issues], ensure_ascii=False, indent=2))
        else:
            for i in issues:
                print(i)
            print(f"\n항목 {len(kb.entries)}개 · 오류 {len(errors)}건 · 경고 {len(issues) - len(errors)}건")
        return 1 if errors else 0
    if args.kb_cmd == "stats":
        st = stats(kb)
        if args.json:
            print(json.dumps(st, ensure_ascii=False, indent=2))
        else:
            print(f"항목 {st['entries']}개 (사용 중 {st['active']}) · 질문 표현 {st['questions']}개")
            print("분류별:   " + " · ".join(f"{CATEGORIES.get(k, k)} {v}" for k, v in st["by_category"].items()))
            print("위험 영역: " + " · ".join(f"{RISK_AREAS.get(k, k)} {v}" for k, v in st["by_risk_area"].items()))
            print("평가 질문: " + (" · ".join(f"{k} {v}" for k, v in st["eval"].items()) or "없음"))
        return 0
    if args.kb_cmd == "list":
        rows = [e for e in kb.entries if not args.category or e.category == args.category]
        if args.json:
            print(json.dumps([{"id": e.id, "title": e.title, "category": e.category, "risk_area": e.risk_area,
                               "version": e.version} for e in rows], ensure_ascii=False, indent=2))
        else:
            for e in rows:
                print(f"{e.id:<42} v{e.version}  {e.title}")
        return 0
    e = kb.get(args.id)
    if e is None:
        print(f"'{args.id}' 항목이 없습니다")
        return 1
    if args.json:
        print(json.dumps(e.meta() | {"answer": e.answer}, ensure_ascii=False, indent=2))
    else:
        print(f"# {e.title}  ({e.id} · v{e.version} · {CATEGORIES[e.category]})\n")
        print("질문: " + " / ".join(e.questions) + "\n")
        print(e.answer)
    return 0
