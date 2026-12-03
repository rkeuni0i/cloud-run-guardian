"""분석(프로젝트 실시간 / 폴더 업로드 / 데모) 실행과 결과 보관.

결과는 이 PC 의 서버 메모리에만 최근 20개를 보관한다 (디스크 저장 없음).
보관하는 스냅숏에는 환경변수 값이 들어 있을 수 있지만 화면(API 응답)으로는 보내지 않는다.
'공개 서비스로 지정' 같은 맥락이 바뀌면 보관된 스냅숏으로 다시 판정한다 (gcloud 재조회 없음).
"""
from __future__ import annotations

import re
import uuid
from collections import OrderedDict
from dataclasses import dataclass, field
from pathlib import Path

from ..engine import evaluate
from ..knowledge import KNOWLEDGE, explain
from ..models import Context, Finding, ServiceSnapshot
from ..snapshot import load_fixture
from .graph import build_graph, build_service_tree, service_summaries

FIXTURES = Path(__file__).resolve().parents[2] / "tests" / "fixtures"
DEMO = [  # 서비스 계정 교체 실습 당시 '교체 전' 실제 설정
    ("cafe-core", "cafe-core-00006-d9r"),
    ("gemini-chat", "gemini-chat-00001-8dj"),
    ("syncspace-360", "syncspace-360-00006-9g4"),
    ("minutes-agent", None),
]


@dataclass
class Analysis:
    id: str
    source_type: str            # project | upload | demo
    label: str
    project_for_commands: str
    snapshots: list[ServiceSnapshot]
    iam_unknown: set[str] = field(default_factory=set)
    warnings: list[str] = field(default_factory=list)
    stats: dict = field(default_factory=dict)
    findings: list[Finding] = field(default_factory=list)
    public: set[str] = field(default_factory=set)

    def evaluate(self, public: set[str]) -> None:
        self.public = set(public)
        ctx = Context(public_services=self.public)
        out = []
        for s in self.snapshots:
            fs = evaluate(s, ctx)
            if s.name in self.iam_unknown:   # 호출 권한을 모르면 IAM-01 은 판정하지 않음
                fs = [f for f in fs if f.rule_id != "IAM-01"]
            out.extend(fs)
        self.findings = out

    def payload(self) -> dict:
        sub = {"project": "Google Cloud 프로젝트 · 실시간 조회", "upload": "업로드한 설정 파일",
               "demo": "데모 · 실습 당시 교체 전 설정"}[self.source_type]
        summaries = service_summaries(self.snapshots, self.findings, self.public)
        args = (self.label, sub, self.snapshots, self.findings, self.project_for_commands, self.public)
        return {
            "analysis_id": self.id,
            "source": {"type": self.source_type, "label": self.label},
            "graph": build_graph(*args),                          # 영역별 보기
            "graph_service": build_service_tree(*args, summaries),  # 서비스별 보기
            "services": summaries,                                # 서비스 선택 막대 · 서비스 상세
            "warnings": self.warnings,
            "stats": self.stats,
        }

    def find(self, rule_id: str, service: str) -> tuple[Finding, ServiceSnapshot] | None:
        snap = next((s for s in self.snapshots if s.name == service), None)
        f = next((f for f in self.findings if f.rule_id == rule_id and f.resource.split(" (")[0] == service), None)
        return (f, snap) if f and snap else None


class AnalysisStore:
    def __init__(self, keep: int = 20):
        self.keep = keep
        self._items: OrderedDict[str, Analysis] = OrderedDict()

    def add(self, source_type: str, label: str, project_for_commands: str, snapshots: list[ServiceSnapshot],
            public: set[str], iam_unknown: set[str] | None = None, warnings: list[str] | None = None,
            stats: dict | None = None) -> Analysis:
        a = Analysis(uuid.uuid4().hex, source_type, label, project_for_commands, snapshots,
                     iam_unknown or set(), warnings or [], stats or {})
        a.evaluate(public)
        self._items[a.id] = a
        while len(self._items) > self.keep:
            self._items.popitem(last=False)
        return a

    def get(self, analysis_id: str) -> Analysis | None:
        return self._items.get(analysis_id)

    def service_names(self) -> list[str]:
        """보관 중인 분석의 서비스 이름들 — 웹 검색 전에 지울 내부 이름으로 쓴다."""
        return sorted({s.name for a in list(self._items.values()) for s in a.snapshots})


def demo_snapshots() -> list[ServiceSnapshot]:
    return [load_fixture(FIXTURES / svc, rev) for svc, rev in DEMO]


# ------------------------------------------------------------ 선택한 취약점에 대한 챗봇 답변

ADVICE_RE = {
    "risk": re.compile(r"위험|왜|무슨 일|공격|피해"),
    "fix": re.compile(r"고치|해결|방법|개선|어떻게|조치|명령"),
    "impact": re.compile(r"영향|바꾸면|주의|끊기|장애|롤백"),
}


def wants_advice(message: str) -> bool:
    return not message.strip() or any(p.search(message) for p in ADVICE_RE.values())


def focus_answer(a: Analysis, rule_id: str, service: str | None, message: str) -> list[dict]:
    k = KNOWLEDGE.get(rule_id)
    if not k:
        return [{"type": "error", "text": "선택한 취약점을 찾지 못했어요. 그래프에서 다시 선택해 주세요."}]
    pair = a.find(rule_id, service) if service else None
    target = f"**{service}**의 " if service else ""
    ex = explain(pair[0], pair[1], a.project_for_commands) if pair else {**k, "commands": []}
    blocks: list[dict] = []
    asked = {key for key, p in ADVICE_RE.items() if p.search(message)} or {"summary"}

    if "summary" in asked:
        lines = [f"{target}**{k['plain_title']}**({rule_id}) 이야기네요."]
        if pair:
            lines.append(f"근거: `{pair[0].evidence}`")
        lines += [k["what"], f"비유: {k['analogy']}"]
        blocks.append({"type": "text", "text": "\n".join(lines)})
    if "risk" in asked:
        t = f"**예상 위험**\n{k['risk']}"
        if k.get("when_ok"):
            t += f"\n괜찮은 경우: {k['when_ok']}"
        blocks.append({"type": "text", "text": t})
    if "fix" in asked:
        steps = "\n".join(f"{i}. {s}" for i, s in enumerate(k["steps"], 1))
        blocks.append({"type": "text", "text": f"**개선 방향**\n{steps}"})
        if ex.get("commands"):
            blocks.append({"type": "commands", "items": ex["commands"]})
    if "impact" in asked or "fix" in asked:
        blocks.append({"type": "text", "text": f"**바꾸면 영향받는 것**\n{k['impact']}\n"
                                               "이 화면은 아무것도 실행하지 않아요. 교육기관 계정이라면 담당자와 먼저 확인하세요."})
    blocks.append({"type": "suggestions", "items": ["왜 위험해?", "어떻게 고쳐?", "바꾸면 뭐가 영향받아?"]})
    return blocks
