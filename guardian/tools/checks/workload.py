"""④ 워크로드 담당(workload_agent)의 점검 툴 — 이미지 스캔, 배포 파이프라인, 확장 상한, 방치 자원 (4-1~4-7)."""
from __future__ import annotations

from ..base import CheckResult, check, manual
from ..inventory import Inventory

DEFAULT_MAX_INSTANCES = 100       # Cloud Run 기본 상한 — 이 값 이상이면 '상한을 정하지 않음'과 같다
KEEP_INACTIVE_REVISIONS = 3       # 롤백용으로 남겨 둘 만한 비활성 리비전 수
DEFAULT_BUILD_SA_SUFFIXES = ("@cloudbuild.gserviceaccount.com", "-compute@developer.gserviceaccount.com")


@check("4-1", "workload", "이미지 취약점 스캔", needs=("services",))
def check_image_scanning(inv: Inventory) -> CheckResult:
    """Artifact Registry 자동 취약점 스캔(Container Scanning API)이 켜져 있는지."""
    apis = inv.enabled_apis()
    facts = {"containerscanning": "containerscanning.googleapis.com" in apis,
             "ondemandscanning": "ondemandscanning.googleapis.com" in apis,
             "artifactregistry": "artifactregistry.googleapis.com" in apis}
    if facts["containerscanning"]:
        return CheckResult("4-1", "pass", "Container Scanning API 켜짐 (푸시하는 이미지 자동 스캔)", facts=facts)
    return CheckResult("4-1", "fail", "Container Scanning API 꺼짐 — 이미지 취약점(CVE)을 자동으로 보지 않음",
                       facts=facts)


@check("4-2", "workload", "배포 시 자동 점검", needs=("eventarc",), api_disabled="fail")
def check_auto_review(inv: Inventory) -> CheckResult:
    """Cloud Run 배포 감사 로그에 반응하는 Eventarc 트리거(배포 직후 자동 점검)가 있는지."""
    triggers = inv.section("eventarc")
    hits = [t["name"] for t in triggers
            if t["filters"].get("type") == "google.cloud.audit.log.v1.written"
            and t["filters"].get("serviceName") == "run.googleapis.com"]
    facts = {"triggers": [t["name"] for t in triggers], "deploy_review_triggers": hits}
    if hits:
        return CheckResult("4-2", "pass", f"배포 감사 로그 트리거 {len(hits)}개", facts=facts)
    return CheckResult("4-2", "fail", "Cloud Run 배포에 반응하는 자동 점검 트리거 없음", facts=facts)


@check("4-3", "workload", "확장 상한", needs=("run",))
def check_max_instances(inv: Inventory) -> CheckResult:
    """Cloud Run 서비스마다 max-instances 를 기본값(100)보다 낮게 정했는지 (비용 폭주·DoS 방지)."""
    services = inv.section("run")
    values = {s["name"]: s["max_scale"] for s in services}
    bad = [n for n, v in values.items() if not str(v or "").isdigit() or int(v) >= DEFAULT_MAX_INSTANCES]
    facts = {"max_instances": values, "default": DEFAULT_MAX_INSTANCES}
    if not services:
        return CheckResult("4-3", "na", "Cloud Run 서비스 없음", facts=facts)
    if bad:
        return CheckResult("4-3", "fail", "상한이 없거나 기본값(100) 이상: "
                           + ", ".join(f"{n}={values[n] or '미설정'}" for n in bad), bad, facts)
    return CheckResult("4-3", "pass", f"Cloud Run {len(services)}개 모두 상한 설정", facts=facts)


@check("4-4", "workload", "Cloud Build 전용 계정", needs=("builds", "iam_policy", "project"))
def check_build_sa(inv: Inventory) -> CheckResult:
    """최근 빌드가 기본 계정(Cloud Build 기본·Compute 기본)이 아닌 전용 계정으로 실행됐는지."""
    builds = inv.section("builds")
    used = sorted({b["service_account"] for b in builds if b["service_account"]})
    default_used = [sa for sa in used if sa.endswith(DEFAULT_BUILD_SA_SUFFIXES)]
    num = inv.project_number
    legacy = f"serviceAccount:{num}@cloudbuild.gserviceaccount.com" if num else None
    legacy_roles = [b.get("role") for b in inv.section("iam_policy")["bindings"] if legacy and legacy in b.get("members", [])]
    facts = {"recent_builds": len(builds), "build_accounts": used, "default_accounts_used": default_used,
             "legacy_cloudbuild_sa_roles": legacy_roles}
    if not builds:
        if "roles/editor" in legacy_roles:
            return CheckResult("4-4", "fail", "빌드 기록은 없지만 Cloud Build 기본 계정이 편집자", [legacy], facts)
        return CheckResult("4-4", "na", "최근 빌드 기록 없음", facts=facts)
    if default_used:
        return CheckResult("4-4", "fail", f"기본 계정으로 빌드: {', '.join(default_used)}", default_used, facts)
    if not used:
        return manual("4-4", "빌드 기록에 실행 계정이 표시되지 않음 (Cloud Build 설정에서 확인)", **facts)
    return CheckResult("4-4", "pass", f"최근 빌드 {len(builds)}개가 전용 계정 사용", facts=facts)


@check("4-5", "workload", "Binary Authorization", needs=("services", "binauthz", "run"), api_disabled="fail")
def check_binauthz(inv: Inventory) -> CheckResult:
    """Binary Authorization 이 켜져 있고 정책이 '모두 허용'이 아니며, Cloud Run 이 정책을 쓰는지."""
    if "binaryauthorization.googleapis.com" not in inv.enabled_apis():
        return CheckResult("4-5", "fail", "Binary Authorization API 꺼짐", facts={"api": False})
    pol = inv.section("binauthz")
    services = inv.get("run") or []
    without = [s["name"] for s in services if not s["binauthz"]]
    facts = {"api": True, "policy": pol, "services_without_binauthz": without}
    if pol["evaluation_mode"] in ("", "ALWAYS_ALLOW"):
        return CheckResult("4-5", "fail", "기본 정책이 '모두 허용'(ALWAYS_ALLOW)", facts=facts)
    if pol["enforcement_mode"] == "DRYRUN_AUDIT_LOG_ONLY":
        return CheckResult("4-5", "fail", "감사 모드(차단하지 않고 기록만) — 검증 안 된 이미지도 배포됨", facts=facts)
    if without:
        return CheckResult("4-5", "fail", f"Binary Authorization 을 쓰지 않는 Cloud Run: {', '.join(without)}",
                           without, facts)
    return CheckResult("4-5", "pass", "정책 강제 + Cloud Run 모두 적용", facts=facts)


@check("4-6", "workload", "방치 자원 정리", needs=("run", "run_revisions"))
def check_stale_resources(inv: Inventory) -> CheckResult:
    """트래픽을 받지 않는 리비전이 서비스마다 3개를 넘게 쌓였는지 (롤백용 몇 개만 남기고 정리)."""
    services = inv.section("run")
    revisions = inv.section("run_revisions")
    serving = {t["revision"] for s in services for t in s["traffic"] if t["revision"]}
    inactive: dict[str, int] = {}
    for r in revisions:
        if r["name"] not in serving:
            inactive[r["service"]] = inactive.get(r["service"], 0) + 1
    bad = {k: v for k, v in inactive.items() if v > KEEP_INACTIVE_REVISIONS}
    no_traffic = [s["name"] for s in services if not any(t["percent"] for t in s["traffic"])]
    facts = {"inactive_revisions": inactive, "keep": KEEP_INACTIVE_REVISIONS, "services_without_traffic": no_traffic,
             "revisions": len(revisions)}
    if not services:
        return CheckResult("4-6", "na", "Cloud Run 서비스 없음", facts=facts)
    if bad or no_traffic:
        parts = [f"{k} 비활성 리비전 {v}개" for k, v in bad.items()] + [f"{n} 트래픽 0%" for n in no_traffic]
        return CheckResult("4-6", "fail", " · ".join(parts), sorted(set(bad) | set(no_traffic)), facts)
    return CheckResult("4-6", "pass", f"서비스별 비활성 리비전 {KEEP_INACTIVE_REVISIONS}개 이하", facts=facts)


@check("4-7", "workload", "런타임 위협 탐지", needs=("scc_services",), api_disabled="fail")
def check_threat_detection(inv: Inventory) -> CheckResult:
    """SCC Container/Event Threat Detection 이 켜져 있는지 (Premium 이상 필요할 수 있음)."""
    states = inv.section("scc_services")
    on = [k for k, v in states.items() if v == "ENABLED"]
    facts = {"services": states, "paid_tier_may_be_required": True}
    if on:
        return CheckResult("4-7", "pass", f"런타임 위협 탐지 켜짐: {', '.join(on)}", facts=facts)
    return CheckResult("4-7", "fail", "Container/Event Threat Detection 꺼짐 (유료 등급 검토 · 무료 대안은 1-7 알림)",
                       facts=facts)
