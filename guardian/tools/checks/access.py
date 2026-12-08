"""③ 액세스 담당(access_agent)의 점검 툴 — 사람·앱 권한, 키, 시크릿, 외부 도메인 (3-1~3-9, 3-6 제외).

3-3·3-5 는 기존 규칙 엔진(IAM-02·DATA-01)을 그대로 쓴다. DATA-01 근거에는 환경변수 '이름'만 나온다.
"""
from __future__ import annotations

from ..base import CheckResult, check, manual
from ..inventory import Inventory
from .misconfig import _rule_findings

BASIC_ROLES = ("roles/owner", "roles/editor")


def _members(inv: Inventory, role: str) -> list[str]:
    return [m for b in inv.section("iam_policy")["bindings"] if b.get("role") == role for m in b.get("members", [])]


def _kind(member: str) -> str:
    return member.split(":", 1)[0] if ":" in member else "other"


def _org_unavailable(inv: Inventory, section: str) -> str | None:
    e = inv.errors.get(section)
    return f"{e.kind}: {e.message[:100]}" if e else None


@check("3-1", "access", "MFA 강제", auto=False)
def check_mfa(inv: Inventory) -> CheckResult:
    """모든 사람 계정에 2단계 인증이 강제되는지 — Google 관리 콘솔(조직 관리자) 영역."""
    return manual("3-1", "2단계 인증 강제는 Google 관리 콘솔(admin.google.com)에서 조직 관리자만 확인 가능",
                  admin_request=True)


@check("3-2", "access", "기본 역할 최소화", needs=("iam_policy", "iam_recommendations"))
def check_basic_roles(inv: Inventory) -> CheckResult:
    """편집자(roles/editor) 부여가 있거나, 서비스 계정이 소유자·편집자인지. 소유자 수와 IAM 추천도 함께."""
    owners, editors = _members(inv, "roles/owner"), _members(inv, "roles/editor")
    sa_basic = [m for m in owners + editors if _kind(m) == "serviceAccount"]
    recs = inv.get("iam_recommendations")
    facts = {"owners": owners, "editors": editors, "service_accounts_with_basic_role": sa_basic,
             "iam_recommendations": len(recs) if recs is not None else "unavailable"}
    problems = []
    if editors:
        problems.append(f"편집자 {len(editors)}명")
    if sa_basic:
        problems.append(f"기본 역할을 가진 서비스 계정 {len(sa_basic)}개")
    if problems:
        return CheckResult("3-2", "fail", " · ".join(problems) + f" (소유자 {len(owners)}명)",
                           sorted(set(editors + sa_basic)), facts)
    return CheckResult("3-2", "pass", f"편집자 없음 · 서비스 계정에 기본 역할 없음 (소유자 {len(owners)}명)",
                       facts=facts)


@check("3-3", "access", "전용 서비스 계정", needs=("run",))
def check_runtime_sa(inv: Inventory) -> CheckResult:
    """Cloud Run 서비스가 기본 Compute 계정이 아닌 전용 서비스 계정으로 실행되는지 (IAM-02)."""
    fs = _rule_findings(inv, {"IAM-02"})
    failed = [f.resource.split(" (")[0] for f in fs if not f.passed]
    facts = {"runtime_accounts": {s["name"]: s["service_account"] or "(기본 Compute 계정)"
                                  for s in inv.section("run")}}
    if not fs:
        return CheckResult("3-3", "na", "Cloud Run 서비스 없음", facts=facts)
    if failed:
        return CheckResult("3-3", "fail", f"기본 Compute 계정으로 실행: {', '.join(failed)}", failed, facts)
    return CheckResult("3-3", "pass", f"Cloud Run {len(fs)}개 모두 전용 계정", facts=facts)


@check("3-4", "access", "서비스 계정 키", needs=("service_accounts", "org_policy_sa_keys"))
def check_sa_keys(inv: Inventory) -> CheckResult:
    """사용자가 만든 서비스 계정 키(JSON 키 파일)가 남아 있는지."""
    sas = inv.section("service_accounts")
    with_keys = {s["email"]: len([k for k in s["user_keys"] if not k["disabled"]]) for s in sas}
    with_keys = {k: v for k, v in with_keys.items() if v}
    unknown = [s["email"] for s in sas if s["keys_error"]]
    org = inv.get("org_policy_sa_keys") or {}
    facts = {"service_accounts": len(sas), "active_user_keys": with_keys, "keys_unknown": unknown,
             "org_policy_key_creation_disabled": org.get("enforced", "unknown")}
    if with_keys:
        return CheckResult("3-4", "fail", f"사용자 관리 키가 있는 서비스 계정 {len(with_keys)}개 "
                                          f"(키 {sum(with_keys.values())}개)", list(with_keys), facts)
    if unknown:
        return manual("3-4", f"키 목록을 못 읽은 서비스 계정 {len(unknown)}개", **facts)
    return CheckResult("3-4", "pass", f"서비스 계정 {len(sas)}개 모두 사용자 관리 키 없음", facts=facts)


@check("3-5", "access", "Secret Manager 사용", needs=("run", "secrets"))
def check_plaintext_secrets(inv: Inventory) -> CheckResult:
    """Cloud Run 환경변수에 평문 비밀이 없는지 (DATA-01). 근거에는 변수 이름만."""
    fs = _rule_findings(inv, {"DATA-01"})
    failed = [f for f in fs if not f.passed]
    secrets = inv.get("secrets")
    facts = {"secret_refs": {s["name"]: [e["name"] for e in s["env"] if e["secret_ref"]] for s in inv.section("run")},
             "latest_refs": {s["name"]: [e["name"] for e in s["env"] if e["secret_ref"] and e["secret_version"] == "latest"]  # noqa: S105 — "latest" 는 Secret 버전 이름
                             for s in inv.section("run")},
             "secret_manager_secrets": len(secrets) if secrets is not None else "unavailable"}
    if not fs:
        return CheckResult("3-5", "na", "Cloud Run 서비스 없음", facts=facts)
    if failed:
        return CheckResult("3-5", "fail", "; ".join(f"{f.resource.split(' (')[0]}: {f.evidence}" for f in failed)[:400],
                           [f.resource.split(" (")[0] for f in failed], facts)
    return CheckResult("3-5", "pass", f"Cloud Run {len(fs)}개 모두 평문 비밀 없음", facts=facts)


@check("3-7", "access", "도메인 제한 공유", needs=("org_policy_domains", "iam_policy"))
def check_domain_restriction(inv: Inventory) -> CheckResult:
    """조직 정책 iam.allowedPolicyMemberDomains 로 조직 밖 계정에 권한을 못 주게 했는지."""
    members = [m for b in inv.section("iam_policy")["bindings"] for m in b.get("members", [])]
    domains = sorted({m.split("@", 1)[1] for m in members
                      if _kind(m) in ("user", "group") and "@" in m})
    pol = inv.get("org_policy_domains")
    facts = {"member_domains": domains, "admin_request": True}
    if pol is None:
        return manual("3-7", "조직 정책을 읽지 못해 수동 확인 (조직 관리자 영역) — "
                      + (_org_unavailable(inv, "org_policy_domains") or ""), **facts)
    facts["policy"] = pol
    if pol["allowed_values"]:
        return CheckResult("3-7", "pass", f"허용 도메인(고객 ID) {len(pol['allowed_values'])}개로 제한됨", facts=facts)
    return CheckResult("3-7", "fail", "도메인 제한 정책 없음 — 조직 밖 계정에도 권한을 줄 수 있음 (관리자 요청 필요)",
                       facts=facts)


@check("3-8", "access", "그룹 단위 권한", needs=("iam_policy",))
def check_group_bindings(inv: Inventory) -> CheckResult:
    """프로젝트 IAM 에서 사람(user:)에게 직접 준 권한이 있는지 (그룹으로 주는 것이 원칙)."""
    direct: dict[str, list[str]] = {}
    for b in inv.section("iam_policy")["bindings"]:
        for m in b.get("members", []):
            if _kind(m) == "user":
                direct.setdefault(m, []).append(b.get("role", ""))
    groups = sorted({m for b in inv.section("iam_policy")["bindings"] for m in b.get("members", []) if _kind(m) == "group"})
    facts = {"direct_user_bindings": direct, "groups": groups}
    if direct:
        return CheckResult("3-8", "fail", f"개인 계정에 직접 준 권한 {sum(map(len, direct.values()))}건 "
                                          f"(사람 {len(direct)}명)", sorted(direct), facts)
    return CheckResult("3-8", "pass", f"사람 권한은 모두 그룹으로 부여 (그룹 {len(groups)}개)", facts=facts)


@check("3-9", "access", "JIT(PAM)", auto=False)
def check_pam(inv: Inventory) -> CheckResult:
    """고권한을 필요할 때만 받는지 (Privileged Access Manager 자격) — 콘솔에서 확인."""
    return manual("3-9", "Privileged Access Manager 자격(Entitlement)은 콘솔에서 수동 확인")
