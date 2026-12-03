"""python -m guardian changes {list|show|decide|audit} — 변경 요청함 (드라이런: 승인해도 명령만 만든다).

  python -m guardian changes list
  python -m guardian changes show CR-20261201-0001
  python -m guardian changes decide CR-20261201-0001 approve --by admin --ack [--reason "..."]
  python -m guardian changes audit            # 감사 기록 해시 체인 검증
"""
from __future__ import annotations

import argparse
import json


def add_parser(sub) -> None:
    p = sub.add_parser("changes", help="변경 요청함 · 승인 (드라이런) · 감사 기록")
    s = p.add_subparsers(dest="changes_cmd", required=True)
    ls = s.add_parser("list")
    ls.add_argument("--group", choices=["pending", "in_progress", "done", "closed"])
    sh = s.add_parser("show")
    sh.add_argument("id")
    d = s.add_parser("decide")
    d.add_argument("id")
    d.add_argument("decision", choices=["approve", "reject", "hold"])
    d.add_argument("--by", required=True, help="결정한 사람 (이름·역할)")
    d.add_argument("--reason", default="")
    d.add_argument("--ack", action="store_true", help="영향 범위를 확인했습니다")
    s.add_parser("audit")


def run(args: argparse.Namespace, service=None) -> int:
    from ...collect import cloud_runner as gcloud_runner
    from .service import ChangeError, PermissionChangeService
    svc = service or PermissionChangeService(gcloud_runner)
    if args.changes_cmd == "list":
        for c in svc.list(args.group):
            print(f"{c['id']}  {c['status_label']:<14} {c.get('label') or '-':<28} {json.dumps(c.get('target'), ensure_ascii=False)}")
        print("\n" + " · ".join(f"{k} {v}" for k, v in svc.store.counts().items()))
        return 0
    if args.changes_cmd == "audit":
        v = svc.store.verify_chain()
        state = "정상" if v["ok"] else f"손상 (행 {v['broken_at']}부터)"
        print(f"감사 기록 {v['rows']}행 · 해시 체인 {state}")
        return 0 if v["ok"] else 1
    c = svc.get(args.id)
    if not c:
        print("변경 요청이 없어요")
        return 1
    if args.changes_cmd == "decide":
        try:
            c = svc.decide(args.id, {"decision": args.decision, "by": args.by, "reason": args.reason,
                                     "spec_hash": c.get("spec_hash"), "impact_ack": args.ack})
        except ChangeError as e:
            print(f"결정하지 못했어요: {e}")
            return 1
    print(f"{c['id']} · {c['status_label']} · {c.get('label')}")
    rv, pv = c.get("review") or {}, c.get("preview") or {}
    if pv.get("from") is not None:
        print(f"바뀌는 것: {json.dumps(pv['from'], ensure_ascii=False)} → {json.dumps(pv['to'], ensure_ascii=False)}")
        print(f"보안 검토: {rv.get('direction_label')} · 위험도 {rv.get('code_risk')} · {(c.get('requirements') or {}).get('text')}")
        print("영향: " + " / ".join(pv.get("impacts") or []))
    if pv.get("admin_request"):
        print(pv["admin_request"]["text"])
    if c.get("note"):
        print(c["note"])
    for s in (c.get("execution") or {}).get("steps", []):
        print(f"  $ {s['command']}")
    print(f"spec_hash: {c.get('spec_hash')}")
    return 0
