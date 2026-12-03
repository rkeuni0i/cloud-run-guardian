"""권한변경 에이전트 상태 (기획안 11장 ChangeRequestState). 체크포인터에 저장되므로 JSON 으로 바꿀 수 있는 값만."""
from __future__ import annotations

import operator
from typing import Annotated, Literal, TypedDict


class ChangeRequestState(TypedDict, total=False):
    cr_id: str
    project: str
    demo: bool
    source: Literal["agent", "user"]
    requester: str
    draft: dict                      # 관리자에게서 받은 초안 (추천 또는 사용자 문장)
    change_type: str
    target: dict
    params: dict                     # 검증된 명세 값 (리전·이미지·계정 이름 등)
    label: str
    kind_risk: str
    intake_by: str
    direction: dict                  # 코드 판정 (improves | neutral | degrades + 전후 규칙 결과)
    preview: dict                    # 영향·비용·롤백·계획 명령
    fingerprint: str                 # 상태 지문 (최신성 확인용)
    snapshot_before: dict            # 실행 전 상태 (롤백 근거)
    review: dict                     # 위험도·대안·설명
    risk: str
    requirements: dict
    spec_hash: str
    approvals: Annotated[list, operator.add]
    status: str
    execution: dict | None
    verification: dict | None
    note: str
