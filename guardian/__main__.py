"""명령줄 실행.

  # 저장된 fixture 폴더(Cloud Run 서비스 하나) 점검
  python -m guardian scan tests/fixtures/cafe-core --revision cafe-core-00006-d9r
  python -m guardian scan tests/fixtures/cafe-core --public cafe-core --json

  # 프로젝트의 모든 Cloud Run 서비스를 gcloud 로 실시간 조회해 점검 + 보안 점수 (읽기 전용)
  python -m guardian scan-live --project <PROJECT_ID> --public cafe-core,gemini-chat
  python -m guardian scan-live --project <PROJECT_ID> --json

  # 웹 챗봇 화면 (내 PC 에서만 열림)
  python -m guardian web --project <PROJECT_ID> --port 8000

  # 보안 체크리스트 31개 항목 점검 (5대 위험 · 읽기 전용)
  python -m guardian check --project <PROJECT_ID>
  python -m guardian check --project <PROJECT_ID> --area access --json

  # Vertex AI LLM 연결 확인 (짧은 호출 1번 · 소액 요금 · 설정 변경 없음)
  python -m guardian llm-check --project <PROJECT_ID>

  # 지식베이스(knowledge_base/ 의 Markdown) 검증·통계·조회
  python -m guardian kb validate
  python -m guardian kb stats
  python -m guardian kb show concept-secret-manager
"""
from __future__ import annotations

import argparse
import json
import os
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


def _origin(url: str) -> str:
    """https://a.b:8443/x → https://a.b:8443 (브라우저 Origin 헤더 모양)."""
    from urllib.parse import urlsplit
    u = urlsplit(url)
    return f"{u.scheme}://{u.netloc}"


def _cmd_llm_usage(args) -> int:
    """LLM 호출 기록 요약 (DB 의 llm_calls 표). 호출 없이 읽기만."""
    import json
    import time
    from pathlib import Path

    from . import llm_usage
    from .agents.qa.candidates import DEFAULT_DB
    db = args.db or os.environ.get("GUARDIAN_DB") or str(DEFAULT_DB)
    if not Path(db).exists():
        print(f"DB 가 없어요: {db}")
        return 2
    log = llm_usage.UsageLog()
    log.attach_db(db)
    args.days = max(1, min(args.days, llm_usage.RETENTION_DAYS))
    s = log.summary(since=time.time() - args.days * 86400)
    if args.json:
        print(json.dumps({"days": args.days, **s}, ensure_ascii=False, indent=1))
        return 0
    t = s["total"]
    print(f"최근 {args.days}일 LLM 호출 {t['calls']}회 (실패 {t['errors']}) · 입력 {t['input_tokens']:,} · "
          f"출력 {t['output_tokens']:,} · 생각 {t['thinking_tokens']:,} 토큰 · 추정 ${t['cost_usd']:.4f}")
    if t["calls"]:
        print(f"{'용도':<20}{'호출':>6}{'실패':>6}{'입력':>10}{'출력+생각':>12}{'p50ms':>8}{'p95ms':>8}{'추정$':>10}")
        for k, r in s["by_purpose"].items():
            print(f"{k:<20}{r['calls']:>6}{r['errors']:>6}{r['input_tokens']:>10,}"
                  f"{r['output_tokens'] + r['thinking_tokens']:>12,}{r['ms_p50'] or 0:>8}{r['ms_p95'] or 0:>8}"
                  f"{r['cost_usd']:>10.4f}")
    print(llm_usage.PRICING_NOTE)
    return 0


def _cmd_llm_check(args) -> int:
    from .web.llm import LLMError, VertexGemini, ping
    project = args.llm_project or args.project
    if not project:
        print("--project 가 필요합니다 (Vertex AI 를 부를 프로젝트)")
        return 2
    try:
        r = ping(VertexGemini(project, model=args.llm_model, location=args.llm_location))
    except LLMError as e:
        if args.json:
            print(json.dumps({"ok": False, "error": str(e)}, ensure_ascii=False, indent=2))
        else:
            print(f"❌ 연결 실패 · 모델 {args.llm_model} · 위치 {args.llm_location} · 프로젝트 {project}\n{e}")
        return 1
    ok = bool(r["reply"])
    if args.json:
        print(json.dumps({"ok": ok, **r}, ensure_ascii=False, indent=2))
    else:
        t = r["tokens"]
        print(f"{'✅ 연결됨' if ok else '⚠️ 응답은 왔지만 답이 비어 있음'} · 모델 {r['model']}"
              f"{' (' + r['model_version'] + ')' if r['model_version'] and r['model_version'] != r['model'] else ''} · 위치 {r['location']} · 프로젝트 {r['project']}")
        print(f"응답: {r['reply'] or '-'} · 종료 사유 {r['finish_reason']} · {r['ms']}ms")
        print(f"토큰: 입력 {t['input']} · 출력 {t['output']} · 생각 {t['thinking']} · 합계 {t['total']}")
    return 0 if ok else 1


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    p = argparse.ArgumentParser(prog="guardian", description="Cloud Run 보안 규칙 점검")
    sub = p.add_subparsers(dest="cmd", required=True)

    scan = sub.add_parser("scan", help="fixture 폴더(Cloud Run 서비스 하나)를 점검")
    scan.add_argument("directory")
    scan.add_argument("--revision", help="이 리비전 설정으로 평가 (예: 수정 전 리비전)")

    live = sub.add_parser("scan-live", help="gcloud 로 프로젝트의 모든 Cloud Run 서비스를 실시간 점검 (읽기 전용)")
    live.add_argument("--project", required=True)

    for sp in (scan, live):
        sp.add_argument("--public", default="", help="의도적으로 공개한 Cloud Run 서비스 이름들 (쉼표 구분)")
        sp.add_argument("--json", action="store_true", help="JSON으로 출력")

    web = sub.add_parser("web", help="웹 챗봇 화면 실행 (http://127.0.0.1:포트)")
    web.add_argument("--project", help="점검할 프로젝트 (--demo-only 가 아니면 필수)")
    web.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8000")),
                     help="포트 (기본 8000, 환경변수 PORT — Cloud Run 이 정해 줌)")
    web.add_argument("--host", default=os.environ.get("GUARDIAN_HOST", "127.0.0.1"),
                     help="듣는 주소 (기본 127.0.0.1 = 이 PC 만). 컨테이너에서는 0.0.0.0")
    web.add_argument("--demo-only", action="store_true",
                     help="공개 데모: 데모 데이터만 · LLM·로그인·실제 실행·업로드·관리자 없음 · 방문자별 분리")
    from .web.llm import add_llm_args
    add_llm_args(web, project_help="Vertex AI 를 부를(요금이 나가는) 프로젝트 (기본: --project)")
    web.add_argument("--no-llm", action="store_true", help="LLM 없이 규칙 기반 챗봇만 사용")
    web.add_argument("--oauth-client", default=os.environ.get("GUARDIAN_OAUTH_CLIENT_FILE") or None,
                     help="Google OAuth 클라이언트 JSON 경로 → Google 로그인 필수 (환경변수 GUARDIAN_OAUTH_CLIENT_FILE)")
    web.add_argument("--admins", default=os.environ.get("GUARDIAN_ADMINS", ""),
                     help="관리자 Google 이메일 (쉼표 구분, 환경변수 GUARDIAN_ADMINS)")
    web.add_argument("--execute", default=os.environ.get("GUARDIAN_EXECUTE_PROJECTS", ""),
                     help="승인된 변경을 실제로 실행할 프로젝트 (쉼표 구분, 환경변수 GUARDIAN_EXECUTE_PROJECTS). "
                          "비우면 --project. 실행은 guardian-executor 서비스 계정 가장으로만")
    web.add_argument("--dry-run", action="store_true",
                     help="비상용: 승인해도 실행하지 않고 명령만 만든다 (기본은 실제 실행)")
    web.add_argument("--execute-kinds", default=os.environ.get("GUARDIAN_EXECUTE_KINDS", "enable_firewall_logging,enable_api"),
                     help="실제 실행할 변경 종류 (실행 계정에 권한을 준 것만, 기본: 방화벽 로깅·API 사용 설정)")
    web.add_argument("--public-url", default=os.environ.get("GUARDIAN_PUBLIC_URL") or None,
                     help="브라우저로 여는 주소 (기본 http://127.0.0.1:포트). OAuth 리디렉션 URI 는 이 주소 + /auth/callback")

    ping = sub.add_parser("llm-check", help="Vertex AI LLM 연결 확인 (짧은 호출 1번, 소액 요금, 설정 변경 없음)")
    ping.add_argument("--project", help="Vertex AI 를 부를 프로젝트 (또는 --llm-project / GUARDIAN_LLM_PROJECT)")
    add_llm_args(ping, project_help="Vertex AI 를 부를 프로젝트")
    ping.add_argument("--json", action="store_true", help="JSON으로 출력")

    usage = sub.add_parser("llm-usage", help="LLM 호출 기록 요약: 용도별 호출·토큰·응답 시간·추정 비용 (읽기만)")
    usage.add_argument("--days", type=int, default=7, help="최근 며칠 (기본 7, 최대 90)")
    usage.add_argument("--db", help="DB 파일 (기본 GUARDIAN_DB 또는 data/guardian.db)")
    usage.add_argument("--json", action="store_true", help="JSON으로 출력")

    from .kb import cli as kb_cli
    kb_cli.add_parser(sub)
    from .tools import cli as check_cli
    check_cli.add_parser(sub)
    from .agents import cli as agent_cli
    agent_cli.add_parser(sub)
    from .agents.permission_change import cli as changes_cli
    changes_cli.add_parser(sub)

    args = p.parse_args(argv)
    if args.cmd == "kb":
        return kb_cli.run(args)
    if args.cmd == "check":
        return check_cli.run(args)
    if args.cmd == "agent":
        return agent_cli.run(args)
    if args.cmd == "changes":
        return changes_cli.run(args)
    if args.cmd == "llm-usage":
        return _cmd_llm_usage(args)
    if args.cmd == "llm-check":
        return _cmd_llm_check(args)
    if args.cmd == "web":
        import uvicorn

        from .web.app import create_app
        if args.demo_only:
            from .tools.demo import DEMO_PROJECT
            base_url = (args.public_url or f"http://127.0.0.1:{args.port}").rstrip("/")
            print(f"Cloud Run Guardian 공개 데모: {base_url} · 듣는 주소 {args.host}:{args.port}")
            print("  데모 데이터만 · LLM 없음 · 로그인 없음 · 실제 실행 없음 (승인해도 명령만) · 업로드·관리자 닫힘")
            app = create_app(DEMO_PROJECT, demo_only=True, secure_cookies=base_url.startswith("https://"),
                             public_origin=_origin(base_url) if args.public_url else None)
            uvicorn.run(app, host=args.host, port=args.port, log_level="warning", access_log=False)
            return 0
        if not args.project:
            print("--project 가 필요해요 (또는 --demo-only)")
            return 2
        llm = None
        if not args.no_llm:
            from .web.llm import VertexGemini
            llm = VertexGemini(args.llm_project or args.project, model=args.llm_model, location=args.llm_location)
        base_url = (args.public_url or f"http://127.0.0.1:{args.port}").rstrip("/")
        auth = None
        if args.oauth_client:
            from .web.auth import AuthConfig, AuthError, GoogleOAuth, TokenGcloud
            try:
                oauth = GoogleOAuth.from_client_file(args.oauth_client, f"{base_url}/auth/callback")
            except (AuthError, OSError, ValueError) as e:
                print(f"OAuth 클라이언트 설정 오류: {e}")
                return 2
            admins = AuthConfig.parse_admins(args.admins)
            # 사용자 토큰으로 조회: 기본은 REST 직접 호출, GUARDIAN_RUNNER=gcloud 이면 예전처럼 gcloud 프로그램으로
            from .rest import TokenRest
            reader = TokenGcloud() if os.environ.get("GUARDIAN_RUNNER", "rest").lower() == "gcloud" else TokenRest()
            auth = AuthConfig(oauth=oauth, admins=admins, secure_cookies=base_url.startswith("https://"), gcloud=reader)
        executor = None
        exec_projects = set() if args.dry_run else ({x.strip() for x in args.execute.split(",") if x.strip()} or {args.project})
        if exec_projects:
            from .agents.permission_change.identity import GcloudExecutor, executor_account
            executor = GcloudExecutor(exec_projects, kinds={k.strip() for k in args.execute_kinds.split(",") if k.strip()})
        print(f"Cloud Run Guardian 웹 화면: {base_url}  (종료: Ctrl+C)")
        if executor:
            print("변경 실행: 실제 실행 · " + ", ".join(f"{p} → {executor_account(p)} 가장" for p in sorted(exec_projects))
                  + f" · 실행 종류 {', '.join(sorted(executor.kinds))}")
            for p in sorted(exec_projects):
                ok, why = executor.ready(p)
                print(f"  실행 계정 가장 확인 ({p}): " + ("가능" if ok else f"불가 — 승인해도 실행하지 않아요 ({why})"))
        else:
            print("변경 실행: 꺼짐 (--dry-run · 승인해도 명령만 생성)")
        print("조회 방식: " + ("gcloud 프로그램 (GUARDIAN_RUNNER=gcloud)" if os.environ.get("GUARDIAN_RUNNER", "rest").lower() == "gcloud"
                               else "Google API 직접 호출 (REST · 읽기 전용)"))
        print("로그인: " + (f"Google 로그인 필수 · 관리자 {len(auth.admins)}명 · 조회는 각 사용자 본인 권한(읽기 전용)"
                            if auth else "없음 (내 PC 전용 · 이 PC 의 gcloud 계정으로 조회)"))
        if auth and not auth.admins:
            print("  ! 관리자 이메일이 없어요 (--admins 또는 GUARDIAN_ADMINS). 관리자 화면을 쓸 수 없습니다.")
        print("LLM: " + (f"Vertex AI {llm.model} · 위치 {llm.location} · 프로젝트 {llm.project} (호출한 만큼 요금)"
                         if llm else "없음 (규칙 기반 챗봇 · 지식베이스만)"))
        # access_log=False: 접속 IP·경로가 서버 로그에 남지 않게 (개인정보 최소 수집)
        uvicorn.run(create_app(args.project, llm=llm, auth=auth, executor=executor,
                               public_origin=_origin(base_url) if args.public_url else None),
                    host=args.host, port=args.port,
                    log_level="warning", access_log=False)
        return 0
    ctx = Context(public_services={x for x in args.public.split(",") if x})
    return _cmd_scan(args, ctx) if args.cmd == "scan" else _cmd_scan_live(args, ctx)


if __name__ == "__main__":
    raise SystemExit(main())
