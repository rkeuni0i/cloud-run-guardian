"""툴 계층 테스트 (기획안 16장 '툴 단위 테스트'·'툴 격리 테스트') — 가짜 gcloud 로 실제 클라우드 없이."""
from __future__ import annotations

import argparse
import copy
import json
from pathlib import Path

import pytest

from guardian.tools import AGENT_TOOLS, Inventory, collect_inventory, read_only, run_checks, select_tools, summarize
from guardian.tools.base import TOOLS, ReadOnlyViolation, classify_error
from guardian.tools.cli import run as cli_run
from guardian.tools.cli import save_report
from guardian.tools.inventory import SECTIONS
from guardian.tools.registry import langchain_tools, sections_for, tools_for

FIX = Path(__file__).parent / "fixtures"
PROJECT = "demo-proj-01"
FAKE_KEY = "AIza" + "Q" * 35          # 평문 비밀 (절대 결과·Inventory 에 나오면 안 됨)


def read(*parts):
    return json.loads(FIX.joinpath(*parts).read_text(encoding="utf-8"))


def denied(what="resource"):
    return RuntimeError(f"ERROR: (gcloud) PERMISSION_DENIED: The caller does not have permission on {what}")


def disabled(api):
    return RuntimeError(f"ERROR: {api} API has not been used in project 111 before or it is disabled.")


class FakeCloud:
    """명령(옵션 제외 단어들)의 앞부분으로 응답을 찾는다. 응답이 예외면 던지고, 함수면 args 로 호출한다."""

    def __init__(self, responses: dict[tuple, object]):
        self.responses = responses
        self.calls: list[list[str]] = []

    def __call__(self, args):
        self.calls.append(args)
        words = tuple(a for a in args if not a.startswith("-"))
        for key in sorted(self.responses, key=len, reverse=True):
            if words[:len(key)] == key:
                v = self.responses[key]
                v = v(args) if callable(v) and not isinstance(v, Exception) else v
                if isinstance(v, Exception):
                    raise v
                return copy.deepcopy(v)
        raise AssertionError(f"예상치 못한 gcloud 호출: {args}")


def run_services():
    svcs = [read(n, "service.json") for n in ("cafe-core", "gemini-chat", "minutes-agent", "syncspace-360")]
    # cafe-core 에 평문 API 키를 심는다 (DATA-01 위반 + 값이 새지 않는지 확인용)
    svcs[0]["spec"]["template"]["spec"]["containers"][0].setdefault("env", []).append({"name": "PAYMENT_API_KEY", "value": FAKE_KEY})
    # 픽스처는 서비스 계정 교체 실습 '후' 상태라 모두 전용 계정 → cafe-core 만 교체 전(기본 Compute 계정)으로
    svcs[0]["spec"]["template"]["spec"].pop("serviceAccountName", None)
    return svcs


def run_iam(args):
    return read(args[3], "iam-policy.json")


def revisions():
    out = [{"metadata": {"name": f"cafe-core-0000{i}-x", "labels": {"serving.knative.dev/service": "cafe-core"}}}
           for i in range(2, 8)]
    out[-1]["metadata"]["name"] = "cafe-core-00007-xol"       # 트래픽 100% 리비전
    return out


def student_project(override: dict | None = None) -> FakeCloud:
    """흔한 학생 프로젝트: 기본값 그대로, 조직 정책·결제·SCC 권한 없음."""
    r = {
        ("projects", "describe"): {"projectId": PROJECT, "projectNumber": "111"},
        ("projects", "get-iam-policy"): {"bindings": [
            {"role": "roles/owner", "members": ["user:alice@example.com"]},
            {"role": "roles/editor", "members": ["serviceAccount:111-compute@developer.gserviceaccount.com",
                                                 "user:bob@example.com"]},
            {"role": "roles/run.admin", "members": ["group:devs@example.com"]}], "etag": "BwX"},
        ("services", "list"): [{"config": {"name": n}} for n in (
            "run.googleapis.com", "compute.googleapis.com", "storage.googleapis.com", "iam.googleapis.com",
            "secretmanager.googleapis.com", "artifactregistry.googleapis.com")],
        ("run", "services", "list"): run_services(),
        ("run", "services", "get-iam-policy"): run_iam,
        ("run", "revisions", "list"): revisions(),
        ("storage", "buckets", "list"): [
            {"name": "demo-proj-01_cloudbuild", "location": "US", "public_access_prevention": "inherited",
             "uniform_bucket_level_access": False},
            {"name": "demo-data", "location": "ASIA-NORTHEAST3", "public_access_prevention": "enforced",
             "uniform_bucket_level_access": True}],
        ("compute", "firewall-rules", "list"): [
            {"name": "default-allow-ssh", "direction": "INGRESS", "sourceRanges": ["0.0.0.0/0"],
             "allowed": [{"IPProtocol": "tcp", "ports": ["22"]}], "logConfig": {"enable": False}},
            {"name": "default-allow-internal", "direction": "INGRESS", "sourceRanges": ["10.128.0.0/9"],
             "allowed": [{"IPProtocol": "all"}]}],
        ("compute", "networks", "list"): [{"name": "default", "autoCreateSubnetworks": True}],
        ("compute", "instances", "list"): [{"name": "vm-1", "zone": "zones/us-central1-a",
                                            "networkInterfaces": [{"accessConfigs": [{"natIP": "34.1.2.3"}]}],
                                            "shieldedInstanceConfig": {"enableVtpm": False}}],
        ("compute", "project-info", "describe"): {"commonInstanceMetadata": {"items": []}},
        ("iam", "service-accounts", "list"): [{"email": "111-compute@developer.gserviceaccount.com"}],
        ("iam", "service-accounts", "keys", "list"): [{"name": "projects/-/serviceAccounts/x/keys/abc123",
                                                      "keyType": "USER_MANAGED"}],
        ("secrets", "list"): [{"name": "projects/111/secrets/GEMINI_API_KEY"}],
        ("logging", "metrics", "list"): [],
        ("beta", "monitoring", "policies", "list"): RuntimeError("ERROR: (gcloud) Invalid choice: 'beta'."),
        ("resource-manager", "org-policies", "describe"): denied("organization policy"),
        ("asset",): disabled("Cloud Asset"),
        ("builds", "list"): [{"id": "b1", "serviceAccount": "projects/demo/serviceAccounts/111-compute@developer.gserviceaccount.com"}],
        ("eventarc", "triggers", "list"): disabled("Eventarc"),
        ("container", "binauthz"): disabled("Binary Authorization"),
        ("billing",): denied("billing account"),
        ("scc",): denied("security center"),
        ("recommender",): denied("recommender"),
    }
    r.update(override or {})
    return FakeCloud(r)


EXPECTED_STUDENT = {
    "1-2": "fail", "1-3": "fail", "1-5": "fail", "1-7": "fail", "1-8": "manual",
    "2-2": "fail", "2-4": "fail", "2-5": "fail", "2-6": "fail", "2-7": "fail", "2-8": "manual",
    "3-1": "manual", "3-2": "fail", "3-3": "fail", "3-4": "fail", "3-5": "fail", "3-7": "manual", "3-8": "fail",
    "3-9": "manual",
    "4-1": "fail", "4-2": "fail", "4-3": "fail", "4-4": "fail", "4-5": "fail", "4-6": "fail", "4-7": "manual",
    "5-1": "fail", "5-2": "manual", "5-4": "manual", "5-5": "pass", "5-6": "fail",
}


@pytest.fixture
def student(tmp_path):
    fake = student_project()
    inv = collect_inventory(PROJECT, fake, evidence_dir=tmp_path)
    return inv, run_checks(inv), fake


# ------------------------------------------------------------------ 전체 점검
def test_all_31_items_have_a_tool_and_expected_status(student):
    inv, results, _ = student
    assert len(TOOLS) == 31 and len(results) == 31
    assert {r.item_id: r.status for r in results} == EXPECTED_STUDENT
    for r in results:
        assert r.tool.startswith("check_") and r.area and r.title and r.evidence and r.checked_at


def test_failures_explain_why_with_resources(student):
    _, results, _ = student
    by = {r.item_id: r for r in results}
    assert "auditConfigs 없음" in by["1-2"].evidence
    assert by["1-5"].resources == ["default-allow-ssh"]
    assert set(by["2-2"].resources) == {"demo-proj-01_cloudbuild"}
    assert "minutes-agent" in by["2-4"].evidence and "IAM-01" in by["2-4"].evidence
    assert by["3-2"].facts["service_accounts_with_basic_role"] == ["serviceAccount:111-compute@developer.gserviceaccount.com"]
    assert by["3-3"].resources and "cafe-core" in by["3-3"].resources
    assert by["3-4"].facts["active_user_keys"] == {"111-compute@developer.gserviceaccount.com": 1}
    assert by["3-5"].resources == ["cafe-core"] and "PAYMENT_API_KEY" in by["3-5"].evidence
    assert by["4-3"].facts["max_instances"]["minutes-agent"] == "3" and "minutes-agent" not in by["4-3"].resources
    assert by["4-6"].facts["inactive_revisions"] == {"cafe-core": 5}
    assert by["5-2"].facts["regions"]  # 권한이 없어도 실제 리전 분포는 보여 준다


def test_permission_and_disabled_api_are_never_guessed_as_pass(student):
    inv, results, _ = student
    by = {r.item_id: r for r in results}
    assert inv.errors["org_policy_domains"].kind == "permission"
    assert inv.errors["eventarc"].kind == "api_disabled"
    assert by["4-7"].status == "manual" and "권한" in by["4-7"].evidence      # SCC 권한 없음
    assert by["4-2"].status == "fail"                                         # Eventarc 꺼짐 = 자동 점검 없음
    assert "1-7" in by and by["1-7"].facts["alert_policies"] == "unavailable"


def test_summary_counts(student):
    _, results, _ = student
    s = summarize(results)
    assert sum(s["total"].values()) == 31 and s["auto_tools"] == 27 and s["manual_tools"] == 4
    assert s["by_area"]["access"]["fail"] == 5


# ------------------------------------------------------------------ 비밀 값 · 읽기 전용
def test_secret_values_never_leave_the_inventory(student):
    inv, results, _ = student
    assert any(e.value == FAKE_KEY for s in inv.snapshots for e in s.env)      # 규칙 엔진은 값을 본다
    dumped = json.dumps(inv.to_dict(), ensure_ascii=False) + json.dumps([r.to_dict() for r in results], ensure_ascii=False)
    assert FAKE_KEY not in dumped and "AIza" not in dumped
    cafe = next(s for s in inv.sections["run"] if s["name"] == "cafe-core")
    assert {"name": "PAYMENT_API_KEY", "secret_ref": False, "secret_version": None} in cafe["env"]


def test_only_read_only_commands_are_called(student):
    _, _, fake = student
    for args in fake.calls:
        words = [a for a in args if not a.startswith("-")]
        assert not any(w in ("create", "update", "delete", "set-iam-policy", "add-iam-policy-binding", "deploy",
                             "access", "enable", "disable") for w in words), args


@pytest.mark.parametrize("args", [
    ["run", "services", "update", "x", "--ingress=internal"],
    ["projects", "add-iam-policy-binding", "p", "--member=user:a@b.c", "--role=roles/owner"],
    ["secrets", "versions", "access", "latest", "--secret=X"],
    ["services", "enable", "cloudasset.googleapis.com"],
    ["iam", "service-accounts", "keys", "create", "k.json"],
    ["run", "services", "list", "--impersonate-service-account=x@y.iam.gserviceaccount.com"],
])
def test_read_only_runner_rejects_changes(args):
    calls = []
    with pytest.raises(ReadOnlyViolation):
        read_only(calls.append)(args)
    assert calls == []


def test_read_only_runner_allows_queries():
    calls = []
    read_only(lambda a: calls.append(a))(["run", "services", "list"])
    read_only(lambda a: calls.append(a))(["resource-manager", "org-policies", "describe", "constraints/x", "--effective"])
    assert len(calls) == 2


def test_every_inventory_section_uses_only_allowlisted_commands(tmp_path):
    """수집 함수가 쓰는 명령이 모두 허용 목록 안인지 (허용 목록 밖이면 ReadOnlyViolation 으로 바로 실패)."""
    inv = collect_inventory(PROJECT, student_project(), evidence_dir=tmp_path)
    assert set(inv.sections) | set(inv.errors) == set(SECTIONS)


@pytest.mark.parametrize("msg, kind", [
    ("PERMISSION_DENIED: caller does not have permission", "permission"),
    ("Cloud Asset API has not been used in project 1 before or it is disabled", "api_disabled"),
    ("Reauthentication failed. cannot prompt during non-interactive execution", "auth"),
    ("Invalid choice: 'beta'", "other"),
])
def test_error_classification(msg, kind):
    assert classify_error(msg) == kind


def test_expired_login_gives_error_not_pass(tmp_path):
    def fail_all(args):
        raise RuntimeError("Reauthentication failed.")
    inv = collect_inventory(PROJECT, fail_all, evidence_dir=tmp_path)
    results = run_checks(inv)
    assert not any(r.status == "pass" for r in results)
    assert {r.status for r in results if r.item_id in ("1-2", "3-2", "2-5")} == {"error"}
    assert "gcloud auth login" in next(r for r in results if r.item_id == "1-2").evidence


# ------------------------------------------------------------------ 통과하는 경우
def good_inventory(tmp_path, sections: dict | None = None) -> Inventory:
    inv = collect_inventory(PROJECT, student_project({
        ("projects", "get-iam-policy"): {"bindings": [
            {"role": "roles/owner", "members": ["group:admins@example.com"]},
            {"role": "roles/run.developer", "members": ["group:devs@example.com"]}],
            "auditConfigs": [{"service": "allServices", "auditLogConfigs": [{"logType": "DATA_READ"},
                                                                             {"logType": "DATA_WRITE"}]}]},
        ("services", "list"): [{"config": {"name": n}} for n in (
            "run.googleapis.com", "cloudasset.googleapis.com", "containerscanning.googleapis.com",
            "binaryauthorization.googleapis.com", "dlp.googleapis.com")],
        ("asset",): [{"resource": "//run.googleapis.com/projects/p/locations/r/services/cafe-core"}],
        ("logging", "metrics", "list"): [
            {"name": "iam-change", "filter": 'protoPayload.methodName="SetIamPolicy"'},
            {"name": "fw-change", "filter": 'resource.type="gce_firewall_rule"'},
            {"name": "sa-key", "filter": 'protoPayload.methodName:"CreateServiceAccountKey"'},
            {"name": "audit-change", "filter": "protoPayload.serviceData.policyDelta.auditConfigDeltas:*"}],
        ("beta", "monitoring", "policies", "list"): [{"displayName": "보안 변경", "notificationChannels": ["c"],
            "conditions": [{"conditionThreshold": {"filter": f'metric.type="logging.googleapis.com/user/{m}"'}}
                           for m in ("iam-change", "fw-change", "sa-key", "audit-change")]}],
        ("compute", "firewall-rules", "list"): [
            {"name": "allow-https", "direction": "INGRESS", "sourceRanges": ["0.0.0.0/0"],
             "allowed": [{"IPProtocol": "tcp", "ports": ["443"]}], "logConfig": {"enable": True}}],
        ("compute", "networks", "list"): [{"name": "prod-vpc", "autoCreateSubnetworks": False}],
        ("compute", "instances", "list"): [{"name": "vm-1", "zone": "zones/asia-northeast3-a",
                                            "metadata": {"items": [{"key": "enable-oslogin", "value": "TRUE"}]},
                                            "shieldedInstanceConfig": {"enableVtpm": True, "enableIntegrityMonitoring": True}}],
        ("iam", "service-accounts", "keys", "list"): [],
        ("resource-manager", "org-policies", "describe"): lambda a: (
            {"listPolicy": {"allowedValues": ["C0abc123"]}} if "allowedPolicyMemberDomains" in a[3]
            else {"listPolicy": {"allowedValues": ["in:asia-northeast3-locations", "in:us-locations"]}}
            if "resourceLocations" in a[3] else {"booleanPolicy": {"enforced": True}}),
        ("builds", "list"): [{"serviceAccount": "projects/p/serviceAccounts/builder@demo-proj-01.iam.gserviceaccount.com"}],
        ("eventarc", "triggers", "list"): [{"name": "projects/p/locations/r/triggers/guardian-on-deploy", "eventFilters": [
            {"attribute": "type", "value": "google.cloud.audit.log.v1.written"},
            {"attribute": "serviceName", "value": "run.googleapis.com"}]}],
        ("billing", "projects", "describe"): {"billingAccountName": "billingAccounts/0X", "billingEnabled": True},
        ("billing", "budgets", "list"): [{"displayName": "월 예산", "budgetFilter": {"projects": ["projects/111"]}}],
        ("scc", "manage"): {"effectiveEnablementState": "ENABLED"},
        ("scc", "findings"): [{"finding": {"category": "OPEN_FIREWALL", "severity": "MEDIUM"}}],
        **(sections or {})}), evidence_dir=tmp_path)
    return inv


def test_good_configuration_passes(tmp_path):
    save_report(PROJECT, "inv-x", [], {}, out_dir=tmp_path)       # 5-6 증적
    inv = good_inventory(tmp_path)
    by = {r.item_id: r for r in run_checks(inv)}
    must_pass = ["1-2", "1-3", "1-5", "1-7", "1-8", "2-5", "2-6", "3-2", "3-4", "3-7", "3-8", "4-1", "4-2", "4-4",
                 "4-7", "5-4", "5-5", "5-6"]
    assert {i: by[i].status for i in must_pass} == {i: "pass" for i in must_pass}, \
        {i: by[i].evidence for i in must_pass if by[i].status != "pass"}
    assert by["5-1"].status == "manual"                     # DLP 켜짐 → Discovery 는 콘솔 확인
    assert by["4-5"].status == "fail"                       # API 켜졌지만 정책이 ALWAYS_ALLOW(빈 정책)
    # 실제 리전: Cloud Run asia-northeast3·us-central1, 버킷 US·ASIA-NORTHEAST3, VM asia-northeast3 → 모두 허용 안
    assert by["5-2"].status == "pass", by["5-2"].evidence


def test_resource_outside_allowed_regions_fails(tmp_path):
    inv = good_inventory(tmp_path, {("resource-manager", "org-policies", "describe"): lambda a: (
        {"listPolicy": {"allowedValues": ["in:asia-northeast3-locations"]}} if "resourceLocations" in a[3]
        else {"booleanPolicy": {"enforced": True}})})
    r = run_checks(inv, [TOOLS["check_resource_locations"]])[0]
    assert r.status == "fail" and "us-central1" in r.evidence and "run:minutes-agent" in r.resources


def test_resource_location_matching(tmp_path):
    from guardian.tools.checks.compliance import _allowed, _region_of
    assert _region_of("us-central1-a") == "us-central1" and _region_of("asia-northeast3") == "asia-northeast3"
    assert _allowed("asia-northeast3", ["in:asia-northeast3-locations"])
    assert _allowed("us", ["in:us-locations"]) and _allowed("us-central1", ["in:us-locations"])
    assert not _allowed("europe-west1", ["in:asia-northeast3-locations"])


def test_public_service_declaration_passes_cloudrun_exposure(tmp_path):
    fake = student_project()
    inv = collect_inventory(PROJECT, fake, sections=["run"], public={"minutes-agent", "cafe-core", "gemini-chat",
                                                                     "syncspace-360"}, evidence_dir=tmp_path)
    r = run_checks(inv, [TOOLS["check_cloudrun_exposure"]])[0]
    assert r.status == "pass" and set(r.facts["declared_public"]) == {"minutes-agent", "cafe-core", "gemini-chat",
                                                                       "syncspace-360"}


# ------------------------------------------------------------------ 툴 격리
def test_tool_isolation_table():
    names = [n for tools in AGENT_TOOLS.values() for n in tools]
    assert not any(n.startswith("update_") for n in names)                      # 업데이트 툴은 아직 어디에도 없음
    assert not any(n.startswith("check_") for n in AGENT_TOOLS["supervisor"] + AGENT_TOOLS["qa_agent"])
    assert AGENT_TOOLS["permission_change_agent"] == ()
    risk = {a: AGENT_TOOLS[a] for a in ("visibility_agent", "misconfig_agent", "access_agent", "workload_agent",
                                        "compliance_agent")}
    assert {a: len(t) for a, t in risk.items()} == {"visibility_agent": 5, "misconfig_agent": 6, "access_agent": 8,
                                                     "workload_agent": 7, "compliance_agent": 5}
    for agent, tools in risk.items():
        assert {TOOLS[t].area for t in tools} == {agent.removesuffix("_agent")}
    assert sorted(n for t in risk.values() for n in t) == sorted(TOOLS)


def test_agent_cannot_run_other_areas_tool(student):
    inv, _, _ = student
    with pytest.raises(PermissionError):
        run_checks(inv, [TOOLS["check_basic_roles"]], agent="visibility_agent")
    assert [r.item_id for r in run_checks(inv, agent="compliance_agent")] == ["5-1", "5-2", "5-4", "5-5", "5-6"]


def test_partial_collection_reads_only_needed_sections(tmp_path):
    fake = student_project()
    tools = select_tools(area="access")
    inv = collect_inventory(PROJECT, fake, sections=sections_for(tools), evidence_dir=tmp_path)
    assert not any(c[0] in ("compute", "storage", "builds", "eventarc", "scc") for c in fake.calls)
    assert [r.item_id for r in run_checks(inv, tools)] == ["3-1", "3-2", "3-3", "3-4", "3-5", "3-7", "3-8", "3-9"]


def test_langchain_tools_return_check_results(student):
    inv, _, _ = student
    tools = langchain_tools("access_agent", lambda: inv)
    assert [t.name for t in tools] == list(AGENT_TOOLS["access_agent"])
    out = next(t for t in tools if t.name == "check_basic_roles").invoke({})
    assert out["item_id"] == "3-2" and out["status"] == "fail"
    with pytest.raises(KeyError):
        tools_for("hacker_agent")


# ------------------------------------------------------------------ CLI
def test_cli_check_area_json(capsys, tmp_path):
    args = argparse.Namespace(project=PROJECT, area="misconfig", item=None, public="", save=False, json=True)
    code = cli_run(args, runner=student_project())
    out = json.loads(capsys.readouterr().out)
    assert code == 1 and [r["item_id"] for r in out["results"]] == ["2-2", "2-4", "2-5", "2-6", "2-7", "2-8"]
    assert FAKE_KEY not in json.dumps(out)


def test_cli_text_output(capsys):
    args = argparse.Namespace(project=PROJECT, area=None, item=["1-5", "3-9"], public="", save=False, json=False)
    cli_run(args, runner=student_project())
    text = capsys.readouterr().out
    assert "로깅 꺼짐 1개" in text and "3-9" in text and "수동 확인" in text
    assert "합계: 위반 1 · 수동 확인 1" in text


def test_read_only_scope_failure_is_explained_in_plain_words():
    from guardian.tools.base import SectionUnavailable, _unavailable_text, unavailable_help
    e = SectionUnavailable("service_accounts", "permission",
                           "PERMISSION_DENIED ACCESS_TOKEN_SCOPE_INSUFFICIENT: Request had insufficient authentication scopes.")
    text = _unavailable_text(e)
    assert "보기 전용 권한" in text and "서비스 계정" in text and "ACCESS_TOKEN" not in text and "로컬 모드" not in text
    assert "콘솔" in unavailable_help(e.section, e.kind, e.message)["fix"]
