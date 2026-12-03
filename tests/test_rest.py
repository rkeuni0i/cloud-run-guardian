"""REST 실행기: 읽기 전용 · 주소·값 검사 · 페이지 이어 받기 · 오류 분류 · 토큰 처리 (가짜 HTTP, 네트워크 없음)."""
from __future__ import annotations

import pytest

from guardian.rest import HANDLERS, RestRunner, TokenRest
from guardian.tools.base import READ_ONLY_COMMANDS, ReadOnlyViolation, classify_error, read_only
from guardian.tools.inventory import collect_inventory

P = "demo-project"
TOKEN = "ya29.secret-token"


class FakeHttp:
    def __init__(self, routes: dict):
        self.routes = routes            # (method, url) → 응답 또는 [응답들] (같은 주소를 여러 번 부를 때)
        self.calls: list[dict] = []

    def __call__(self, method, url, params, json, headers):
        self.calls.append({"method": method, "url": url, "params": dict(params or {}), "json": json, "headers": dict(headers)})
        r = self.routes.get((method, url))
        if r is None:
            return 404, {"error": {"code": 404, "status": "NOT_FOUND", "message": f"no route {url}"}}
        if isinstance(r, list):
            return r.pop(0)
        return r


def runner(routes, token=None):
    http = FakeHttp(routes)
    return RestRunner(P, token or (lambda refresh=False: TOKEN), http=http), http


def test_every_read_only_command_has_a_rest_handler():
    assert set(READ_ONLY_COMMANDS) == set(HANDLERS)


def test_refuses_writes_other_hosts_and_unknown_commands():
    r, http = runner({})
    with pytest.raises(ReadOnlyViolation):
        r(["compute", "firewall-rules", "update", "x"])
    with pytest.raises(ReadOnlyViolation):
        r._request("POST", f"https://compute.googleapis.com/compute/v1/projects/{P}/global/firewalls/x")
    with pytest.raises(ReadOnlyViolation):
        r._request("DELETE", f"https://run.googleapis.com/v1/projects/{P}/locations/x/services/y")
    with pytest.raises(ReadOnlyViolation):
        r._request("GET", "https://evil.example.com/x")
    with pytest.raises(ReadOnlyViolation):
        r._request("GET", "http://compute.googleapis.com/x")          # https 만
    assert not http.calls
    # 앞단 허용 목록도 그대로 걸린다
    with pytest.raises(ReadOnlyViolation):
        read_only(r)(["projects", "set-iam-policy", P, "p.json"])


def test_values_are_checked_before_they_reach_the_url():
    r, http = runner({})
    for args in (["run", "services", "describe", "svc", "--region=evil.com/x#"],
                 ["run", "services", "describe", "../x", "--region=asia-northeast3"],
                 ["iam", "service-accounts", "keys", "list", "--iam-account=a/b"],
                 ["asset", "search-all-iam-policies", "--scope=organizations/1", "--query=x"]):
        with pytest.raises(RuntimeError):
            r(args)
    assert not http.calls


def test_token_only_in_header_and_paging_is_followed():
    url = f"https://serviceusage.googleapis.com/v1/projects/{P}/services"
    r, http = runner({("GET", url): [(200, {"services": [{"config": {"name": "a.googleapis.com"}}], "nextPageToken": "t2"}),
                                       (200, {"services": [{"config": {"name": "b.googleapis.com"}}]})]})
    out = r(["services", "list", "--enabled"])
    assert [s["config"]["name"] for s in out] == ["a.googleapis.com", "b.googleapis.com"]
    assert http.calls[0]["params"]["filter"] == "state:ENABLED" and http.calls[1]["params"]["pageToken"] == "t2"
    for c in http.calls:
        assert c["headers"]["Authorization"] == f"Bearer {TOKEN}"
        assert TOKEN not in c["url"] and TOKEN not in str(c["params"])


def test_cloud_run_shapes_match_gcloud():
    items = [{"metadata": {"name": "svc", "labels": {"cloud.googleapis.com/location": "asia-northeast3"}}}]
    r, http = runner({
        ("GET", f"https://run.googleapis.com/apis/serving.knative.dev/v1/namespaces/{P}/services"): (200, {"items": items}),
        ("GET", f"https://asia-northeast3-run.googleapis.com/apis/serving.knative.dev/v1/namespaces/{P}/services/svc"): (200, items[0]),
        ("GET", f"https://run.googleapis.com/v1/projects/{P}/locations/asia-northeast3/services/svc:getIamPolicy"):
            (200, {"bindings": [{"role": "roles/run.invoker", "members": ["allUsers"]}]}),
    })
    assert r(["run", "services", "list"]) == items                          # gcloud 처럼 목록만
    assert r(["run", "services", "describe", "svc", "--region=asia-northeast3"])["metadata"]["name"] == "svc"
    assert r(["run", "services", "get-iam-policy", "svc", "--region=asia-northeast3"])["bindings"][0]["members"] == ["allUsers"]


def test_read_only_post_only_for_iam_policy_and_effective_org_policy():
    r, http = runner({
        ("POST", f"https://cloudresourcemanager.googleapis.com/v1/projects/{P}:getIamPolicy"): (200, {"bindings": []}),
        ("POST", f"https://cloudresourcemanager.googleapis.com/v1/projects/{P}:getEffectiveOrgPolicy"):
            (200, {"constraint": "constraints/gcp.resourceLocations", "listPolicy": {"allowedValues": ["in:asia-locations"]}}),
    })
    assert r(["projects", "get-iam-policy", P]) == {"bindings": []}
    assert r(["resource-manager", "org-policies", "describe", "constraints/gcp.resourceLocations", "--effective"])["listPolicy"]
    assert http.calls[1]["json"] == {"constraint": "constraints/gcp.resourceLocations"}


def test_aggregated_instances_are_flattened():
    r, _ = runner({("GET", f"https://compute.googleapis.com/compute/v1/projects/{P}/aggregated/instances"):
                   (200, {"items": {"zones/a": {"instances": [{"name": "vm1"}]}, "zones/b": {"warning": {}},
                                    "zones/c": {"instances": [{"name": "vm2"}]}}})})
    assert [v["name"] for v in r(["compute", "instances", "list"])] == ["vm1", "vm2"]


def test_errors_keep_the_same_meaning_as_gcloud_errors():
    def err(status, s, reason=None, msg="x"):
        return status, {"error": {"code": status, "status": s, "message": msg,
                                  "details": [{"reason": reason}] if reason else []}}
    sa = f"https://iam.googleapis.com/v1/projects/{P}/serviceAccounts"
    r, _ = runner({("GET", sa): err(403, "PERMISSION_DENIED", msg="Permission 'iam.serviceAccounts.list' denied")})
    with pytest.raises(RuntimeError) as e:
        r(["iam", "service-accounts", "list"])
    assert classify_error(str(e.value)) == "permission"
    # 이 프로젝트에서 API 가 꺼짐 → 사용량 프로젝트를 붙여 한 번 더 확인한 뒤 'API 꺼짐'
    pol = f"https://binaryauthorization.googleapis.com/v1/projects/{P}/policy"
    r, http = runner({("GET", pol): [err(403, "PERMISSION_DENIED", "SERVICE_DISABLED", "API has not been used in project 123"),
                                     err(403, "PERMISSION_DENIED", "SERVICE_DISABLED", "API has not been used in project 123")]})
    with pytest.raises(RuntimeError) as e:
        r(["container", "binauthz", "policy", "export"])
    assert classify_error(str(e.value)) == "api_disabled"
    assert "x-goog-user-project" not in http.calls[0]["headers"] and http.calls[1]["headers"]["x-goog-user-project"] == P
    # 토큰을 만든 앱 쪽 프로젝트에서 꺼진 것이었으면, 다시 확인한 요청이 성공한다
    r, http = runner({("GET", pol): [err(403, "PERMISSION_DENIED", "SERVICE_DISABLED", "used in project 32555940559"),
                                     (200, {"defaultAdmissionRule": {"evaluationMode": "ALWAYS_ALLOW"}})]})
    assert r(["container", "binauthz", "policy", "export"])["defaultAdmissionRule"]["evaluationMode"] == "ALWAYS_ALLOW"
    # 읽기 범위 부족은 그대로 알려서 '로컬 모드로 확인' 안내가 나오게
    r, _ = runner({("GET", sa): err(403, "PERMISSION_DENIED", "ACCESS_TOKEN_SCOPE_INSUFFICIENT", "insufficient authentication scopes")})
    with pytest.raises(RuntimeError, match="SCOPE"):
        r(["iam", "service-accounts", "list"])


def test_quota_retry_is_decided_per_request_even_when_another_thread_switched_it_on():
    """동시에 나간 요청: 다른 요청이 먼저 '사용량 프로젝트 붙이기'를 켜도, 머리글 없이 나갔던 이 요청은 다시 시도한다."""
    url = f"https://securitycentermanagement.googleapis.com/v1/projects/{P}/locations/global/securityCenterServices/x"
    quota_err = (403, {"error": {"code": 403, "status": "PERMISSION_DENIED", "message": "requires a quota project",
                                 "details": [{"reason": "SERVICE_DISABLED"}]}})
    r, http = runner({})

    def send(method, u, params, json, headers):
        http.calls.append(dict(headers))
        if "x-goog-user-project" not in headers:
            r._quota = True                     # 그 사이 다른 스레드가 켠 상황
            return quota_err
        return 200, {"effectiveEnablementState": "DISABLED"}
    r._http = send
    assert r(["scc", "manage", "services", "describe", "x"])["effectiveEnablementState"] == "DISABLED"
    assert len(http.calls) == 2


def test_expired_token_is_refreshed_once_then_reported_as_login_problem():
    seen = []

    def token(refresh=False):
        seen.append(refresh)
        return TOKEN
    url = f"https://secretmanager.googleapis.com/v1/projects/{P}/secrets"
    r, _ = runner({("GET", url): [(401, {"error": {"code": 401, "status": "UNAUTHENTICATED", "message": "expired"}}),
                                   (200, {"secrets": [{"name": f"projects/{P}/secrets/s1"}]})]}, token=token)
    assert r(["secrets", "list"])[0]["name"].endswith("/s1") and seen == [False, True]
    r, _ = runner({("GET", url): (401, {"error": {"code": 401, "status": "UNAUTHENTICATED", "message": "expired"}})})
    with pytest.raises(RuntimeError) as e:
        r(["secrets", "list"])
    assert classify_error(str(e.value)) == "auth"


def test_login_mode_uses_the_users_token():
    make = TokenRest().runner_for("user-token")
    run = make(P)
    assert isinstance(run, RestRunner) and run._token() == "user-token" and run.project == P
    with pytest.raises(ValueError):
        make("bad/project")


def test_inventory_runs_on_rest_and_records_failures_per_section():
    fw = f"https://compute.googleapis.com/compute/v1/projects/{P}/global/firewalls"
    r, _ = runner({("GET", fw): (200, {"items": [{"name": "allow-ssh", "sourceRanges": ["0.0.0.0/0"],
                                                  "allowed": [{"IPProtocol": "tcp", "ports": ["22"]}], "logConfig": {"enable": False}}]})})
    inv = collect_inventory(P, r, sections=["firewalls", "networks"])
    assert inv.sections["firewalls"][0]["name"] == "allow-ssh" and inv.sections["firewalls"][0]["logging"] is False
    assert "networks" in inv.errors                                           # 404 → 그 영역만 실패
