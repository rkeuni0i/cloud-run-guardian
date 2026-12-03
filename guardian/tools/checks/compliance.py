"""⑤ 규정 준수 담당(compliance_agent)의 점검 툴 — 민감 데이터 위치, 리전, 준수율, 암호화, 증적 (5-1·5-2·5-4·5-5·5-6)."""
from __future__ import annotations

from datetime import datetime, timedelta

from ..base import CheckResult, check, manual
from ..inventory import Inventory

EVIDENCE_MAX_AGE_DAYS = 31


@check("5-1", "compliance", "민감 데이터 위치", needs=("services",))
def check_sensitive_data(inv: Inventory) -> CheckResult:
    """Sensitive Data Protection(DLP) 을 쓰는지. 켜져 있으면 검색(Discovery) 설정은 콘솔에서 확인."""
    if "dlp.googleapis.com" not in inv.enabled_apis():
        return CheckResult("5-1", "fail", "Sensitive Data Protection(DLP) API 꺼짐 — 개인정보 위치를 자동으로 찾지 않음",
                           facts={"dlp_api": False})
    return manual("5-1", "DLP API 켜짐 — 데이터 프로파일 검색(Discovery) 설정과 결과는 콘솔에서 확인", dlp_api=True)


def _region_of(loc: str) -> str:
    return loc.lower().rsplit("-", 1)[0] if loc.count("-") >= 2 and loc[-1:].isalpha() and len(loc.rsplit("-", 1)[1]) == 1 else loc.lower()


def _allowed(region: str, values: list[str]) -> bool:
    for v in values:
        token = v.lower().removeprefix("in:").removesuffix("-locations")
        if region == token or region.startswith(token + "-") or (token in ("us", "eu", "asia") and region.startswith(token)):
            return True
    return False


@check("5-2", "compliance", "리전 제한", needs=("org_policy_locations", "run", "buckets", "instances"))
def check_resource_locations(inv: Inventory) -> CheckResult:
    """조직 정책 gcp.resourceLocations 로 저장 리전을 제한했는지 + 실제 자원이 어느 리전에 있는지."""
    regions: dict[str, list[str]] = {}
    for s in inv.get("run") or []:
        regions.setdefault(s["region"], []).append(f"run:{s['name']}")
    for b in inv.get("buckets") or []:
        regions.setdefault(b["location"], []).append(f"bucket:{b['name']}")
    for vm in inv.get("instances") or []:
        regions.setdefault(_region_of(vm["zone"]), []).append(f"vm:{vm['name']}")
    facts = {"regions": {k: len(v) for k, v in regions.items()}, "admin_request": True}
    pol = inv.get("org_policy_locations")
    if pol is None:
        e = inv.errors.get("org_policy_locations")
        return manual("5-2", "조직 정책을 읽지 못해 수동 확인 — 실제 리전 분포: "
                      + (", ".join(f"{k} {len(v)}개" for k, v in regions.items()) or "자원 없음")
                      + (f" ({e.kind})" if e else ""), **facts)
    facts["allowed_values"] = pol["allowed_values"]
    if not pol["allowed_values"]:
        return CheckResult("5-2", "fail", "리소스 위치 제한 정책 없음 — 실제 리전: "
                           + (", ".join(sorted(regions)) or "자원 없음"), facts=facts)
    outside = sorted(r for r in regions if not _allowed(r, pol["allowed_values"]))
    if outside:
        res = [x for r in outside for x in regions[r]]
        return CheckResult("5-2", "fail", f"허용 리전 밖 자원: {', '.join(outside)}", res, facts)
    return CheckResult("5-2", "pass", f"리전 제한 정책 있음 · 모든 자원이 허용 리전 안", facts=facts)


@check("5-4", "compliance", "SCC 준수율", needs=("scc_findings",), api_disabled="fail")
def check_scc_compliance(inv: Inventory) -> CheckResult:
    """SCC 활성(음소거 안 된) 발견 항목 중 CRITICAL·HIGH 가 남아 있는지 집계."""
    findings = inv.section("scc_findings")
    by_sev: dict[str, int] = {}
    by_cat: dict[str, int] = {}
    for f in findings:
        by_sev[f["severity"]] = by_sev.get(f["severity"], 0) + 1
        by_cat[f["category"]] = by_cat.get(f["category"], 0) + 1
    serious = by_sev.get("CRITICAL", 0) + by_sev.get("HIGH", 0)
    facts = {"active_findings": len(findings), "by_severity": by_sev,
             "top_categories": dict(sorted(by_cat.items(), key=lambda kv: -kv[1])[:10])}
    if serious:
        return CheckResult("5-4", "fail", f"활성 발견 항목 {len(findings)}개 중 CRITICAL·HIGH {serious}개", facts=facts)
    return CheckResult("5-4", "pass", f"활성 CRITICAL·HIGH 발견 항목 없음 (전체 활성 {len(findings)}개)", facts=facts)


@check("5-5", "compliance", "암호화 키 관리", needs=("services", "run", "buckets"))
def check_encryption(inv: Inventory) -> CheckResult:
    """(정보성) 어떤 자원이 기본 암호화이고 어떤 자원이 CMEK 인지. 기본 암호화도 '통과'."""
    cmek = [f"run:{s['name']}" for s in inv.get("run") or [] if s["encryption_key"]]
    cmek += [f"bucket:{b['name']}" for b in inv.get("buckets") or [] if b["default_kms_key"]]
    facts = {"kms_api": "cloudkms.googleapis.com" in inv.enabled_apis(), "cmek_resources": cmek,
             "informational": True}
    return CheckResult("5-5", "pass", f"모든 자원 기본 암호화 적용 · CMEK 사용 자원 {len(cmek)}개 "
                                      "(민감 데이터가 있으면 CMEK 검토)", cmek, facts)


@check("5-6", "compliance", "증적 보관", needs=("evidence",))
def check_evidence(inv: Inventory) -> CheckResult:
    """최근 31일 안에 저장한 점검 결과(reports/guardian-check-<프로젝트>-*.json)가 있는지."""
    ev = inv.section("evidence")
    cutoff = datetime.now() - timedelta(days=EVIDENCE_MAX_AGE_DAYS)
    recent = [r for r in ev["reports"] if datetime.fromisoformat(r["at"]) >= cutoff]
    facts = {"reports": len(ev["reports"]), "recent": len(recent), "max_age_days": EVIDENCE_MAX_AGE_DAYS,
             "latest": ev["reports"][-1]["file"] if ev["reports"] else None}
    if recent:
        return CheckResult("5-6", "pass", f"최근 {EVIDENCE_MAX_AGE_DAYS}일 점검 증적 {len(recent)}개 (최근: {recent[-1]['file']})",
                           facts=facts)
    return CheckResult("5-6", "fail", f"최근 {EVIDENCE_MAX_AGE_DAYS}일 안에 저장한 점검 결과 없음 "
                                      "(python -m guardian check --project … --save)", facts=facts)
