"""규칙 엔진이 주고받는 데이터 형식."""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import ClassVar


class Severity(str, Enum):
    CRITICAL = "CRITICAL"
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"


@dataclass(frozen=True)
class EnvVar:
    name: str
    value: str | None = None        # 평문 값 (있으면 평문)
    secret_ref: str | None = None   # "시크릿이름:버전" (Secret Manager 참조면)


# ---------------------------------------------------------------- 리소스 스냅숏
# 스냅숏의 KIND 로 어떤 규칙 묶음을 적용할지 정한다 (rules.REGISTRY[KIND]).
# 지금은 Cloud Run 만 점검한다. (Cloud SQL·서브넷 버전은 archive/v1-cloudsql-subnet/ 에 보관)

@dataclass(frozen=True)
class ServiceSnapshot:
    """Cloud Run 서비스 상태."""
    KIND: ClassVar[str] = "cloudrun"

    name: str
    region: str
    revision: str
    ingress: str                     # all | internal | internal-and-cloud-load-balancing
    invoker_members: tuple[str, ...]  # roles/run.invoker 를 가진 주체들
    service_account: str | None      # None 이면 기본 Compute 계정이 쓰인다
    image: str                       # 서비스 템플릿의 이미지 = 다음 배포에 쓰일 '선언된' 값 (태그일 수 있음)
    env: tuple[EnvVar, ...] = ()
    running_image: str = ""          # 리비전에 실제로 고정된 이미지 (Cloud Run 이 배포 시 digest 로 바꿔 저장)


Snapshot = ServiceSnapshot


@dataclass
class Context:
    """규칙이 코드만으로는 알 수 없는 '의도'를 사람이 알려 주는 곳.

    public_services: 일부러 인터넷에 공개한 Cloud Run 서비스 이름 (공개 웹 등)
    """
    public_services: set[str] = field(default_factory=set)


@dataclass(frozen=True)
class Finding:
    rule_id: str
    title: str
    severity: Severity
    passed: bool
    resource: str
    evidence: str
    recommendation: str = ""
    category: str = ""               # 점수 영역 (IAM / NETWORK / DATA / SUPPLY / OPS) — 등록소가 채운다
    resource_type: str = ""          # 리소스 종류 (지금은 cloudrun) — 등록소가 채운다
