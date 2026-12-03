"""② 구성 담당(misconfig_agent)의 점검 툴 — 공개·기본값·이미지 고정 같은 설정 실수 (2-2·2-4·2-5·2-6·2-7·2-8).

2-4·2-7 은 기존 규칙 엔진(IAM-01·NET-01·SUP-02)을 그대로 쓴다.
"""
from __future__ import annotations

from ...engine import evaluate
from ..base import CheckResult, check, manual
from ..inventory import Inventory


def _rule_findings(inv: Inventory, rule_ids: set[str]):
    inv.section("run")       # Cloud Run 을 읽지 못했으면 여기서 SectionUnavailable
    ctx = inv.context
    out = []
    for snap in inv.snapshots:
        out += [f for f in evaluate(snap, ctx) if f.rule_id in rule_ids]
    return out


@check("2-2", "misconfig", "버킷 공개 방지", needs=("buckets", "org_policy_pap"))
def check_buckets(inv: Inventory) -> CheckResult:
    """Cloud Storage 버킷마다 공개 액세스 방지(enforced)와 균일한 버킷 수준 액세스가 켜져 있는지."""
    buckets = inv.section("buckets")
    org_pap = (inv.get("org_policy_pap") or {}).get("enforced", False)
    bad, details = [], {}
    for b in buckets:
        problems = []
        if b["public_access_prevention"] != "enforced" and not org_pap:
            problems.append("공개 방지 꺼짐")
        if not b["uniform_bucket_level_access"]:
            problems.append("균일 액세스 꺼짐(ACL 사용 가능)")
        if problems:
            bad.append(b["name"])
            details[b["name"]] = problems
    facts = {"buckets": len(buckets), "problems": details, "org_policy_public_access_prevention": org_pap}
    if not buckets:
        return CheckResult("2-2", "na", "버킷 없음", facts=facts)
    if bad:
        return CheckResult("2-2", "fail", f"버킷 {len(buckets)}개 중 {len(bad)}개 설정 부족", bad, facts)
    return CheckResult("2-2", "pass", f"버킷 {len(buckets)}개 모두 공개 방지·균일 액세스", facts=facts)


@check("2-4", "misconfig", "Cloud Run 공개·ingress", needs=("run",))
def check_cloudrun_exposure(inv: Inventory) -> CheckResult:
    """Cloud Run 이 allUsers 로 공개됐거나 ingress 가 all 인지 (IAM-01·NET-01, '공개 웹' 선언은 통과)."""
    fs = _rule_findings(inv, {"IAM-01", "NET-01"})
    unknown_iam = [s["name"] for s in inv.section("run") if s["iam_error"]]
    failed = [f for f in fs if not f.passed]
    facts = {"findings": [{"rule": f.rule_id, "service": f.resource.split(" (")[0], "passed": f.passed,
                           "evidence": f.evidence} for f in fs],
             "declared_public": sorted(inv.public_services), "iam_unknown": unknown_iam}
    if not inv.snapshots:
        return CheckResult("2-4", "na", "Cloud Run 서비스 없음", facts=facts)
    if failed:
        return CheckResult("2-4", "fail", "; ".join(f"{f.resource.split(' (')[0]} {f.rule_id}: {f.evidence}"
                                                    for f in failed)[:400],
                           sorted({f.resource.split(" (")[0] for f in failed}), facts)
    if unknown_iam:
        return manual("2-4", f"ingress 는 문제없음 — 호출 권한을 못 읽은 서비스: {', '.join(unknown_iam)}", **facts)
    return CheckResult("2-4", "pass", f"Cloud Run {len(inv.snapshots)}개 모두 공개·ingress 문제없음", facts=facts)


@check("2-5", "misconfig", "default VPC", needs=("networks",))
def check_default_network(inv: Inventory) -> CheckResult:
    """자동 모드 VPC(default 네트워크 포함)를 쓰고 있는지."""
    nets = inv.section("networks")
    bad = [n["name"] for n in nets if n["auto_mode"] or n["name"] == "default"]
    facts = {"networks": [{"name": n["name"], "mode": n["mode"]} for n in nets]}
    if bad:
        return CheckResult("2-5", "fail", f"자동 모드/default 네트워크: {', '.join(bad)}", bad, facts)
    return CheckResult("2-5", "pass", f"네트워크 {len(nets)}개 모두 커스텀 모드" if nets else "VPC 네트워크 없음",
                       facts=facts)


@check("2-6", "misconfig", "VM 외부 IP·OS Login", needs=("instances", "project_metadata"))
def check_vms(inv: Inventory) -> CheckResult:
    """VM 에 외부 IP 가 없고, OS Login 과 Shielded VM(vTPM·무결성 모니터링)이 켜져 있는지."""
    vms = inv.section("instances")
    project_oslogin = (inv.get("project_metadata") or {}).get("oslogin")
    details = {}
    for vm in vms:
        problems = []
        if vm["external_ip"]:
            problems.append("외부 IP")
        if (vm["oslogin"] or project_oslogin) != "TRUE":
            problems.append("OS Login 꺼짐")
        if not (vm["vtpm"] and vm["integrity_monitoring"]):
            problems.append("Shielded VM 꺼짐")
        if problems:
            details[vm["name"]] = problems
    facts = {"vms": len(vms), "problems": details, "project_oslogin": project_oslogin,
             "secure_boot_off": [v["name"] for v in vms if not v["secure_boot"]]}
    if not vms:
        return CheckResult("2-6", "na", "VM 0대", facts=facts)
    if details:
        return CheckResult("2-6", "fail", "; ".join(f"{k}: {', '.join(v)}" for k, v in details.items())[:400],
                           list(details), facts)
    return CheckResult("2-6", "pass", f"VM {len(vms)}대 모두 외부 IP 없음·OS Login·Shielded VM", facts=facts)


@check("2-7", "misconfig", "이미지 digest 고정", needs=("run",))
def check_image_pinning(inv: Inventory) -> CheckResult:
    """Cloud Run 서비스 템플릿 이미지가 태그가 아니라 digest(@sha256:)로 고정됐는지 (SUP-02)."""
    fs = _rule_findings(inv, {"SUP-02"})
    failed = [f.resource for f in fs if not f.passed]
    facts = {"images": {s["name"]: s["image"] for s in inv.section("run")}}
    if not fs:
        return CheckResult("2-7", "na", "Cloud Run 서비스 없음", facts=facts)
    if failed:
        return CheckResult("2-7", "fail", f"태그로 참조하는 서비스: {', '.join(failed)}", failed, facts)
    return CheckResult("2-7", "pass", f"Cloud Run {len(fs)}개 모두 digest 고정", facts=facts)


@check("2-8", "misconfig", "IaC 관리", auto=False)
def check_iac(inv: Inventory) -> CheckResult:
    """설정을 코드(IaC)로 관리하고 배포 전에 정적 점검하는지 — 저장소·CI 를 사람이 확인."""
    return manual("2-8", "IaC 저장소와 CI 정적 점검(예: checkov) 여부는 클라우드 설정으로 알 수 없어 수동 확인")
