"""collect_inventory — 관리자 에이전트 전용 툴: 공통 자원을 한 번만 읽어 둔다 (기획안 3장·14장, 기존 collect.py 확장).

- 모든 조회는 읽기 전용 허용 목록(base.read_only)을 통과한 gcloud 명령뿐이다.
- 영역(section)별로 따로 읽고, 실패하면 그 영역에만 실패 종류(권한 없음·API 꺼짐·로그인·기타)를 남긴다.
  → 한 영역이 실패해도 나머지 점검은 계속된다.
- 비밀 값 차단: Cloud Run 환경변수 '값'은 규칙 엔진용 스냅숏(메모리)에만 있고,
  to_dict()·점검 결과·LLM 입력에는 이름과 '시크릿 참조 여부'만 나간다.
"""
from __future__ import annotations

import json
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from ..collect import Runner, cloud_runner
from ..models import Context, ServiceSnapshot
from ..snapshot import from_json
from .base import SectionUnavailable, classify_error, now_iso, read_only

DEFAULT_EVIDENCE_DIR = Path(__file__).resolve().parents[2] / "reports"
ORG_CONSTRAINTS = {
    "org_policy_domains": "constraints/iam.allowedPolicyMemberDomains",
    "org_policy_locations": "constraints/gcp.resourceLocations",
    "org_policy_sa_keys": "constraints/iam.disableServiceAccountKeyCreation",
    "org_policy_pap": "constraints/storage.publicAccessPrevention",
}


@dataclass
class SectionError:
    kind: str           # api_disabled | permission | auth | other
    message: str


@dataclass
class Inventory:
    project: str
    id: str = ""
    collected_at: str = field(default_factory=now_iso)
    sections: dict[str, Any] = field(default_factory=dict)
    errors: dict[str, SectionError] = field(default_factory=dict)
    public_services: set[str] = field(default_factory=set)   # 사용자가 '공개 웹'이라고 선언한 Cloud Run 서비스
    service: str | None = None                                # 주면 Cloud Run 영역(run·run_revisions)은 이 서비스만
    evidence_dir: Path = DEFAULT_EVIDENCE_DIR
    snapshots: list[ServiceSnapshot] = field(default_factory=list, repr=False)   # 메모리 전용 (값 포함)

    def section(self, name: str) -> Any:
        """점검 툴이 쓰는 입구. 읽지 못한 영역이면 SectionUnavailable."""
        if name in self.errors:
            e = self.errors[name]
            raise SectionUnavailable(name, e.kind, e.message)
        if name not in self.sections:
            raise SectionUnavailable(name, "other", "수집하지 않은 영역입니다")
        return self.sections[name]

    def get(self, name: str, default: Any = None) -> Any:
        return self.sections.get(name, default) if name not in self.errors else default

    def ok(self, name: str) -> bool:
        return name in self.sections and name not in self.errors

    @property
    def context(self) -> Context:
        return Context(public_services=set(self.public_services))

    @property
    def project_number(self) -> str:
        return str((self.get("project") or {}).get("projectNumber") or "")

    def enabled_apis(self) -> set[str]:
        return set(self.section("services"))

    def to_dict(self) -> dict:
        """저장·화면·LLM 용 (비밀 값 없음 — 스냅숏은 내보내지 않는다)."""
        return {"id": self.id, "project": self.project, "service": self.service, "collected_at": self.collected_at,
                "public_services": sorted(self.public_services), "sections": self.sections,
                "errors": {k: {"kind": v.kind, "message": v.message} for k, v in self.errors.items()}}


# ---------------------------------------------------------------- 영역별 수집 함수
def _list(x: Any) -> list:
    return x if isinstance(x, list) else ([] if x is None else [x])


NESTED_WORKERS = 6     # 영역 안의 '자원마다 1번씩' 조회(서비스별 IAM, 계정별 키)를 동시에 (gcloud 1회가 3초 넘게 걸려서)


def _pmap(fn: Callable[[Any], Any], items: list) -> list:
    """순서를 지키며 동시에 실행한다 (gcloud 프로세스 시작이 느려 순서대로 하면 자원 수만큼 늘어짐)."""
    if len(items) <= 1:
        return [fn(x) for x in items]
    with ThreadPoolExecutor(max_workers=min(NESTED_WORKERS, len(items))) as pool:
        return list(pool.map(fn, items))


def _sec_project(run, project, inv):
    p = run(["projects", "describe", project]) or {}
    return {"projectId": p.get("projectId", project), "projectNumber": str(p.get("projectNumber", "")),
            "parent": p.get("parent") or {}}


def _sec_iam_policy(run, project, inv):
    p = run(["projects", "get-iam-policy", project]) or {}
    return {"bindings": p.get("bindings", []), "auditConfigs": p.get("auditConfigs", []), "etag": p.get("etag", "")}


def _sec_services(run, project, inv):
    out = []
    for s in _list(run(["services", "list", "--enabled"])):
        name = (s.get("config") or {}).get("name") or str(s.get("name", "")).rsplit("/", 1)[-1]
        if name:
            out.append(name)
    return sorted(set(out))


def _env_summary(container: dict) -> list[dict]:
    """환경변수 이름 + 시크릿 참조 여부만 (값은 버린다)."""
    out = []
    for e in container.get("env", []) or []:
        ref = (e.get("valueFrom") or {}).get("secretKeyRef")
        out.append({"name": e.get("name", ""), "secret_ref": bool(ref),
                    "secret_version": (ref or {}).get("key") if ref else None})
    return out


def _effective_max(*values) -> str | None:
    nums = [int(v) for v in values if str(v or "").isdigit()]
    return str(min(nums)) if nums else None


def _sec_run(run, project, inv):
    listed = sorted((s for s in _list(run(["run", "services", "list"]))
                     if not inv.service or s.get("metadata", {}).get("name") == inv.service),
                    key=lambda s: (s.get("metadata", {}).get("name", ""),
                                   s.get("metadata", {}).get("labels", {}).get("cloud.googleapis.com/location", "")))

    def iam_of(svc):
        meta = svc.get("metadata", {})
        region = meta.get("labels", {}).get("cloud.googleapis.com/location", "")
        try:
            return run(["run", "services", "get-iam-policy", meta.get("name", ""), f"--region={region}"]) or {}, None
        except RuntimeError as e:
            return {}, str(e)[:200]

    services = []
    for svc, (iam, iam_error) in zip(listed, _pmap(iam_of, listed), strict=True):
        meta = svc.get("metadata", {})
        name = meta.get("name", "")
        region = meta.get("labels", {}).get("cloud.googleapis.com/location", "")
        snap = from_json(svc, iam)
        inv.snapshots.append(snap)
        tmpl = svc.get("spec", {}).get("template", {})
        tann = tmpl.get("metadata", {}).get("annotations", {}) or {}
        sann = meta.get("annotations", {}) or {}
        container = (tmpl.get("spec", {}).get("containers") or [{}])[0]
        services.append({
            "name": name, "region": region, "revision": snap.revision, "ingress": snap.ingress,
            "invoker_members": list(snap.invoker_members), "iam_error": iam_error,
            "service_account": snap.service_account, "image": snap.image,
            # 서비스 수준 상한과 리비전(템플릿) 상한이 모두 있으면 더 작은 값이 실제 상한
            "max_scale": _effective_max(sann.get("run.googleapis.com/maxScale"), tann.get("autoscaling.knative.dev/maxScale")),
            "max_scale_service": sann.get("run.googleapis.com/maxScale"),
            "max_scale_revision": tann.get("autoscaling.knative.dev/maxScale"),
            "binauthz": sann.get("run.googleapis.com/binary-authorization"),
            "encryption_key": tann.get("run.googleapis.com/encryption-key"),
            "env": _env_summary(container),
            "traffic": [{"revision": t.get("revisionName"), "percent": t.get("percent", 0), "tag": t.get("tag")}
                        for t in svc.get("status", {}).get("traffic", []) or []],
        })
    return services


def _sec_run_revisions(run, project, inv):
    # 리비전 목록은 리전을 꼭 줘야 한다 (모든 리전 '-' 는 지원 안 함) → 서비스가 있는 리전마다 조회
    regions = sorted({s.get("metadata", {}).get("labels", {}).get("cloud.googleapis.com/location", "")
                      for s in _list(run(["run", "services", "list"]))
                      if not inv.service or s.get("metadata", {}).get("name") == inv.service} - {""})
    out = []
    listed = [r for got in _pmap(lambda reg: _list(run(["run", "revisions", "list", f"--region={reg}"])), regions) for r in got]
    seen: set[tuple[str, str]] = set()
    for r in listed:
        key = (r.get("metadata", {}).get("name", ""),
               (r.get("metadata", {}).get("labels", {}) or {}).get("cloud.googleapis.com/location", ""))
        if key in seen:
            continue
        seen.add(key)
        meta = r.get("metadata", {})
        labels = meta.get("labels", {}) or {}
        if inv.service and labels.get("serving.knative.dev/service", "") != inv.service:
            continue
        out.append({"name": meta.get("name", ""), "service": labels.get("serving.knative.dev/service", ""),
                    "region": labels.get("cloud.googleapis.com/location", ""),
                    "created": meta.get("creationTimestamp", "")})
    return out


def _sec_buckets(run, project, inv):
    out = []
    for b in _list(run(["storage", "buckets", "list"])):
        iamc = b.get("iamConfiguration") or {}
        pap = b.get("public_access_prevention") or iamc.get("publicAccessPrevention") or "inherited"
        ubla = b.get("uniform_bucket_level_access")
        if ubla is None:
            ubla = (iamc.get("uniformBucketLevelAccess") or {}).get("enabled", False)
        out.append({"name": b.get("name", ""), "location": str(b.get("location", "")).lower(),
                    "public_access_prevention": str(pap).lower(), "uniform_bucket_level_access": bool(ubla),
                    "default_kms_key": b.get("default_kms_key") or (b.get("encryption") or {}).get("defaultKmsKeyName")})
    return out


def _sec_firewalls(run, project, inv):
    return [{"name": f.get("name", ""), "direction": f.get("direction", "INGRESS"),
             "source_ranges": f.get("sourceRanges", []) or [], "allowed": f.get("allowed", []) or [],
             "denied": bool(f.get("denied")), "disabled": bool(f.get("disabled", False)),
             "logging": bool((f.get("logConfig") or {}).get("enable", False)),
             "network": str(f.get("network", "")).rsplit("/", 1)[-1]}
            for f in _list(run(["compute", "firewall-rules", "list"]))]


def _sec_networks(run, project, inv):
    return [{"name": n.get("name", ""), "auto_mode": bool(n.get("autoCreateSubnetworks", False)),
             "mode": n.get("x_gcloud_subnet_mode") or ("AUTO" if n.get("autoCreateSubnetworks") else "CUSTOM")}
            for n in _list(run(["compute", "networks", "list"]))]


def _metadata_flag(items: list, key: str) -> str | None:
    for it in items or []:
        if str(it.get("key", "")).lower() == key:
            return str(it.get("value", "")).upper()
    return None


def _sec_instances(run, project, inv):
    out = []
    for vm in _list(run(["compute", "instances", "list"])):
        nat = [ac.get("natIP") for ni in vm.get("networkInterfaces", []) or []
               for ac in ni.get("accessConfigs", []) or [] if ac.get("natIP")]
        sh = vm.get("shieldedInstanceConfig") or {}
        out.append({"name": vm.get("name", ""), "zone": str(vm.get("zone", "")).rsplit("/", 1)[-1],
                    "external_ip": bool(nat), "status": vm.get("status", ""),
                    "oslogin": _metadata_flag((vm.get("metadata") or {}).get("items"), "enable-oslogin"),
                    "secure_boot": bool(sh.get("enableSecureBoot", False)), "vtpm": bool(sh.get("enableVtpm", False)),
                    "integrity_monitoring": bool(sh.get("enableIntegrityMonitoring", False))})
    return out


def _sec_project_metadata(run, project, inv):
    info = run(["compute", "project-info", "describe"]) or {}
    return {"oslogin": _metadata_flag((info.get("commonInstanceMetadata") or {}).get("items"), "enable-oslogin")}


def _sec_service_accounts(run, project, inv):
    def one(sa):
        email = sa.get("email", "")
        entry = {"email": email, "disabled": bool(sa.get("disabled", False)), "user_keys": [], "keys_error": None}
        try:
            for k in _list(run(["iam", "service-accounts", "keys", "list", f"--iam-account={email}", "--managed-by=user"])):
                entry["user_keys"].append({"id": str(k.get("name", "")).rsplit("/", 1)[-1],
                                           "created": k.get("validAfterTime", ""), "disabled": bool(k.get("disabled", False))})
        except RuntimeError as e:
            entry["keys_error"] = str(e)[:200]
        return entry
    return _pmap(one, _list(run(["iam", "service-accounts", "list"])))


def _sec_secrets(run, project, inv):
    # 이름만. 시크릿 '값'(versions access)은 절대 조회하지 않는다.
    return [str(s.get("name", "")).rsplit("/", 1)[-1] for s in _list(run(["secrets", "list"]))]


def _sec_log_metrics(run, project, inv):
    return [{"name": m.get("name", ""), "filter": m.get("filter", "")} for m in _list(run(["logging", "metrics", "list"]))]


def _sec_alert_policies(run, project, inv):
    out = []
    for p in _list(run(["beta", "monitoring", "policies", "list"])):
        filters = []
        for c in p.get("conditions", []) or []:
            for key in ("conditionThreshold", "conditionAbsent", "conditionMatchedLog"):
                if c.get(key, {}).get("filter"):
                    filters.append(c[key]["filter"])
        out.append({"name": p.get("displayName") or p.get("name", ""), "enabled": p.get("enabled", True) is not False,
                    "filters": filters, "channels": len(p.get("notificationChannels", []) or [])})
    return out


def _org_policy(constraint: str):
    def sec(run, project, inv):
        p = run(["resource-manager", "org-policies", "describe", constraint, "--effective"]) or {}
        lp = p.get("listPolicy") or {}
        rules = (p.get("spec") or {}).get("rules") or []
        allowed = list(lp.get("allowedValues", []) or [])
        for r in rules:
            allowed += list((r.get("values") or {}).get("allowedValues", []) or [])
        enforced = bool((p.get("booleanPolicy") or {}).get("enforced")) or any(r.get("enforce") for r in rules)
        return {"constraint": constraint, "allowed_values": allowed,
                "all_values": lp.get("allValues") or ("ALLOW" if any(r.get("allowAll") for r in rules) else None),
                "enforced": enforced, "set": bool(lp or p.get("booleanPolicy") or rules)}
    return sec


def _sec_asset_public(run, project, inv):
    res = _list(run(["asset", "search-all-iam-policies", f"--scope=projects/{project}",
                     "--query=policy:(allUsers OR allAuthenticatedUsers)"]))
    return sorted({r.get("resource", "") for r in res if r.get("resource")})


def _sec_builds(run, project, inv):
    return [{"id": b.get("id", ""), "service_account": str(b.get("serviceAccount", "")).rsplit("/", 1)[-1],
             "created": b.get("createTime", "")} for b in _list(run(["builds", "list", "--limit=5"]))]


def _sec_eventarc(run, project, inv):
    out = []
    for t in _list(run(["eventarc", "triggers", "list", "--location=-"])):
        filt = {f.get("attribute"): f.get("value") for f in t.get("eventFilters", []) or []}
        dest = t.get("destination") or {}
        out.append({"name": str(t.get("name", "")).rsplit("/", 1)[-1], "filters": filt,
                    "destination": (dest.get("cloudRun") or {}).get("service") or (dest.get("workflow") or "")})
    return out


def _sec_binauthz(run, project, inv):
    p = run(["container", "binauthz", "policy", "export"]) or {}
    rule = p.get("defaultAdmissionRule") or {}
    return {"evaluation_mode": rule.get("evaluationMode", ""), "enforcement_mode": rule.get("enforcementMode", ""),
            "global_policy": p.get("globalPolicyEvaluationMode", "")}


def _sec_billing(run, project, inv):
    info = run(["billing", "projects", "describe", project]) or {}
    account = str(info.get("billingAccountName", "")).rsplit("/", 1)[-1]
    if not account:
        return {"billing_enabled": bool(info.get("billingEnabled")), "account": None, "budgets": []}
    budgets = []
    for b in _list(run(["billing", "budgets", "list", f"--billing-account={account}"])):
        scope = (b.get("budgetFilter") or {}).get("projects") or []
        budgets.append({"name": b.get("displayName", ""), "projects": scope,
                        "thresholds": len(b.get("thresholdRules", []) or [])})
    return {"billing_enabled": bool(info.get("billingEnabled")), "account": "<billing-account>", "budgets": budgets}


def _sec_scc_services(run, project, inv):
    names = ("container-threat-detection", "event-threat-detection")
    got = _pmap(lambda svc: run(["scc", "manage", "services", "describe", svc]) or {}, list(names))
    return {svc: r.get("effectiveEnablementState") or r.get("intendedEnablementState") or "UNKNOWN" for svc, r in zip(names, got, strict=True)}


def _sec_scc_findings(run, project, inv):
    out = []
    for f in _list(run(["scc", "findings", "list", f"projects/{project}", "--location=global",
                        '--filter=state="ACTIVE" AND NOT mute="MUTED"'])):
        fd = f.get("finding", f)
        out.append({"category": fd.get("category", ""), "severity": fd.get("severity", "SEVERITY_UNSPECIFIED"),
                    "resource": str(fd.get("resourceName", ""))[-120:]})
    return out


def _sec_iam_recommendations(run, project, inv):
    recs = _list(run(["recommender", "recommendations", "list", "--recommender=google.iam.policy.Recommender",
                      "--location=global"]))
    return [{"description": str(r.get("description", ""))[:200], "priority": r.get("priority", "")} for r in recs]


_REPORT_RE = re.compile(r"guardian-check-(?P<project>[a-z][a-z0-9-]+)-(?P<ts>\d{8}-\d{4})\.json$")


def _sec_evidence(run, project, inv):
    """로컬 증적 폴더(reports/)에 이 프로젝트의 점검 결과 파일이 있는지 (클라우드 조회 아님)."""
    files = []
    d = Path(inv.evidence_dir)
    for p in sorted(d.glob("guardian-check-*.json")) if d.exists() else []:
        m = _REPORT_RE.search(p.name)
        if m and m["project"] == project:
            files.append({"file": p.name, "at": datetime.strptime(m["ts"], "%Y%m%d-%H%M").isoformat()})
    return {"dir": d.name, "reports": files}


SECTIONS: dict[str, Callable[[Runner, str, Inventory], Any]] = {
    "project": _sec_project, "iam_policy": _sec_iam_policy, "services": _sec_services,
    "run": _sec_run, "run_revisions": _sec_run_revisions, "buckets": _sec_buckets,
    "firewalls": _sec_firewalls, "networks": _sec_networks, "instances": _sec_instances,
    "project_metadata": _sec_project_metadata, "service_accounts": _sec_service_accounts, "secrets": _sec_secrets,
    "log_metrics": _sec_log_metrics, "alert_policies": _sec_alert_policies,
    **{name: _org_policy(c) for name, c in ORG_CONSTRAINTS.items()},
    "asset_public": _sec_asset_public, "builds": _sec_builds, "eventarc": _sec_eventarc, "binauthz": _sec_binauthz,
    "billing": _sec_billing, "scc_services": _sec_scc_services, "scc_findings": _sec_scc_findings,
    "iam_recommendations": _sec_iam_recommendations, "evidence": _sec_evidence,
}


def collect_inventory(project: str, runner: Runner | None = None, *, sections: list[str] | None = None,
                      public: set[str] | None = None, workers: int = 12,
                      evidence_dir: Path | str | None = None, service: str | None = None,
                      on_progress: Callable[[int, int, str], None] | None = None) -> Inventory:
    """공통 자원을 한 번 수집한다 (읽기 전용). sections 를 주면 그 영역만. service 를 주면 Cloud Run 은 그 서비스만."""
    run = read_only(runner or cloud_runner(project))
    inv = Inventory(project=project, id=f"inv-{datetime.now():%Y%m%d-%H%M%S}", public_services=set(public or ()),
                    service=service or None,
                    evidence_dir=Path(evidence_dir) if evidence_dir else DEFAULT_EVIDENCE_DIR)
    names = [s for s in (sections or SECTIONS) if s in SECTIONS]
    unknown = set(sections or ()) - set(SECTIONS)
    if unknown:
        raise ValueError(f"알 수 없는 영역: {', '.join(sorted(unknown))}")

    def one(name: str):
        try:
            return name, SECTIONS[name](run, project, inv), None
        except (RuntimeError, json.JSONDecodeError, KeyError, TypeError, AttributeError) as e:
            msg = str(e) or type(e).__name__
            kind = classify_error(msg) if isinstance(e, RuntimeError) else "other"
            return name, None, SectionError(kind, msg[:300])

    from concurrent.futures import as_completed
    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        futures = [pool.submit(one, n) for n in names]
        for done, fut in enumerate(as_completed(futures), 1):      # 끝나는 대로 진행 상황 알림 (호출한 스레드에서)
            name, data, err = fut.result()
            if err:
                inv.errors[name] = err
            else:
                inv.sections[name] = data
            if on_progress:
                on_progress(done, len(names), name)
    inv.snapshots.sort(key=lambda s: s.name)
    return inv
