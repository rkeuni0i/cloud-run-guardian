"""변경 종류 카탈로그 (기획안 5장 '담당별 툴'·'1차 실행 허용 목록').

위험 담당 에이전트는 위반 항목을 보고 여기 있는 변경 종류로만 '변경 추천 초안'(ChangeDraft)을 만든다.
LLM 이 새 변경 종류나 명령을 지어낼 수 없도록, 초안은 이 표와 CheckResult 의 사실로 코드가 만든다.
Phase 4 에서 변경 종류마다 check · preview · update · verify · rollback 세트를 붙인다.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from ..state import ChangeDraft


@dataclass(frozen=True)
class ChangeKind:
    change_type: str
    label: str
    risk: str                    # 낮음 | 중간 | 높음 | 조직
    allowlisted: bool            # 1차 실행 허용 목록 (5장)
    permission: str = ""         # 실행 계정에 필요한 권한 (예)


KINDS: dict[str, ChangeKind] = {k.change_type: k for k in [
    ChangeKind("enable_data_access_logs", "Data Access 감사 로그 켜기", "낮음", True, "프로젝트 IAM 정책 수정 (감사 설정 한정)"),
    ChangeKind("enable_firewall_logging", "방화벽 규칙 로깅 켜기", "낮음", True, "compute.firewalls.update"),
    ChangeKind("create_security_alert", "보안 이벤트 알림 만들기", "낮음", True, "로그 지표·알림 정책 생성"),
    ChangeKind("enable_api", "보안 API 사용 설정", "낮음", True, "serviceusage.services.enable"),
    ChangeKind("pin_image_digest", "이미지 digest 고정", "낮음", True, "Cloud Run 배포 (같은 이미지)"),
    ChangeKind("binauthz_dryrun", "Binary Authorization 감사 모드", "낮음", True, "Binary Authorization 정책 편집"),
    ChangeKind("harden_bucket", "버킷 균일 액세스·공개 방지", "중간", True, "storage.buckets.update"),
    ChangeKind("set_max_instances", "Cloud Run max-instances 설정", "중간", True, "Cloud Run 배포"),
    ChangeKind("replace_service_account", "전용 서비스 계정으로 교체 (카나리)", "중간", True, "Cloud Run 배포 + 대상 계정 actAs"),
    ChangeKind("migrate_env_to_secret", "평문 환경변수 → Secret Manager (카나리)", "중간", True, "Cloud Run 배포 + 시크릿 IAM"),
    ChangeKind("restrict_cloudrun_exposure", "ingress 제한 / allUsers 해제", "높음", True, "Cloud Run IAM·배포"),
    ChangeKind("replace_basic_role", "IAM 기본 역할 교체·제거", "높음", True, "프로젝트 IAM 정책 수정"),
    ChangeKind("allow_public_invoker", "Cloud Run 공개 호출 허용 (보안 저하)", "높음", True, "Cloud Run IAM"),
    ChangeKind("enable_oslogin", "VM OS Login 켜기", "낮음", False),
    ChangeKind("disable_sa_key", "서비스 계정 키 사용 중지", "중간", False),
    ChangeKind("deploy_review_trigger", "배포 시 자동 점검 트리거", "중간", False),
    ChangeKind("set_build_sa", "Cloud Build 전용 계정 지정", "중간", False),
    ChangeKind("delete_revision", "방치 리비전 삭제", "높음", False),
    ChangeKind("enable_dlp_discovery", "민감 데이터 검색 켜기", "중간", False),
    ChangeKind("save_report", "점검 결과 증적 저장 (로컬 파일)", "낮음", False),
    ChangeKind("admin_request", "조직 관리자 요청서 작성", "조직", False),
]}


def _draft(kind: str, target: dict, item: str, reason: str, agent: str) -> dict:
    k = KINDS[kind]
    return ChangeDraft(change_type=kind, target=target, from_item=item, reason=reason, recommended_by=agent,
                       risk=k.risk, allowlisted=k.allowlisted, label=k.label).to_dict()


def _per_resource(kind: str, key: str, reason: str):
    def make(check: dict, agent: str) -> list[dict]:
        return [_draft(kind, {key: r}, check["item_id"], reason, agent) for r in check.get("resources") or []]
    return make


def _one(kind: str, target: Callable[[dict], dict], reason: str):
    def make(check: dict, agent: str) -> list[dict]:
        return [_draft(kind, target(check), check["item_id"], reason, agent)]
    return make


def _admin(topic: str):
    return _one("admin_request", lambda c: {"topic": topic}, "조직 정책·관리자 영역이라 직접 바꿀 수 없음")


# 항목 → 초안 만들기. 표에 없는 항목(2-5·2-8·3-8·3-9·4-7·5-4·5-5)은 업데이트 툴이 없어 초안을 만들지 않는다.
BUILDERS: dict[str, Callable[[dict, str], list[dict]]] = {
    "1-2": _one("enable_data_access_logs", lambda c: {"services": c["facts"].get("missing", [])}, "Data Access 로그 꺼짐"),
    "1-3": _one("enable_api", lambda c: {"api": "cloudasset.googleapis.com"}, "공개 자원을 한 번에 볼 수 없음"),
    "1-5": _per_resource("enable_firewall_logging", "rule", "인터넷 허용 규칙에 로깅 없음"),
    "1-7": _one("create_security_alert", lambda c: {"kinds": c["facts"].get("missing")
                                                    or list(c["facts"].get("metrics_by_kind", {}))}, "위험 변경 알림 없음"),
    "2-2": _per_resource("harden_bucket", "bucket", "공개 방지·균일 액세스 꺼짐"),
    "2-4": _per_resource("restrict_cloudrun_exposure", "service", "allUsers 공개 또는 ingress all"),
    "2-6": _per_resource("enable_oslogin", "vm", "외부 IP·OS Login·Shielded VM"),
    "2-7": _per_resource("pin_image_digest", "service", "태그 이미지 사용"),
    "3-1": _admin("2단계 인증 강제"),
    "3-2": _per_resource("replace_basic_role", "member", "기본 역할(편집자) 부여"),
    "3-3": _per_resource("replace_service_account", "service", "기본 Compute 계정으로 실행"),
    "3-4": _per_resource("disable_sa_key", "service_account", "사용자 관리 키 존재"),
    "3-5": _per_resource("migrate_env_to_secret", "service", "환경변수에 평문 비밀"),
    "3-7": _admin("도메인 제한 공유 조직 정책"),
    "4-1": _one("enable_api", lambda c: {"api": "containerscanning.googleapis.com"}, "이미지 취약점 스캔 꺼짐"),
    "4-2": _one("deploy_review_trigger", lambda c: {}, "배포 직후 자동 점검 없음"),
    "4-3": _per_resource("set_max_instances", "service", "확장 상한 없음"),
    "4-4": _one("set_build_sa", lambda c: {"accounts": c["facts"].get("default_accounts_used", [])}, "기본 계정으로 빌드"),
    "4-5": _one("binauthz_dryrun", lambda c: {}, "Binary Authorization 미적용"),
    "4-6": _per_resource("delete_revision", "service", "방치된 리비전"),
    "5-1": _one("enable_dlp_discovery", lambda c: {}, "민감 데이터 위치를 모름"),
    "5-2": _admin("리소스 위치 제한 조직 정책"),
    "5-6": _one("save_report", lambda c: {}, "최근 점검 증적 없음"),
}


def recommend(check: dict, agent: str) -> list[dict]:
    """위반(fail) 항목 하나 → 변경 추천 초안들. 위반이 아니면 없음."""
    if check.get("status") != "fail" or check["item_id"] not in BUILDERS:
        return []
    return BUILDERS[check["item_id"]](check, agent)
