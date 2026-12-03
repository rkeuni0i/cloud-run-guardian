"""툴 계층 공통 (기획안 2장·5장·14장): CheckResult 형식 · 읽기 전용 실행기 · 점검 툴 등록.

  점검 툴(check) = 코드, 결정론적. 같은 Inventory 면 항상 같은 결과.
  - 사실은 툴만 말한다: 에이전트(LLM)는 CheckResult 에 없는 사실을 만들 수 없다.
  - 권한이 없어 못 본 것은 '통과'로 추측하지 않고 manual(수동 확인)로 돌려준다.
  - facts 에는 에이전트가 해석할 구조화 데이터만 넣는다. 비밀 값(환경변수 값 등)은 넣지 않는다.
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any, Callable, Literal

if TYPE_CHECKING:
    from .inventory import Inventory

Status = Literal["pass", "fail", "manual", "na", "error"]
STATUSES: tuple[str, ...] = ("pass", "fail", "manual", "na", "error")
STATUS_LABEL = {"pass": "통과", "fail": "위반", "manual": "수동 확인", "na": "해당 없음", "error": "오류"}

AREAS: dict[str, str] = {
    "visibility": "가시성 부족",
    "misconfig": "잘못된 구성",
    "access": "액세스 관리",
    "workload": "동적 워크로드",
    "compliance": "규정 준수",
}
AREA_AGENT = {a: f"{a}_agent" for a in AREAS}          # visibility → visibility_agent


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


@dataclass
class CheckResult:
    item_id: str                     # 체크리스트 항목 번호 (예: "1-2")
    status: Status
    evidence: str                    # 사람이 읽을 근거 한 줄
    resources: list[str] = field(default_factory=list)   # 관련 자원 (위반이면 위반 자원)
    facts: dict = field(default_factory=dict)            # 에이전트가 해석할 구조화 데이터 (비밀 값 없음)
    checked_at: str = field(default_factory=now_iso)
    tool: str = ""                   # 점검 툴 이름 (등록소가 채움)
    area: str = ""                   # 위험 영역 (등록소가 채움)
    title: str = ""                  # 항목 제목 (등록소가 채움)

    def to_dict(self) -> dict:
        return asdict(self)


# ---------------------------------------------------------------- 조회 실패의 종류
_API_DISABLED_RE = re.compile(r"has not been used|is disabled|SERVICE_DISABLED|API not enabled|it is disabled", re.I)
_PERMISSION_RE = re.compile(r"PERMISSION_DENIED|does not have|permission|forbidden|\b403\b|not authorized|"
                            r"insufficient.*scope|ACCESS_TOKEN_SCOPE_INSUFFICIENT|access scopes", re.I)   # 읽기 전용 범위로 못 읽는 API 포함
_AUTH_RE = re.compile(r"reauthentication|gcloud auth login|no credentialed accounts|active account selected|"
                      r"already authenticated account", re.I)


def classify_error(message: str) -> str:
    """조회 실패 메시지 → api_disabled | permission | auth | other."""
    if _AUTH_RE.search(message):
        return "auth"
    if _API_DISABLED_RE.search(message):
        return "api_disabled"
    if _PERMISSION_RE.search(message):
        return "permission"
    return "other"


class SectionUnavailable(Exception):
    """점검에 필요한 Inventory 영역을 읽지 못함."""

    def __init__(self, section: str, kind: str, message: str):
        super().__init__(f"{section}: {message}")
        self.section, self.kind, self.message = section, kind, message


# ---------------------------------------------------------------- 읽기 전용 실행기 (허용 목록)
# 이 목록에 없는 gcloud 명령은 실행하지 않는다 (create / update / delete / set / add 등 전부 거부).
READ_ONLY_COMMANDS: tuple[tuple[str, ...], ...] = (
    ("projects", "describe"), ("projects", "get-iam-policy"), ("projects", "list"),
    ("services", "list"),
    ("run", "services", "list"), ("run", "services", "describe"), ("run", "services", "get-iam-policy"),
    ("run", "revisions", "list"),
    ("storage", "buckets", "list"),
    ("compute", "firewall-rules", "list"), ("compute", "networks", "list"), ("compute", "instances", "list"),
    ("compute", "project-info", "describe"),
    ("iam", "service-accounts", "list"), ("iam", "service-accounts", "keys", "list"),
    ("secrets", "list"),
    ("logging", "metrics", "list"),
    ("beta", "monitoring", "policies", "list"),
    ("resource-manager", "org-policies", "describe"),
    ("asset", "search-all-iam-policies"),
    ("builds", "list"),
    ("eventarc", "triggers", "list"),
    ("container", "binauthz", "policy", "export"),
    ("billing", "projects", "describe"), ("billing", "budgets", "list"),
    ("scc", "manage", "services", "describe"), ("scc", "findings", "list"),
    ("recommender", "recommendations", "list"),
)
_FORBIDDEN_FLAG_RE = re.compile(r"^--(impersonate-service-account|configuration|account|flags-file)\b")


class ReadOnlyViolation(PermissionError):
    pass


def read_only(runner: Callable[[list[str]], Any]) -> Callable[[list[str]], Any]:
    """runner 를 감싸 허용 목록의 조회 명령만 통과시킨다."""
    def run(args: list[str]) -> Any:
        words = tuple(a for a in args if not a.startswith("-"))
        if not any(words[:len(c)] == c for c in READ_ONLY_COMMANDS):
            raise ReadOnlyViolation(f"읽기 전용 허용 목록에 없는 명령: gcloud {' '.join(args[:4])}")
        if any(_FORBIDDEN_FLAG_RE.match(a) for a in args):
            raise ReadOnlyViolation("계정·설정을 바꾸는 플래그는 쓸 수 없습니다")
        return runner(args)
    run.read_only = True  # type: ignore[attr-defined]
    return run


# ---------------------------------------------------------------- 점검 툴 등록
@dataclass(frozen=True)
class ToolSpec:
    name: str                        # check_audit_logs
    item_id: str                     # 1-2
    area: str                        # visibility
    title: str                       # 항목 제목 (짧게)
    fn: Callable[["Inventory"], CheckResult]
    needs: tuple[str, ...] = ()      # 필요한 Inventory 영역
    auto: bool = True                # False = 항상 수동 확인 항목
    api_disabled: str = "na"         # 필요한 API 가 꺼져 있을 때의 판정 (na | fail)
    description: str = ""

    def run(self, inv: "Inventory") -> CheckResult:
        try:
            r = self.fn(inv)
        except SectionUnavailable as e:
            r = CheckResult(self.item_id, _status_for(e, self.api_disabled), _unavailable_text(e),
                            facts={"unavailable": {"section": e.section, "kind": e.kind,
                                                   **unavailable_help(e.section, e.kind, e.message)}})
        except Exception as e:  # noqa: BLE001 — 한 툴의 오류가 전체 점검을 멈추지 않게
            r = CheckResult(self.item_id, "error", f"점검 중 오류: {type(e).__name__}: {str(e)[:160]}")
        r.tool, r.area, r.title = self.name, self.area, self.title
        if r.item_id != self.item_id:
            r.item_id = self.item_id
        return r


# 읽지 못한 영역 → (무엇, 필요한 역할) — '수동 확인' 항목에 이유와 해결 방법을 붙이기 위해
SECTION_HELP: dict[str, tuple[str, str]] = {
    "project": ("프로젝트 정보", "roles/viewer (뷰어)"),
    "iam_policy": ("프로젝트 IAM 정책", "roles/iam.securityReviewer (보안 검토자)"),
    "services": ("사용 중인 API 목록", "roles/serviceusage.serviceUsageViewer"),
    "run": ("Cloud Run 서비스", "roles/run.viewer"), "run_revisions": ("Cloud Run 리비전", "roles/run.viewer"),
    "buckets": ("Cloud Storage 버킷 설정", "roles/storage.legacyBucketReader 또는 roles/viewer"),
    "firewalls": ("VPC 방화벽 규칙", "roles/compute.viewer"), "networks": ("VPC 네트워크", "roles/compute.viewer"),
    "subnets": ("서브넷", "roles/compute.viewer"), "instances": ("VM 인스턴스", "roles/compute.viewer"),
    "project_metadata": ("프로젝트 메타데이터", "roles/compute.viewer"),
    "service_accounts": ("서비스 계정·키 목록", "roles/iam.serviceAccountViewer"),
    "secrets": ("Secret Manager 시크릿", "roles/secretmanager.viewer"),
    "sql_instances": ("Cloud SQL 인스턴스", "roles/cloudsql.viewer"),
    "log_metrics": ("로그 기반 측정항목", "roles/logging.viewer"), "log_buckets": ("로그 버킷", "roles/logging.viewer"),
    "log_sinks": ("로그 싱크", "roles/logging.viewer"), "alert_policies": ("Monitoring 알림 정책", "roles/monitoring.viewer"),
    "asset_public": ("Cloud Asset Inventory", "roles/cloudasset.viewer"),
    "builds": ("Cloud Build", "roles/cloudbuild.builds.viewer"), "eventarc": ("Eventarc 트리거", "roles/eventarc.viewer"),
    "binauthz": ("Binary Authorization 정책", "roles/binaryauthorization.policyViewer"),
    "billing": ("결제 예산", "결제 계정의 roles/billing.viewer — 결제 관리자에게 요청"),
    "scc_services": ("Security Command Center", "roles/securitycenter.adminViewer — 조직 SCC 면 조직 관리자에게 요청"),
    "scc_findings": ("Security Command Center 발견 항목", "roles/securitycenter.findingsViewer — 조직 SCC 면 조직 관리자에게 요청"),
    "iam_recommendations": ("IAM Recommender", "roles/recommender.iamViewer"),
}


def unavailable_help(section: str, kind: str, message: str) -> dict:
    """읽지 못한 이유와 해결 방법 (화면의 '수동 확인' 항목에 그대로 보여 줌)."""
    what, role = SECTION_HELP.get(section, ("조직 정책", "조직 수준 roles/orgpolicy.policyViewer — 조직 관리자에게 요청")
                                  if section.startswith("org_policy") else (section, "roles/viewer"))
    if SCOPE_RE.search(message):
        return {"reason": f"guardian 은 안전을 위해 '보기 전용' 권한만 받는데, Google 이 {what} 정보는 보기 전용 권한으로 열어 주지 않아요.",
                "fix": "Google Cloud 콘솔에서 직접 확인하세요."}
    if kind == "permission":
        return {"reason": f"{what}을(를) 읽을 권한이 내 계정에 없어요.",
                "fix": f"필요한 역할: {role}. 프로젝트 관리자에게 이 역할(읽기 전용)을 요청하세요. guardian 은 권한을 대신 부여하지 않아요."}
    if kind == "api_disabled":
        return {"reason": f"{what} 관련 API 가 이 프로젝트에서 꺼져 있어요.",
                "fix": "콘솔 'API 및 서비스'에서 사용 설정하거나, 챗봇에 해당 API 를 켜 달라고 요청하세요 (변경 요청 → 승인)."}
    if kind == "auth":
        return {"reason": "로그인이 만료됐거나 gcloud 로그인 정보가 없어요.", "fix": "다시 로그인한 뒤 점검하세요."}
    return {"reason": f"{what} 조회가 실패했어요: {message[:120]}", "fix": "잠시 후 다시 점검하세요. 계속되면 오류 내용을 관리자에게 알려 주세요."}


def _status_for(e: SectionUnavailable, api_disabled: str) -> str:
    return {"permission": "manual", "api_disabled": api_disabled}.get(e.kind, "error")


SCOPE_RE = re.compile(r"ACCESS_TOKEN_SCOPE_INSUFFICIENT|insufficient authentication scopes|access scopes", re.I)


def _unavailable_text(e: SectionUnavailable) -> str:
    if SCOPE_RE.search(e.message):
        what = SECTION_HELP.get(e.section, (e.section, ""))[0]
        return f"보기 전용 권한으로는 Google 이 {what} 정보를 보여 주지 않아요 — Google Cloud 콘솔에서 확인하세요"
    why = {"permission": "권한이 없어 확인하지 못했습니다 (수동 확인 필요)",
           "api_disabled": "관련 API 가 꺼져 있습니다",
           "auth": "gcloud 로그인이 필요합니다 (gcloud auth login)"}.get(e.kind, "조회에 실패했습니다")
    return f"{why} — {e.section}: {e.message[:160]}"


TOOLS: dict[str, ToolSpec] = {}


def check(item_id: str, area: str, title: str, *, needs: tuple[str, ...] = (), auto: bool = True,
          api_disabled: str = "na"):
    """점검 툴 등록. 함수 이름이 툴 이름이 된다 (check_*)."""
    if area not in AREAS:
        raise ValueError(f"알 수 없는 영역: {area}")

    def deco(fn: Callable[["Inventory"], CheckResult]):
        if not fn.__name__.startswith("check_"):
            raise ValueError("점검 툴 이름은 check_ 로 시작해야 합니다")
        if fn.__name__ in TOOLS:
            raise ValueError(f"같은 이름의 점검 툴: {fn.__name__}")
        TOOLS[fn.__name__] = ToolSpec(fn.__name__, item_id, area, title, fn, needs, auto, api_disabled,
                                      (fn.__doc__ or "").strip().split("\n")[0])
        return fn
    return deco


def manual(item_id: str, evidence: str, **facts) -> CheckResult:
    return CheckResult(item_id, "manual", evidence, facts=facts)
