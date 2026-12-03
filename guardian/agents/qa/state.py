"""지식 답변 에이전트 상태 (기획안 11장 QAState)."""
from __future__ import annotations

import operator
from typing import Annotated, Literal, TypedDict


class QAState(TypedDict, total=False):
    question: str                    # 사용자 질문 원문
    context: dict | None             # 승인 화면이면 변경 요청 요약, 점검 결과면 Review 요약 ({type, summary, topic})
    hits: list[dict]                 # 지식베이스 상위 k개 (항목 ID, 점수)
    relevant: bool | None            # relevance_check 결과
    chosen_id: str | None            # 답으로 고른 지식베이스 항목
    relevance_reason: str
    search_query: str | None         # 내부 정보를 뺀 검색어
    redacted: list[str]              # 지운 정보의 종류 (값은 남기지 않음)
    search_text: str                 # 검색 근거 (답변 초안)
    search_sources: list[dict]
    answer: str
    approved: str                # 지식베이스 답변일 때 승인된 원문 (answer 는 이 질문에 맞춘 답)
    source: Literal["kb", "web", "none"]
    citations: list[dict]            # KB 항목 ID·버전 또는 웹 링크
    related: list[dict]              # 관련 지식베이스 항목 (부적합이었지만 가까운 것)
    candidate_id: str | None         # 검색 답변이면 저장된 후보 ID
    candidate_merged: bool
    error: str | None
    trace: Annotated[list[str], operator.add]   # 지나간 노드 (화면 진행 표시·테스트용)
