"""python -m guardian check — 체크리스트 31개 항목 읽기 전용 점검.

  python -m guardian check --project <PROJECT_ID>                    # 전체 (5대 위험)
  python -m guardian check --project <PROJECT_ID> --area access      # 액세스 담당 영역만
  python -m guardian check --project <PROJECT_ID> --item 1-2 3-4     # 항목 지정
  python -m guardian check --project <PROJECT_ID> --save             # reports/ 에 증적 저장 (5-6)
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime
from pathlib import Path

from .base import AREAS, STATUS_LABEL
from .inventory import DEFAULT_EVIDENCE_DIR, collect_inventory
from .registry import run_checks, sections_for, select_tools, summarize

ICON = {"pass": "✅", "fail": "❌", "manual": "❔", "na": "➖", "error": "⚠️"}


def add_parser(sub) -> None:
    p = sub.add_parser("check", help="체크리스트 31개 항목 점검 (gcloud 조회만, 설정 변경 없음)")
    p.add_argument("--project", required=True)
    p.add_argument("--area", choices=list(AREAS), help="한 영역만 (위험 담당 에이전트 하나)")
    p.add_argument("--item", nargs="+", help="항목 번호 (예: 1-2 3-4)")
    p.add_argument("--public", default="", help="일부러 공개한 Cloud Run 서비스 (쉼표 구분)")
    p.add_argument("--save", action="store_true", help=f"점검 결과를 {DEFAULT_EVIDENCE_DIR.name}/ 에 저장 (증적)")
    p.add_argument("--json", action="store_true", help="JSON으로 출력")


def save_report(project: str, inv_id: str, results, summary, out_dir: Path = DEFAULT_EVIDENCE_DIR) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"guardian-check-{project}-{datetime.now():%Y%m%d-%H%M}.json"
    path.write_text(json.dumps({"project": project, "inventory_id": inv_id, "saved_at": datetime.now().isoformat(),
                                "summary": summary, "results": [r.to_dict() for r in results]},
                               ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def run(args: argparse.Namespace, runner=None) -> int:
    tools = select_tools(args.area, args.item)
    if not tools:
        print("점검할 항목이 없습니다 (--area / --item 확인)")
        return 2
    public = {x for x in args.public.split(",") if x}
    inv = collect_inventory(args.project, runner, sections=sections_for(tools), public=public)
    results = run_checks(inv, tools)
    summary = summarize(results)
    saved = save_report(args.project, inv.id, results, summary) if args.save else None
    if args.json:
        print(json.dumps({"project": args.project, "inventory_id": inv.id, "summary": summary,
                          "results": [r.to_dict() for r in results],
                          "unavailable": {k: vars(v) for k, v in inv.errors.items()},
                          "saved": str(saved) if saved else None}, ensure_ascii=False, indent=2))
    else:
        print(f"프로젝트 {args.project} · 항목 {len(results)}개 · 읽기 전용 점검 ({inv.id})\n")
        for area, label in AREAS.items():
            rows = [r for r in results if r.area == area]
            if not rows:
                continue
            print(f"[{label}]")
            for r in rows:
                print(f"  {ICON[r.status]} {r.item_id:<4} {r.title:<18} {STATUS_LABEL[r.status]:<5} {r.evidence}")
            print()
        t = summary["total"]
        print("합계: " + " · ".join(f"{STATUS_LABEL[k]} {t[k]}" for k in STATUS_LABEL if t.get(k)))
        if inv.errors:
            print("못 읽은 영역: " + ", ".join(f"{k}({v.kind})" for k, v in sorted(inv.errors.items())))
        if saved:
            print(f"증적 저장: {saved}")
    return 1 if any(r.status == "fail" for r in results) else 0
