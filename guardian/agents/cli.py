"""python -m guardian agent "<요청>" — 🧭 관리자 에이전트에게 요청 (읽기 전용 점검 · 설명 · 변경 요청 초안).

  python -m guardian agent "5대 위험 전체 점검해 줘" --demo
  python -m guardian agent "액세스 쪽만 봐 줘" --project <PROJECT_ID>
  python -m guardian agent "로그 설정 괜찮아?" --project <PROJECT_ID> --llm      # Gemini 해석 (요금 발생)
"""
from __future__ import annotations

import argparse
import json


def add_parser(sub) -> None:
    p = sub.add_parser("agent", help="관리자 에이전트에게 요청 (5대 위험 점검·설명·변경 요청 초안)")
    p.add_argument("request")
    p.add_argument("--project", help="점검할 프로젝트 (--demo 면 생략)")
    p.add_argument("--demo", action="store_true", help="gcloud 없이 데모 데이터로")
    p.add_argument("--public", default="", help="일부러 공개한 Cloud Run 서비스 (쉼표 구분)")
    p.add_argument("--llm", action="store_true", help="Vertex AI Gemini 사용 (요금 발생, 설정 변경 없음)")
    from ..web.llm import add_llm_args
    add_llm_args(p, project_help="--llm 일 때 Vertex AI 를 부를 프로젝트 (기본: --project)")
    p.add_argument("--json", action="store_true")


def run(args: argparse.Namespace, runner_for=None) -> int:
    from ..collect import cloud_runner as gcloud_runner
    from .qa.service import QAService
    from .service import AgentService
    if not args.demo and not args.project:
        print("--project 또는 --demo 가 필요합니다")
        return 2
    llm = None
    if args.llm:
        from ..web.llm import VertexGemini
        from .llm import GeminiText
        llm_project = args.llm_project or args.project
        if not llm_project:
            print("--llm 에는 --llm-project 가 필요합니다 (데모일 때)")
            return 2
        llm = GeminiText(VertexGemini(llm_project, model=args.llm_model, location=args.llm_location))
    from .permission_change.service import PermissionChangeService
    changes = PermissionChangeService(runner_for or gcloud_runner, llm=llm)
    svc = AgentService(runner_for or gcloud_runner, llm=llm, qa=QAService(llm=llm), changes=changes)
    public = {x for x in args.public.split(",") if x}
    final = None
    for ev in svc.stream(args.request, args.project or "", public=public, demo=args.demo):
        if ev["type"] == "progress" and not args.json:
            print(f"  · [{ev.get('node')}] {ev.get('text')}")
        elif ev["type"] == "result":
            final = ev
    if args.json:
        print(json.dumps(final, ensure_ascii=False, indent=2))
        return 0
    print()
    print(final["answer"])
    if final.get("qa") and final["qa"].get("citations"):
        print("\n출처: " + ", ".join(c.get("id") or c.get("url") for c in final["qa"]["citations"]))
    for res in final.get("change_results") or []:
        for r in res.get("requests", []):
            print(f"  - {r['id']} {r.get('label') or '-'} · {r['status_label']} · {r.get('risk') or r.get('note') or ''}")
        if res.get("requests"):
            print("  → python -m guardian changes show <ID> 로 보고, decide 로 승인·거절")
    return 0
