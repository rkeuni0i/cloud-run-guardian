"""명령줄 실행.

  # 저장된 fixture 폴더(Cloud Run 서비스 하나) 점검
  python -m guardian scan tests/fixtures/cafe-core --revision cafe-core-00006-d9r
  python -m guardian scan tests/fixtures/cafe-core --public cafe-core --json

  # 프로젝트 전체를 gcloud 로 실시간 조회해 점검 + 보안 점수 (읽기 전용)
  python -m guardian scan-live --project sample-project-01 --public cafe-core,gemini-chat
  python -m guardian scan-live --project sample-project-01 --json
"""
from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict

from .collect import collect
from .engine import evaluate, evaluate_all
from .models import Context, Finding
from .report import render_text
from .scoring import score
from .snapshot import load_fixture


def _finding_dict(f: Finding) -> dict:
    return asdict(f) | {"severity": f.severity.value}


def _cmd_scan(args: argparse.Namespace, ctx: Context) -> int:
    snap = load_fixture(args.directory, args.revision)
    findings = evaluate(snap, ctx)
    if args.json:
        print(json.dumps([_finding_dict(f) for f in findings], ensure_ascii=False, indent=2))
    else:
        print(f"점검 대상: {snap.name} / 리비전 {snap.revision}\n")
        for f in findings:
            mark = "PASS" if f.passed else "FAIL"
            print(f"[{mark}] {f.rule_id:<8} {f.severity.value:<8} {f.title}")
            print(f"        └ {f.evidence}")
        n_fail = sum(not f.passed for f in findings)
        print(f"\n위반 {n_fail}건 / 규칙 {len(findings)}개")
    return 1 if any(not f.passed for f in findings) else 0


def _cmd_scan_live(args: argparse.Namespace, ctx: Context) -> int:
    collected = collect(args.project)
    findings = evaluate_all(collected.snapshots, ctx)
    total, categories = score(findings)
    if args.json:
        print(json.dumps({
            "project": args.project,
            "score": total,
            "categories": [asdict(c) for c in categories],
            "findings": [_finding_dict(f) for f in findings],
            "warnings": collected.warnings,
        }, ensure_ascii=False, indent=2))
    else:
        print(render_text(args.project, collected.snapshots, findings, total, categories, collected.warnings))
    return 1 if any(not f.passed for f in findings) else 0


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    p = argparse.ArgumentParser(prog="guardian", description="Cloud Run 보안 규칙 점검")
    sub = p.add_subparsers(dest="cmd", required=True)

    scan = sub.add_parser("scan", help="fixture 폴더(Cloud Run 서비스 하나)를 점검")
    scan.add_argument("directory")
    scan.add_argument("--revision", help="이 리비전 설정으로 평가 (예: 수정 전 리비전)")

    live = sub.add_parser("scan-live", help="gcloud 로 프로젝트 전체를 실시간 점검 (읽기 전용)")
    live.add_argument("--project", required=True)

    for sp in (scan, live):
        sp.add_argument("--public", default="", help="의도적으로 공개한 Cloud Run 서비스 이름들 (쉼표 구분)")
        sp.add_argument("--json", action="store_true", help="JSON으로 출력")

    args = p.parse_args(argv)
    ctx = Context(public_services={x for x in args.public.split(",") if x})
    return _cmd_scan(args, ctx) if args.cmd == "scan" else _cmd_scan_live(args, ctx)


if __name__ == "__main__":
    raise SystemExit(main())
