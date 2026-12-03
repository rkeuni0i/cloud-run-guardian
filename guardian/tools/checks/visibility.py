"""① 가시성 담당(visibility_agent)의 점검 툴 — "무엇이 안 보이는가" (체크리스트 1-2·1-3·1-5·1-7·1-8)."""
from __future__ import annotations

import re

from ..base import CheckResult, check, manual
from ..inventory import Inventory

# Data Access 로그를 켜야 하는 중요 서비스 (체크리스트 1-2)
IMPORTANT_AUDIT_SERVICES = ("iam.googleapis.com", "secretmanager.googleapis.com", "sqladmin.googleapis.com",
                            "storage.googleapis.com")
ALWAYS_CHECK = {"iam.googleapis.com"}

# 위험 변경 알림 (체크리스트 1-7): 종류 → 로그 필터에서 찾을 표현
ALERT_KINDS = {
    "IAM 정책 변경": re.compile(r"SetIamPolicy", re.I),
    "방화벽 변경": re.compile(r"compute\.firewalls|gce_firewall_rule", re.I),
    "서비스 계정 키 생성": re.compile(r"CreateServiceAccountKey", re.I),
    "감사 설정 변경": re.compile(r"auditConfigDeltas|AuditConfig", re.I),
}
_INTERNET = {"0.0.0.0/0", "::/0"}


@check("1-2", "visibility", "Data Access 감사 로그", needs=("iam_policy", "services"))
def check_audit_logs(inv: Inventory) -> CheckResult:
    """중요 서비스(IAM·Secret Manager·Cloud SQL·Storage)의 Data Access(데이터 읽기) 감사 로그가 켜져 있는지."""
    configs = inv.section("iam_policy")["auditConfigs"]
    by_service: dict[str, set[str]] = {}
    for c in configs:
        by_service.setdefault(c.get("service", ""), set()).update(
            x.get("logType", "") for x in c.get("auditLogConfigs", []) or [])
    everywhere = by_service.get("allServices", set())
    enabled = set(inv.get("services") or [])
    targets = [s for s in IMPORTANT_AUDIT_SERVICES if s in ALWAYS_CHECK or not enabled or s in enabled]
    missing = [s for s in targets if "DATA_READ" not in (by_service.get(s, set()) | everywhere)]
    facts = {"data_access": {k: sorted(v) for k, v in by_service.items()}, "checked_services": targets,
             "missing": missing, "admin_activity": "always"}
    if not configs:
        return CheckResult("1-2", "fail", "auditConfigs 없음 (Data Access 로그 꺼짐)",
                           [f"projects/{inv.project}"], facts)
    if missing:
        return CheckResult("1-2", "fail", f"Data Access(DATA_READ) 꺼진 중요 서비스: {', '.join(missing)}",
                           [f"projects/{inv.project}"], facts)
    return CheckResult("1-2", "pass", f"중요 서비스 {len(targets)}개 모두 Data Access 로그 켜짐", facts=facts)


@check("1-3", "visibility", "공개 자원 목록", needs=("services", "asset_public", "run", "buckets"), api_disabled="fail")
def check_public_resources(inv: Inventory) -> CheckResult:
    """Cloud Asset Inventory 로 allUsers·allAuthenticatedUsers 에 열린 자원을 한 번에 볼 수 있는지 (+ 공개 자원 목록)."""
    asset_on = "cloudasset.googleapis.com" in inv.enabled_apis()
    # 서비스별 대체 확인 (Asset API 가 꺼져 있어도 아는 만큼은 보여 준다)
    fallback = [f"run:{s['name']}" for s in inv.get("run") or []
                if {"allUsers", "allAuthenticatedUsers"} & set(s["invoker_members"])]
    fallback += [f"bucket:{b['name']} (공개 방지 꺼짐)" for b in inv.get("buckets") or []
                 if b["public_access_prevention"] != "enforced"]
    if not asset_on:
        return CheckResult("1-3", "fail",
                           "Cloud Asset API 꺼짐 — 프로젝트 전체의 공개 자원을 한 번에 볼 수 없음"
                           + (f" (서비스별 확인으로 찾은 공개 가능 자원 {len(fallback)}개)" if fallback else ""),
                           fallback, {"asset_api": False, "fallback_public": fallback})
    public = inv.section("asset_public")
    return CheckResult("1-3", "pass",
                       f"Cloud Asset 으로 공개 자원 목록 파악 가능 — 현재 공개 자원 {len(public)}개",
                       public, {"asset_api": True, "public_resources": public})


@check("1-5", "visibility", "방화벽 로깅", needs=("firewalls",))
def check_firewall_logging(inv: Inventory) -> CheckResult:
    """인터넷(0.0.0.0/0)에서 들어오는 허용 규칙에 방화벽 로깅이 켜져 있는지."""
    rules = inv.section("firewalls")
    important = [r for r in rules if r["direction"] == "INGRESS" and not r["disabled"] and not r["denied"]
                 and _INTERNET & set(r["source_ranges"])]
    no_log = [r["name"] for r in important if not r["logging"]]
    facts = {"internet_ingress_rules": [r["name"] for r in important], "without_logging": no_log,
             "total_rules": len(rules)}
    if not important:
        return CheckResult("1-5", "pass", "인터넷에서 들어오는 허용 규칙 없음", facts=facts)
    if no_log:
        return CheckResult("1-5", "fail", f"인터넷 허용 규칙 {len(important)}개 중 로깅 꺼짐 {len(no_log)}개",
                           no_log, facts)
    return CheckResult("1-5", "pass", f"인터넷 허용 규칙 {len(important)}개 모두 로깅 켜짐", facts=facts)


@check("1-7", "visibility", "위험 변경 알림", needs=("log_metrics", "alert_policies"))
def check_security_alerts(inv: Inventory) -> CheckResult:
    """IAM 정책·방화벽·서비스 계정 키·감사 설정 변경에 로그 기반 알림이 걸려 있는지."""
    metrics = inv.section("log_metrics")
    metric_kinds = {k: [m["name"] for m in metrics if p.search(m["filter"])] for k, p in ALERT_KINDS.items()}
    policies = inv.get("alert_policies")
    if policies is None:   # 알림 정책을 읽지 못함 (beta 구성요소·권한)
        covered = [k for k, v in metric_kinds.items() if v]
        missing = [k for k in ALERT_KINDS if k not in covered]
        facts = {"metrics_by_kind": metric_kinds, "alert_policies": "unavailable"}
        if missing:
            return CheckResult("1-7", "fail", f"로그 기반 측정항목이 없는 위험 변경: {', '.join(missing)}",
                               facts=facts)
        why = inv.errors.get("alert_policies")
        return manual("1-7", "측정항목 4종은 있음 — 알림 정책을 읽지 못해 연결 여부는 콘솔에서 확인"
                      + (f" ({why.message[:80]})" if why else ""), **facts)
    alerted: dict[str, list[str]] = {}
    for kind, pat in ALERT_KINDS.items():
        names = metric_kinds[kind]
        for p in policies:
            if not p["enabled"]:
                continue
            if any(pat.search(f) or any(f"user/{n}" in f for n in names) for f in p["filters"]):
                alerted.setdefault(kind, []).append(p["name"])
    missing = [k for k in ALERT_KINDS if k not in alerted]
    facts = {"metrics_by_kind": metric_kinds, "alerted_by": alerted, "missing": missing,
             "policies_without_channel": [p["name"] for p in policies if not p["channels"]]}
    if missing:
        return CheckResult("1-7", "fail", f"알림이 없는 위험 변경: {', '.join(missing)}", facts=facts)
    return CheckResult("1-7", "pass", "위험 변경 4종 모두 알림 정책 있음", facts=facts)


@check("1-8", "visibility", "예산 알림", needs=("project", "billing"), auto=False)
def check_budget(inv: Inventory) -> CheckResult:
    """프로젝트에 예산·비용 이상 알림이 있는지 (결제 계정 권한이 없으면 수동 확인)."""
    billing = inv.get("billing")
    if billing is None:
        err = inv.errors.get("billing")
        return manual("1-8", "결제 계정 정보를 읽을 권한이 없어 수동 확인 (콘솔: 결제 › 예산 및 알림)"
                      + (f" — {err.message[:80]}" if err else ""))
    num = inv.project_number
    mine = [b["name"] for b in billing["budgets"]
            if not b["projects"] or f"projects/{num}" in b["projects"] or f"projects/{inv.project}" in b["projects"]]
    facts = {"billing_enabled": billing["billing_enabled"], "budgets_for_project": mine}
    if not billing["account"]:
        return CheckResult("1-8", "na", "결제 계정이 연결되지 않은 프로젝트", facts=facts)
    if mine:
        return CheckResult("1-8", "pass", f"이 프로젝트에 적용되는 예산 {len(mine)}개", facts=facts)
    return CheckResult("1-8", "fail", "이 프로젝트에 적용되는 예산(알림)이 없음", facts=facts)
