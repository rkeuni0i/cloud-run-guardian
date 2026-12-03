"""Phase 5 실제 실행: 실행 계정 가장 · 쓰기 허용 목록 · 재점검 · 자동 되돌리기 · 실행 대상 제한 (가짜 gcloud)."""
from __future__ import annotations

import pytest

from guardian.agents.permission_change.identity import ExecutionRefused, GcloudExecutor, check_command
from guardian.agents.permission_change.service import PermissionChangeService
from guardian.agents.permission_change.store import ChangeStore
from test_changes import P, SharedRunner, approve, draft

IMP = f"--impersonate-service-account=guardian-executor@{P}.iam.gserviceaccount.com"


class FakeExec(GcloudExecutor):
    """실행 계정으로 gcloud 를 부른 것처럼: 방화벽 로깅 명령이면 공유 데모 데이터를 실제로 바꾼다."""

    def __init__(self, shared: SharedRunner, *, apply: bool = True, fail_on: str | None = None, projects=(P,)):
        super().__init__(set(projects), exe="gcloud", run=self._fake)
        self.shared, self.apply, self.fail_on = shared, apply, fail_on
        self.calls: list[list[str]] = []

    def _fake(self, cmd, **kw):
        self.calls.append(cmd)
        assert "CLOUDSDK_AUTH_ACCESS_TOKEN_FILE" not in kw["env"]      # 사용자 토큰이 섞이지 않음

        class R:
            returncode, stdout, stderr = 0, "", ""
        if self.fail_on and self.fail_on in " ".join(cmd):
            R.returncode, R.stderr = 1, "ERROR: (gcloud) permission denied"
            return R
        if "firewall-rules" in cmd and "update" in cmd and self.apply:
            name = cmd[cmd.index("update") + 1]
            for r in self.shared.runner.responses[("compute", "firewall-rules", "list")]:
                if r["name"] == name:
                    r["logConfig"] = {"enable": "--enable-logging" in cmd}
        return R


def live_svc(**kw):
    shared = SharedRunner()
    ex = FakeExec(shared, **kw)
    s = PermissionChangeService(shared, demo_runner_for=shared, store=ChangeStore(":memory:"), execute=ex)
    return s, shared, ex


def fw_request(s):
    return s.submit(draft("enable_firewall_logging", {"rule": "default-allow-ssh"}, "1-5"), P, demo=False)


def test_write_allowlist_refuses_anything_else():
    ok = ["gcloud", "compute", "firewall-rules", "update", "r", "--enable-logging", f"--project={P}", IMP]
    check_command(ok, P)
    bad = [
        ["gcloud", "compute", "firewall-rules", "delete", "r", f"--project={P}", IMP],                 # 허용 안 된 명령
        ["gcloud", "projects", "set-iam-policy", P, "p.json", f"--project={P}", IMP],                 # IAM 정책 수정 불가
        ["gcloud", "compute", "firewall-rules", "update", "r", f"--project={P}"],                     # 실행 계정 없음
        ["gcloud", "compute", "firewall-rules", "update", "r", f"--project={P}",
         "--impersonate-service-account=owner@x.iam.gserviceaccount.com"],                              # 다른 계정
        ["gcloud", "compute", "firewall-rules", "update", "r", f"--project={P}", IMP, "--account=me@x.com"],
        ["gcloud", "compute", "firewall-rules", "update", "r", "--project=other-proj", IMP],           # 다른 프로젝트
        ["<policy.json 편집>"],
    ]
    for argv in bad:
        with pytest.raises(ExecutionRefused):
            check_command(argv, P)
    with pytest.raises(ExecutionRefused, match="실제 실행이 켜진"):
        GcloudExecutor({"some-other-project"}, run=lambda *a, **k: None)(ok, P)


def test_live_low_risk_change_runs_verifies_and_completes():
    s, shared, ex = live_svc()
    cr = fw_request(s)
    assert cr["status"] == "pending_approval" and cr["will_execute"] is True
    done = approve(s, cr)
    assert done["status"] == "completed", done.get("note")
    ex_ = done["execution"]
    assert ex_["mode"] == "live" and ex_["executed"] and ex_["ok"] and all(r["ok"] for r in ex_["results"])
    cmd = ex.calls[0]
    assert cmd[1:4] == ["compute", "firewall-rules", "update"] and IMP in cmd and "--quiet" in cmd
    assert done["verification"]["status"] == "pass" and done["verification"]["changed"]
    actions = [a["action"] for a in done["audit"]]
    assert "executor_start" in actions and "executor_step" in actions and "verify" in actions and actions[-1] == "closed"
    assert s.store.verify_chain()["ok"]


def test_change_that_does_not_take_effect_is_rolled_back():
    s, shared, ex = live_svc(apply=False)          # 명령은 성공했다고 나오지만 설정이 안 바뀜
    done = approve(s, fw_request(s))
    assert done["verification"]["status"] == "fail"
    assert done["status"] == "rolled_back"
    assert any("--no-enable-logging" in c for c in ex.calls)           # 승인 때 보여 준 되돌리기 명령
    assert done["execution"]["rollback_results"][0]["ok"]


def test_failed_step_stops_and_nothing_to_roll_back():
    s, shared, ex = live_svc(fail_on="firewall-rules update")
    done = approve(s, fw_request(s))
    assert done["status"] == "failed" and not done["execution"]["ok"]
    assert "permission denied" in done["execution"]["results"][0]["error"]
    assert len(ex.calls) == 1                                           # 실패한 단계 뒤로 더 실행하지 않음


def test_same_target_is_not_requested_twice_while_open():
    s, shared, ex = live_svc()
    first = fw_request(s)
    again = fw_request(s)
    assert again["id"] == first["id"] and again.get("duplicate") and len(s.list()) == 1
    other = s.submit(draft("enable_firewall_logging", {"rule": "default-allow-rdp"}, "1-5"), P, demo=False)
    assert other["id"] != first["id"] and not other.get("duplicate")              # 다른 규칙은 새로
    done = approve(s, first)
    assert done["status"] == "completed"
    assert fw_request(s)["id"] != first["id"]                                     # 끝난 요청은 다시 만들 수 있음 (되돌린 뒤 재시연)


def test_rereview_reads_current_settings_and_needs_a_new_approval():
    s, shared, ex = live_svc()
    cr = fw_request(s)
    assert cr["direction"] == "improves"
    for r in shared.runner.responses[("compute", "firewall-rules", "list")]:      # 그 사이 누군가 로깅을 켬
        if r["name"] == "default-allow-ssh":
            r["logConfig"] = {"enable": True}
    again = s.rereview(cr["id"], "tester")
    assert again["status"] == "pending_approval" and again["id"] == cr["id"]
    assert again["direction"] == "neutral" and again["spec_hash"] != cr["spec_hash"]       # 지금 설정 기준으로 다시
    assert "rereview" in [a["action"] for a in again["audit"]]
    with pytest.raises(Exception):
        s.decide(cr["id"], {"decision": "approve", "by": "a", "spec_hash": cr["spec_hash"], "impact_ack": True})  # 옛 명세로는 승인 불가
    assert not ex.calls                                                                  # 재검토는 아무것도 바꾸지 않음
    assert s.store.verify_chain()["ok"]


def test_recheck_after_execution_shows_current_state_without_changing_anything():
    s, shared, ex = live_svc()
    done = approve(s, fw_request(s))
    assert done["status"] == "completed"
    calls = len(ex.calls)
    r = s.recheck(done["id"], "tester")
    assert r["recheck"]["status"] == "pass" and r["recheck"]["title"] == "변경 유지 중" and r["recheck"]["now"] == "로깅 켜짐"
    for rule in shared.runner.responses[("compute", "firewall-rules", "list")]:     # 사람이 되돌림 (로깅 끔)
        if rule["name"] == "default-allow-ssh":
            rule["logConfig"] = {"enable": False}
    r = s.recheck(done["id"], "tester")
    assert r["recheck"]["status"] == "fail" and r["recheck"]["back_to_before"] and r["recheck"]["title"] == "변경 전으로 돌아감" and "로깅 꺼짐" in r["recheck"]["note"]
    assert len(ex.calls) == calls                                                  # 조회만, 실행 없음
    assert [a["action"] for a in r["audit"]].count("recheck") == 2 and s.store.verify_chain()["ok"]
    with pytest.raises(Exception):
        s.recheck(fw_request(s)["id"], "tester")                                     # 승인 대기 요청은 재검토(rereview)로


def test_duplicates_piled_up_before_the_fix_are_closed_keeping_the_oldest():
    s, shared, ex = live_svc()
    a = fw_request(s)
    s.open_duplicate = lambda *args, **kw: None            # 고치기 전처럼 겹쳐 만들어진 상황 재현
    b = fw_request(s)
    assert a["id"] != b["id"]
    assert s.close_duplicates() == [b["id"]]
    closed = s.get(b["id"])
    assert closed["status"] == "duplicate" and a["id"] in closed["note"] and closed["status_label"] == "중복 요청으로 닫음"
    assert s.get(a["id"])["status"] == "pending_approval"
    with pytest.raises(Exception):
        approve(s, closed)                                   # 닫힌 요청은 승인할 수 없음
    assert s.store.verify_chain()["ok"]


def test_without_impersonation_permission_nothing_runs_and_card_says_why():
    s, shared, ex = live_svc()
    ex._probe = lambda project: (False, "Permission 'iam.serviceAccounts.getAccessToken' denied")
    cr = fw_request(s)
    assert cr["will_execute"] is False and "가장 권한" in cr["execution_plan"]
    done = approve(s, cr)
    assert done["status"] == "dry_run_done" and not ex.calls
    assert "가장할 권한" in done["execution"]["note"]
    # 관리자가 권한을 주면 (실패 결과 캐시가 지난 뒤) 다시 실행된다
    ex._probe = lambda project: (True, "")
    ex._ready.clear()
    assert approve(s, fw_request(s))["status"] == "completed"


def test_live_execution_is_limited_by_project_kind_and_default_account():
    # 실행이 켜지지 않은 프로젝트 → 드라이런
    s, shared, ex = live_svc(projects=("another-project",))
    done = approve(s, fw_request(s))
    assert done["status"] == "dry_run_done" and not ex.calls and "실제 실행이 켜진 프로젝트가 아니" in done["execution"]["note"]
    # 데모 데이터 → 드라이런
    s, shared, ex = live_svc()
    cr = s.submit(draft("enable_firewall_logging", {"rule": "default-allow-ssh"}, "1-5"), P, demo=True)
    assert cr["will_execute"] is False and approve(s, cr)["status"] == "dry_run_done" and not ex.calls
    # 자동 실행 대상이 아닌 종류(감사 로그: 프로젝트 IAM 정책 수정 필요) → 명령만
    s, shared, ex = live_svc()
    cr = s.submit(draft("enable_data_access_logs", {"services": ["iam.googleapis.com"]}, "1-2"), P, demo=False)
    assert cr["will_execute"] is False and "자동 실행되는 종류: " in cr["execution_plan"]
    assert "방화벽 규칙 로깅 켜기" in cr["execution_plan"]                # 무엇이면 실제로 실행되는지 카드에 보여 줌
    assert approve(s, cr)["status"] == "dry_run_done" and not ex.calls
    # 기본 Compute 계정(편집자)으로 실행 중인 서비스의 Cloud Run 변경 → 명령만
    s, shared, ex = live_svc()
    svc_name = next(x["metadata"]["name"] for x in shared.runner.responses[("run", "services", "list")]
                    if x["spec"]["template"]["spec"].get("serviceAccountName", "").endswith("-compute@developer.gserviceaccount.com"))
    cr = s.submit(draft("set_max_instances", {"service": svc_name, "max_instances": 3}, "4-3"), P, demo=False)
    if cr["status"] == "pending_approval":
        assert cr["will_execute"] is False and "기본 Compute" in cr["execution_plan"]
        done = approve(s, cr, reason="상한 설정")
        assert done["status"] == "dry_run_done" and not ex.calls


def test_verification_error_marks_unverified_and_recheck_succeeds():
    s, shared, ex = live_svc()
    cr = fw_request(s)

    orig_rf = s.deps.runner_for
    calls = {"n": 0}

    def fail_on_verify(project, demo):
        calls["n"] += 1
        if calls["n"] >= 2:
            def broken(_args):
                raise RuntimeError("verify network error")
            return broken
        return orig_rf(project, demo)

    s.deps.runner_for = fail_on_verify
    done = approve(s, cr)
    assert done["status"] == "unverified"
    assert done["status_label"] == "실행함 · 재점검 못 함"
    assert done["verification"]["status"] == "error"

    s.deps.runner_for = orig_rf
    checked = s.recheck(done["id"], "tester")
    assert checked["recheck"]["status"] == "pass"


def test_new_id_does_not_collide_after_erase_actor():
    s, shared, ex = live_svc()
    cr1 = s.submit(draft("enable_firewall_logging", {"rule": "default-allow-ssh"}, "1-5"), P, demo=False, requester="u-1")
    cr2 = s.submit(draft("enable_firewall_logging", {"rule": "default-allow-rdp"}, "1-5"), P, demo=False, requester="u-2")
    assert cr1["id"] != cr2["id"]
    s.store.erase_actor("u-1")
    cr3 = s.submit(draft("enable_firewall_logging", {"rule": "default-allow-icmp"}, "1-5"), P, demo=False, requester="u-3")
    assert cr3["id"] != cr2["id"] and cr3["id"].endswith("-0003")


def test_shared_change_type_checks_the_item_of_its_own_target():
    """API 켜기는 1-3·4-1 이 함께 쓰는 종류: 재점검·[재검토]는 대상 API 에 맞는 항목으로 (4-1 을 1-3 으로 보면 안 됨)."""
    from guardian.agents.permission_change.changes import check_item, target_still_failing
    from guardian.tools.base import CheckResult
    assert check_item("enable_api", {"api": "containerscanning.googleapis.com"}) == "4-1"
    assert check_item("enable_api", {"api": "cloudasset.googleapis.com"}) == "1-3"
    assert check_item("enable_api", {"api": "containerscanning.googleapis.com"}, "4-1") == "4-1"
    assert check_item("enable_firewall_logging", {"rule": "r"}) == "1-5"
    # 프로젝트 단위 항목(자원 목록 없음)은 항목이 위반이면 그 대상도 위반
    assert target_still_failing(CheckResult("4-1", "fail", "API 꺼짐", []), "containerscanning.googleapis.com")
    assert not target_still_failing(CheckResult("4-1", "pass", "켜짐", []), "containerscanning.googleapis.com")
    assert not target_still_failing(CheckResult("1-5", "fail", "x", ["other-rule"]), "default-allow-icmp")
