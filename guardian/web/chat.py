"""챗봇 대화 처리 — 규칙 기반 (LLM 아님).

사용자 문장을 몇 가지 의도로 분류하고, 규칙 엔진 결과 + knowledge 설명으로 답을 만든다.
응답은 화면이 그릴 '블록' 목록이다: text / services / overview / report / rule / error

보안:
- gcloud 에 넘기는 서비스 이름은 '실제 목록에 있는 이름'만 허용한다 (입력값 그대로 쓰지 않음).
- 환경변수 값(비밀)은 응답에 절대 넣지 않는다. 근거(evidence)에는 이름만 들어 있다.
"""
from __future__ import annotations

import re
import time
from dataclasses import asdict
from pathlib import Path
from typing import Callable

from ..collect import Runner, cloud_runner, collect, collect_service, list_services
from ..engine import evaluate
from ..knowledge import CONCEPTS, KNOWLEDGE, explain
from ..models import Context, Finding, ServiceSnapshot
from ..scoring import SEVERITY_WEIGHT, score
from ..snapshot import load_fixture

NAME_RE = re.compile(r"^[a-z]([-a-z0-9]{0,61}[a-z0-9])?$")
# \b 는 한글도 '단어 글자'로 봐서 "IAM-02가" 를 못 잡는다 → 영숫자만 경계로 보는 lookaround 사용
RULE_RE = re.compile(r"(?<![A-Za-z0-9])(IAM-0[12]|DATA-01|SUP-02|NET-01)(?![0-9])", re.IGNORECASE)
RULE_KEYWORDS = [
    (re.compile(r"마스터키|기본\s*계정|서비스\s*계정|compute 계정"), "IAM-02"),
    (re.compile(r"평문|api\s*키|비밀번호|시크릿|secret", re.IGNORECASE), "DATA-01"),
    (re.compile(r"태그|digest|다이제스트|latest", re.IGNORECASE), "SUP-02"),
    (re.compile(r"ingress|인그레스|입구", re.IGNORECASE), "NET-01"),
    (re.compile(r"allusers|누구나|공개 호출", re.IGNORECASE), "IAM-01"),
]
# '공개 의도' 를 대화로 알려 주는 표현 (서비스 이름과 함께 쓰였을 때만 반응)
PUBLIC_OFF_RE = re.compile(r"공개\s*(아니|아님|안\s*한|안\s*해|해제|취소|지정\s*해제)|내부\s*(용|전용|에서만)|비공개|공개하면\s*안")
PUBLIC_ON_RE = re.compile(
    r"(일부러|일부로|의도적으로|원래|일부러라도)\s*(다\s*)?(공개|열어)"
    r"|공개(한|된|용|해\s*둔|해\s*놓은)\s*(서비스|웹|사이트|앱|거)"
    r"|공개\s*(웹|사이트|서비스)(이야|야|이에요|예요|입니다|임)"
    r"|공개(해도|돼도)\s*(돼|되|괜찮)|누구나\s*(써도|접속해도)\s*(돼|되|괜찮)"
)
FIXTURES = Path(__file__).resolve().parents[2] / "tests" / "fixtures"
DEMO_CASES = {
    "before": ("gemini-chat", "gemini-chat-00001-8dj", "서비스 계정 교체 전 gemini-chat (실습 당시 실제 설정)"),
    "after": ("gemini-chat", "gemini-chat-00002-lip", "서비스 계정 교체 후 gemini-chat (실습 당시 실제 설정)"),
}
HELP_EXAMPLES = ["내 서비스 목록 보여줘", "전체 점검해줘", "cafe-core 점검해줘", "IAM-02가 뭐야?"]


def text(t: str) -> dict:
    return {"type": "text", "text": t}


def error(t: str) -> dict:
    return {"type": "error", "text": t}


QUESTION_RE = re.compile(r"\?|뭐야|뭔가요|무엇|뭐지|무슨|왜|어떻게|이유|차이|의미|뜻|알려\s*줘|설명")


def qa_block(out: dict) -> dict:
    """지식 답변 에이전트 결과 → 화면 블록 (출처 배지 포함)."""
    keys = ("question", "answer", "approved", "source", "badge", "citations", "related", "candidate_id",
            "candidate_merged", "can_leave_question")
    return {"type": "qa", **{k: out.get(k) for k in keys}}


class ChatEngine:
    def __init__(self, project: str, runner: Runner | None = None, cache_seconds: int = 60,
                 qa: Callable[[str], dict] | None = None):
        self.project = project
        self.runner = runner or cloud_runner(project)
        self.cache_seconds = cache_seconds
        self.qa = qa            # 📚 지식 답변 에이전트 (질문·설명 요청을 넘긴다)
        self._services: list[dict] | None = None
        self._services_at = 0.0

    # ------------------------------------------------------------ 진입점
    def handle(self, message: str, public: set[str]) -> list[dict]:
        msg = (message or "").strip()
        low = msg.lower()
        ctx = Context(public_services=public)
        try:
            if not msg or re.search(r"도움|help|시작|안녕|뭐 할 수", low):
                return self._help()
            if "데모" in msg or "demo" in low:
                return self._demo("after" if re.search(r"후|after", low) else "before", ctx)
            if re.search(r"목록|리스트|list|어떤 서비스|서비스 보여", low):
                return self._list()
            wants_scan = bool(re.search(r"점검|검사|스캔|scan", low))
            if re.search(r"전체|모두|전부|all", low) and wants_scan:
                return self._overview(ctx)
            # 규칙 ID 를 직접 물으면 gcloud 조회 없이 바로 설명한다
            explicit = RULE_RE.search(msg)
            if explicit and not wants_scan:
                return [self._rule_block(explicit.group(1).upper())]
            try:
                svc = self._find_service(low)
            except RuntimeError:
                # "TLS가 뭐야?" 같은 지식 질문은 gcloud 로그인이 없어도 답할 수 있어야 한다
                if wants_scan or not (self.qa and QUESTION_RE.search(msg)):
                    raise
                svc = None
            if svc and (PUBLIC_OFF_RE.search(msg) or PUBLIC_ON_RE.search(msg)):
                return self._declare_public(svc, public, make_public=not PUBLIC_OFF_RE.search(msg))
            if svc:
                return self._scan(svc, ctx)
            # 질문·설명 요청은 지식 답변 에이전트가 먼저 지식베이스에서 찾는다
            answer = self.qa(msg) if self.qa and not wants_scan and QUESTION_RE.search(msg) else None
            if answer and answer["source"] == "kb":
                return [qa_block(answer)]
            rule_id = self._find_rule(msg)
            if rule_id:
                return [self._rule_block(rule_id)]
            if wants_scan:
                return [text("어떤 서비스를 점검할까요? 아래 목록에서 고르거나 이름을 입력해 주세요."), *self._list()]
            if answer:
                return [qa_block(answer)]
            return [text("잘 이해하지 못했어요. 이렇게 물어봐 주세요."), self._examples()]
        except RuntimeError as e:
            return [error(
                f"Google Cloud 조회에 실패했어요: {e}\n"
                "gcloud 로그인이 만료됐을 수 있어요. 터미널에서 `gcloud auth login` 후 다시 시도하거나, "
                "'데모'를 입력해 저장된 실습 데이터로 체험해 보세요."
            )]

    # ------------------------------------------------------------ 의도별 처리
    def _help(self) -> list[dict]:
        return [
            text(f"안녕하세요! **Cloud Run Guardian**입니다. 프로젝트 **{self.project}**의 Cloud Run 서비스를 "
                 "보안 규칙 5개로 점검하고, 어디가 위험한지와 어떻게 고치면 되는지 알려 드려요.\n"
                 "이 도구는 **조회만** 하고 클라우드 설정은 바꾸지 않아요. 수정 명령은 제안이니, 영향 범위를 확인한 뒤 직접 실행하세요."),
            self._examples(),
        ]

    def _examples(self) -> dict:
        return {"type": "suggestions", "items": HELP_EXAMPLES}

    def _services_cached(self) -> list[dict]:
        if self._services is None or time.time() - self._services_at > self.cache_seconds:
            self._services = [s for s in list_services(self.project, self.runner) if NAME_RE.match(s["name"])]
            self._services_at = time.time()
        return self._services

    def _list(self) -> list[dict]:
        items = self._services_cached()
        if not items:
            return [text("이 프로젝트에는 Cloud Run 서비스가 없어요.")]
        return [text(f"Cloud Run 서비스 **{len(items)}개**를 찾았어요. 점검할 서비스를 눌러 보세요."),
                {"type": "services", "items": items}]

    def _find_service(self, low: str) -> dict | None:
        # 서비스 이름처럼 생긴 토큰(하이픈 포함 또는 3자 이상 영소문자)이 있을 때만 목록을 조회한다
        tokens = {t for t in re.findall(r"[a-z][-a-z0-9]*", low) if "-" in t or len(t) >= 3}
        if not tokens:
            return None
        services = self._services_cached()
        # 긴 이름부터 맞춰 'gemini-chat' 이 'chat' 같은 부분 일치에 밀리지 않게 한다
        for s in sorted(services, key=lambda s: -len(s["name"])):
            if s["name"] in tokens:
                return s
        return None

    def _find_rule(self, msg: str) -> str | None:
        m = RULE_RE.search(msg)
        if m:
            return m.group(1).upper()
        for pattern, rule_id in RULE_KEYWORDS:
            if pattern.search(msg):
                return rule_id
        return None

    def _scan(self, svc: dict, ctx: Context) -> list[dict]:
        got = collect_service(self.project, svc["name"], svc["region"], self.runner)
        snap = got.snapshots[0]
        return self._report(snap, evaluate(snap, ctx), ctx, mode="live", warnings=got.warnings,
                            rescan=f"{snap.name} 점검해줘")

    def _declare_public(self, svc: dict, public: set[str], make_public: bool) -> list[dict]:
        """대화로 '일부러 공개한 서비스' 를 지정/해제한다. 실제 저장은 화면(브라우저)이 set_public 블록을 받아 처리."""
        name = svc["name"]
        new_public = (public | {name}) if make_public else (public - {name})
        if make_public:
            note = (f"알겠어요. **{name}**을(를) **일부러 공개한 서비스**로 기억할게요. "
                    "이제 '누구나 호출 가능(IAM-01)'과 '인터넷 입구(NET-01)'는 의도된 설정으로 보고 통과 처리해요.\n"
                    "이 지정은 이 브라우저에만 저장되고, 클라우드 설정은 바뀌지 않아요. "
                    "되돌리려면 '" + name + " 공개 해제'라고 말해 주세요.")
        else:
            note = (f"알겠어요. **{name}**의 공개 지정을 해제했어요. "
                    "이제 allUsers 공개나 ingress all이 있으면 다시 위반으로 표시해요.")
        report = self._scan(svc, Context(public_services=new_public))
        return [{"type": "set_public", "service": name, "value": make_public}, text(note), *report]

    def _overview(self, ctx: Context) -> list[dict]:
        got = collect(self.project, self.runner)
        items = []
        for snap in got.snapshots:
            fs = evaluate(snap, ctx)
            total, _ = score(fs)
            failed = sorted([f for f in fs if not f.passed], key=lambda f: -SEVERITY_WEIGHT[f.severity])
            top = failed[0] if failed else None
            items.append({
                "name": snap.name, "region": snap.region, "score": total, "failed": len(failed),
                "top": {"rule_id": top.rule_id, "severity": top.severity.value,
                        "title": KNOWLEDGE[top.rule_id]["plain_title"]} if top else None,
            })
        items.sort(key=lambda i: (i["score"] if i["score"] is not None else 101))
        worst = items[0] if items else None
        intro = f"서비스 **{len(items)}개**를 모두 점검했어요."
        if worst and worst["failed"]:
            intro += f" 가장 먼저 볼 서비스는 **{worst['name']}**({worst['score']}점)이에요. 눌러서 자세히 확인해 보세요."
        return [text(intro), {"type": "overview", "items": items, "warnings": got.warnings}]

    def _demo(self, case: str, ctx: Context) -> list[dict]:
        service, revision, label = DEMO_CASES[case]
        snap = load_fixture(FIXTURES / service, revision)
        other = "데모 교체 후" if case == "before" else "데모"
        return [
            text(f"저장된 실습 데이터로 보여 드릴게요: **{label}**. "
                 f"비교하려면 '{other}'를 입력해 보세요."),
            *self._report(snap, evaluate(snap, ctx), ctx, mode="demo", warnings=[],
                          rescan="데모 교체 후" if case == "after" else "데모"),
        ]

    # ------------------------------------------------------------ 블록 만들기
    def _report(self, snap: ServiceSnapshot, findings: list[Finding], ctx: Context,
                mode: str, warnings: list[str], rescan: str) -> list[dict]:
        total, cats = score(findings)
        ordered = sorted(findings, key=lambda f: (f.passed, -SEVERITY_WEIGHT[f.severity], f.rule_id))
        failed = [f for f in ordered if not f.passed]
        if not failed:
            summary = f"**{snap.name}**은(는) 5개 규칙을 모두 통과했어요."
        else:
            sev = ", ".join(f"{s} {n}" for s, n in _count_sev(failed))
            top = failed[0]
            summary = (f"**{snap.name}**에서 보안 이슈 **{len(failed)}건**을 찾았어요 ({sev}). "
                       f"가장 먼저 볼 것은 **{KNOWLEDGE[top.rule_id]['plain_title']}**({top.rule_id})이에요.")
        return [text(summary), {
            "type": "report",
            "mode": mode,
            "project": self.project,
            "service": snap.name,
            "region": snap.region,
            "revision": snap.revision,
            "service_account": snap.service_account or "(기본 Compute 계정)",
            "is_public_declared": snap.name in ctx.public_services,
            "score": total,
            "categories": [asdict(c) for c in cats],
            "findings": [_finding_payload(f, snap, self.project) for f in ordered],
            "warnings": warnings,
            "rescan": rescan,   # '공개 서비스로 지정' 후 다시 보낼 문장
        }]

    def _rule_block(self, rule_id: str) -> dict:
        k = KNOWLEDGE[rule_id]
        return {
            "type": "rule", "rule_id": rule_id, **{key: k[key] for key in
                                                  ("plain_title", "what", "analogy", "risk", "when_ok", "steps", "impact")},
            "concepts": [{"name": c, "desc": CONCEPTS.get(c, "")} for c in k["concepts"]],
        }


def _count_sev(findings: list[Finding]) -> list[tuple[str, int]]:
    order = ["CRITICAL", "HIGH", "MEDIUM", "LOW"]
    counts = {s: sum(f.severity.value == s for f in findings) for s in order}
    return [(s, n) for s, n in counts.items() if n]


def _finding_payload(f: Finding, snap: ServiceSnapshot, project: str) -> dict:
    return {
        "rule_id": f.rule_id,
        "title": f.title,
        "severity": f.severity.value,
        "passed": f.passed,
        "category": f.category,
        "evidence": f.evidence,
        "explain": explain(f, snap, project),
    }
