"""분석 결과 → 마인드맵 트리.

두 가지 보기를 만든다.
  - 영역별:   프로젝트 → 영역(IAM·네트워크…) → 취약점(규칙) → 서비스
  - 서비스별: 프로젝트 → 서비스(Cloud Run 앱) → 취약점
노드 종류: root / category / rule / service / finding(위반) / pass(통과)
서비스별 요약(services)은 '서비스 선택 막대'와 서비스 상세 패널에 쓰인다.
"""
from __future__ import annotations

from collections import defaultdict

from ..knowledge import CONCEPTS, KNOWLEDGE, explain
from ..models import Finding, ServiceSnapshot
from ..scoring import CATEGORY_TABLE, SEVERITY_WEIGHT, score

SEV_ORDER = ["CRITICAL", "HIGH", "MEDIUM", "LOW"]


def service_of(f: Finding) -> str:
    """Finding.resource 는 '이름 (리비전)' 또는 '이름' 형태다."""
    return f.resource.split(" (")[0]


def _rule_detail(rule_id: str) -> dict:
    k = KNOWLEDGE[rule_id]
    return {**{key: k[key] for key in ("plain_title", "what", "analogy", "risk", "when_ok", "steps", "impact")},
            "concepts": [{"name": c, "desc": CONCEPTS.get(c, "")} for c in k["concepts"]]}


def _sev_counts(findings: list[Finding]) -> dict:
    failed = [f for f in findings if not f.passed]
    return {s: sum(f.severity.value == s for f in failed) for s in SEV_ORDER}


def _root(label: str, sub: str, snapshots: list[ServiceSnapshot], findings: list[Finding]) -> dict:
    total, cats = score(findings)
    return {
        "id": "root", "kind": "root", "label": label, "sub": sub, "score": total,
        "services": len(snapshots), "failed": sum(not f.passed for f in findings),
        "severity_counts": _sev_counts(findings),
        "categories": [{"key": c.key, "label": c.label, "weight": c.weight, "score": c.score,
                        "passed": c.passed, "failed": c.failed} for c in cats],
        "children": [],
    }


def _leaf(f: Finding, snap: ServiceSnapshot | None, project: str, public: set[str], *,
          node_id: str, label: str, label_type: str) -> dict:
    svc = snap.name if snap else service_of(f)
    return {
        "id": node_id, "kind": "pass" if f.passed else "finding",
        "category": f.category, "rule_id": f.rule_id, "label": label, "label_type": label_type,
        "service": svc, "region": snap.region if snap else "", "revision": snap.revision if snap else "",
        "severity": "PASS" if f.passed else f.severity.value,
        "evidence": f.evidence,
        "is_public_declared": svc in public,
        "detail": explain(f, snap, project),
        "children": [],
    }


def _sort_findings(fs: list[Finding]) -> list[Finding]:
    return sorted(fs, key=lambda f: (f.passed, -SEVERITY_WEIGHT[f.severity], f.rule_id, f.resource))


def service_summaries(snapshots: list[ServiceSnapshot], findings: list[Finding], public: set[str]) -> list[dict]:
    out = []
    for s in snapshots:
        fs = [f for f in findings if service_of(f) == s.name]
        total, cats = score(fs)
        failed = [f for f in fs if not f.passed]
        worst = max(failed, key=lambda f: SEVERITY_WEIGHT[f.severity]) if failed else None
        out.append({
            "name": s.name, "region": s.region, "revision": s.revision,
            "service_account": s.service_account or "(기본 Compute 계정)",
            "score": total, "failed": len(failed), "passed": len(fs) - len(failed),
            "worst": worst.severity.value if worst else "PASS",
            "severity_counts": _sev_counts(fs),
            "categories": [{"key": c.key, "label": c.label, "weight": c.weight, "score": c.score,
                            "passed": c.passed, "failed": c.failed} for c in cats],
            "findings": [{"rule_id": f.rule_id, "title": KNOWLEDGE[f.rule_id]["plain_title"],
                          "severity": "PASS" if f.passed else f.severity.value, "category": f.category}
                         for f in _sort_findings(fs)],
            "is_public_declared": s.name in public,
        })
    out.sort(key=lambda x: (x["score"] if x["score"] is not None else 101, x["name"]))
    return out


def build_graph(label: str, sub: str, snapshots: list[ServiceSnapshot], findings: list[Finding],
                project_for_commands: str, public: set[str]) -> dict:
    """영역별 트리: 프로젝트 → 영역 → 취약점(규칙) → 서비스"""
    snaps = {s.name: s for s in snapshots}
    total, cats = score(findings)
    root = _root(label, sub, snapshots, findings)

    by_cat_rule: dict[str, dict[str, list[Finding]]] = defaultdict(lambda: defaultdict(list))
    for f in findings:
        by_cat_rule[f.category][f.rule_id].append(f)

    for key, cat_label, weight in CATEGORY_TABLE:
        c = next(c for c in cats if c.key == key)
        rules = by_cat_rule.get(key, {})
        cnode = {"id": f"c-{key}", "kind": "category", "category": key, "label": cat_label,
                 "weight": weight, "score": c.score, "failed": c.failed, "passed": c.passed, "children": []}
        ordered = sorted(rules.items(), key=lambda kv: (
            -sum(not f.passed for f in kv[1]),
            -max((SEVERITY_WEIGHT[f.severity] for f in kv[1] if not f.passed), default=0),
            kv[0]))
        for rule_id, fs in ordered:
            failed = [f for f in fs if not f.passed]
            worst = max(failed, key=lambda f: SEVERITY_WEIGHT[f.severity]) if failed else None
            rnode = {"id": f"r-{rule_id}", "kind": "rule", "category": key, "rule_id": rule_id,
                     "label": KNOWLEDGE[rule_id]["plain_title"],
                     "severity": worst.severity.value if worst else "PASS",
                     "failed": len(failed), "passed": len(fs) - len(failed),
                     "detail": _rule_detail(rule_id), "children": []}
            for f in _sort_findings(fs):
                snap = snaps.get(service_of(f))
                svc = snap.name if snap else service_of(f)
                rnode["children"].append(_leaf(f, snap, project_for_commands, public,
                                               node_id=f"f-{rule_id}-{svc}", label=svc, label_type="service"))
            cnode["children"].append(rnode)
        root["children"].append(cnode)
    return root


def build_service_tree(label: str, sub: str, snapshots: list[ServiceSnapshot], findings: list[Finding],
                       project_for_commands: str, public: set[str], summaries: list[dict]) -> dict:
    """서비스별 트리: 프로젝트 → 서비스 → 취약점"""
    snaps = {s.name: s for s in snapshots}
    root = _root(label, sub, snapshots, findings)
    for summ in summaries:
        name = summ["name"]
        snap = snaps.get(name)
        fs = _sort_findings([f for f in findings if service_of(f) == name])
        root["children"].append({
            "id": f"s-{name}", "kind": "service", "category": "SERVICE", "label": name, "service": name,
            "score": summ["score"], "failed": summ["failed"], "passed": summ["passed"],
            "severity": summ["worst"], "region": summ["region"],
            "children": [_leaf(f, snap, project_for_commands, public, node_id=f"sf-{f.rule_id}-{name}",
                               label=KNOWLEDGE[f.rule_id]["plain_title"], label_type="rule") for f in fs],
        })
    return root
