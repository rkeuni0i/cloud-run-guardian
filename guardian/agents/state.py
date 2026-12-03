"""관리자 그래프 상태와 관리자 ↔ 하위 에이전트가 주고받는 형식 (기획안 4장·11장).

  관리자 → 위험 담당:   Task(agent, scope, inventory_ref, context)
  위험 담당 → 관리자:   Review(area, agent, checks, summary, risk, priority_notes, recommendations)
  관리자 → 권한변경:    ChangeDraft(change_type, target, source, from_item, reason)

상태에는 JSON 으로 바꿀 수 있는 dict 만 둔다 (Phase 4 체크포인터로 저장·재개할 수 있게).
Inventory 객체는 상태에 넣지 않고 inventory_ref(ID)로 가리킨다.
"""
from __future__ import annotations

import operator
from dataclasses import asdict, dataclass, field
from typing import Annotated, Literal, TypedDict

from langgraph.graph.message import add_messages

RiskArea = Literal["visibility", "misconfig", "access", "workload", "compliance"]
Mode = Literal["review", "explain", "remediate", "change", "other"]
RiskLevel = Literal["low", "medium", "high", "critical"]
RISK_LEVELS = ("low", "medium", "high", "critical")
PRIORITIES = ("P0", "P1", "P2")


@dataclass
class Task:
    agent: str                                   # access_agent
    area: str                                    # access
    scope: list[str] = field(default_factory=list)   # 항목 번호 — 비우면 영역 전체
    inventory_ref: str = ""
    context: str = ""                            # 사용자 선언 등 (예: "cafe-core 는 공개 웹")

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class ChangeDraft:
    change_type: str                             # 허용 목록의 변경 종류 (catalog.py)
    target: dict
    source: Literal["agent", "user"] = "agent"
    from_item: str = ""
    reason: str = ""
    recommended_by: str = ""                     # 추천한 위험 담당
    risk: str = ""                               # 낮음 | 중간 | 높음 | 조직
    allowlisted: bool = False                    # 1차 실행 허용 목록에 있는 변경인지
    label: str = ""                              # 화면용 이름 (예: "이미지 digest 고정")

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class Review:
    area: str
    agent: str
    checks: list[dict]                           # CheckResult.to_dict() — 사실은 툴만 말한다
    summary: str
    risk: str                                    # low | medium | high | critical
    priority_notes: list[str] = field(default_factory=list)
    item_notes: dict = field(default_factory=dict)   # {item_id: {priority, reason}} — 우선순위 조정과 사유
    recommendations: list[dict] = field(default_factory=list)  # ChangeDraft (실행 아님)
    interpreted_by: str = "code"                 # code | llm 모델 이름

    def to_dict(self) -> dict:
        return asdict(self)


def merge_dict(a: dict | None, b: dict | None) -> dict:
    """병렬로 돌아온 위험 담당 결과를 영역별로 합친다."""
    return {**(a or {}), **(b or {})}


class GuardianState(TypedDict, total=False):
    request: str                                 # 사용자 요청 원문
    project: str
    service: str                                 # 주면 그 Cloud Run 서비스 하나만 점검 (서비스 관련 항목만)
    public: list[str]                            # 사용자가 '공개 웹'이라고 선언한 Cloud Run 서비스
    demo: bool                                   # 데모 데이터로 실행 중
    prior_reviews: dict                          # 같은 대화의 지난 점검 결과 ("1-2 고쳐 줘", "이 항목 뭐야?" 용)
    mode: Mode
    areas: list[str]                             # 배분할 영역
    items: list[str]                             # 요청에 나온 항목 번호
    question: str                                # 설명 요청이면 지식 답변 에이전트에 넘길 질문
    interpreted_by: str
    inventory_ref: str                           # collect_inventory 결과 ID
    tasks: list[dict]                            # 관리자가 배분한 업무 (Task)
    reviews: Annotated[dict, merge_dict]         # {area: Review} — 병렬 결과 합치기
    priorities: list[dict]
    correlations: list[dict]
    report: dict
    change_drafts: list[dict]                    # 변경 요청으로 넘길 초안
    change_requests: list[str]                   # 넘긴 변경 요청 ID (Phase 4)
    change_results: Annotated[list, operator.add]
    qa: dict                                     # 지식 답변 결과
    answer: str                                  # 최종 답변
    phase: str                                   # start | dispatch | qa | change | done
    turns: int                                   # 관리자 차례 수 (상한)
    errors: Annotated[list, operator.add]
    messages: Annotated[list, add_messages]
