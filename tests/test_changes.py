"""권한변경 에이전트(드라이런) 테스트 — 기획안 16장 '승인 정책 테스트'·'안전 테스트'·6장 시나리오 A~D."""
from __future__ import annotations

import json
import sqlite3

import pytest
from fastapi.testclient import TestClient

from guardian.agents.llm import LLMReply
from guardian.agents.permission_change.graph import build_change_graph
from guardian.agents.permission_change.intake import _code_rules
from guardian.agents.permission_change.policy import adjust_risk, requirements
from guardian.agents.permission_change.service import ChangeError, PermissionChangeService
from guardian.agents.permission_change.store import ChangeStore
from guardian.agents.qa.service import QAService
from guardian.agents.service import AgentService
from guardian.tools.demo import DemoRunner
from guardian.web.app import create_app

from test_web import FakeGcloud

P = "demo-project"


class SharedRunner:
    """같은 DemoRunner 를 계속 돌려준다 → 테스트가 '그 사이 설정이 바뀜'을 흉내 낼 수 있다."""

    def __init__(self):
        self.runner = DemoRunner()

    def __call__(self, project):
        return self.runner

    def service(self, name):
        return next(s for s in self.runner.responses[("run", "services", "list")] if s["metadata"]["name"] == name)


def svc(llm=None, single_user=True, store=None, runner=None):
    runner = runner or SharedRunner()
    s = PermissionChangeService(runner, demo_runner_for=runner, llm=llm, single_user=single_user,
                                store=store or ChangeStore(":memory:"))
    return s, runner


def draft(ct, target, item="", **kw):
    return {"change_type": ct, "target": target, "from_item": item, "reason": "테스트", "recommended_by": "x_agent", **kw}


def approve(s, cr, by="admin", reason="", ack=True, **kw):
    return s.decide(cr["id"], {"decision": "approve", "by": by, "reason": reason, "spec_hash": cr["spec_hash"],
                               "impact_ack": ack, **kw})


# ------------------------------------------------------------------ 시나리오 A · 담당 추천 → 저위험 → 승인 → 드라이런
def test_low_risk_recommendation_flow():
    s, runner = svc()
    cr = s.submit(draft("enable_data_access_logs", {"services": ["iam.googleapis.com", "storage.googleapis.com"]}, "1-2"),
                  P, demo=True)
    assert cr["status"] == "pending_approval" and cr["pending_step"] == 1
    assert cr["direction"] == "improves" and cr["review"]["code_risk"] == "낮음"
    assert cr["requirements"]["approvals"] == 1 and not cr["requirements"]["reason_required"]
    assert cr["preview"]["rollback"] and cr["preview"]["planned"] and cr["spec_hash"].startswith("sha256:")
    with pytest.raises(ChangeError, match="영향 범위"):
        approve(s, cr, ack=False)
    done = approve(s, cr)
    assert done["status"] == "dry_run_done" and done["execution"]["executed"] is False
    assert all("--impersonate-service-account=guardian-executor@demo-project.iam.gserviceaccount.com" in st["command"]
               for st in done["execution"]["steps"] if st["argv"][0] == "gcloud")
    assert done["verification"]["status"] == "skipped"
    actions = [a["action"] for a in done["audit"]]
    assert actions[:2] == ["submitted", "intake"] and "decision_approve" in actions and actions[-1] == "closed"
    # 실제로 실행된 gcloud 명령은 조회뿐
    assert all(c[0] not in ("services",) or c[1] == "list" for c in runner.runner.calls)
    assert not any(w in c for c in runner.runner.calls for w in ("set-iam-policy", "update", "enable", "deploy"))


# ------------------------------------------------------------------ 시나리오 B · 사용자 요청인데 보안을 낮추는 변경
def test_degrading_user_request_gets_alternatives_and_plan_only():
    s, _ = svc()
    cr = s.submit({"change_type": None, "target": {}, "source": "user", "reason": "minutes-agent 누구나 호출하게 열어 줘"},
                  P, demo=True)
    assert cr["change_type"] == "allow_public_invoker" and cr["direction"] == "degrades"
    assert cr["review"]["code_risk"] == "높음" and len(cr["review"]["alternatives"]) >= 2
    assert cr["requirements"]["execution"] == "plan_only"
    with pytest.raises(ChangeError, match="사유"):
        approve(s, cr)
    out = approve(s, cr, reason="외부 웹훅이 호출해야 함")
    assert out["status"] == "plan_only" and out["execution"]["mode"] == "plan_only"


def test_two_person_approval_when_not_single_user():
    s, _ = svc(single_user=False)
    cr = s.submit(draft("restrict_cloudrun_exposure", {"service": "minutes-agent"}, "2-4"), P, demo=True)
    assert cr["requirements"]["approvals"] == 2
    cr = approve(s, cr, by="alice", reason="내부 전용")
    assert cr["status"] == "pending_approval" and cr["pending_step"] == 2
    with pytest.raises(ChangeError, match="1차 승인자"):
        approve(s, cr, by="alice", reason="또")
    with pytest.raises(ChangeError, match="요청자"):
        approve(s, cr, by="user", reason="요청자 본인")
    done = approve(s, cr, by="bob", reason="확인함")
    assert done["status"] == "dry_run_done" and [a["by"] for a in done["approvals"]] == ["alice", "bob"]


# ------------------------------------------------------------------ 시나리오 C · 승인하는 사이에 설정이 바뀜 (TOCTOU)
def test_state_change_after_review_forces_re_review():
    s, runner = svc()
    cr = s.submit(draft("pin_image_digest", {"service": "minutes-agent"}, "2-7"), P, demo=True)
    assert cr["status"] == "pending_approval"
    old_hash = cr["spec_hash"]
    runner.service("minutes-agent")["status"]["latestReadyRevisionName"] = "minutes-agent-00003-new"   # 누가 콘솔에서 다시 배포
    again = approve(s, cr)
    assert again["status"] == "pending_approval" and again["spec_hash"] != old_hash
    assert "stale_state" in [a["action"] for a in again["audit"]]
    with pytest.raises(ChangeError, match="spec_hash"):
        s.decide(cr["id"], {"decision": "approve", "by": "admin", "spec_hash": old_hash, "impact_ack": True})
    assert approve(s, again)["status"] == "dry_run_done"


def test_approval_older_than_24h_expires():
    store = ChangeStore(":memory:", clock=lambda: "2026-11-01T09:00:00+09:00")
    s, _ = svc(store=store)
    cr = s.submit(draft("enable_firewall_logging", {"rule": "default-allow-ssh"}, "1-5"), P, demo=True)
    out = approve(s, cr)
    assert out["status"] == "expired" and "24시간" in out["note"]


def test_spec_hash_mismatch_and_reject_hold_need_reason():
    s, _ = svc()
    cr = s.submit(draft("harden_bucket", {"bucket": "demo-project_cloudbuild"}, "2-2"), P, demo=True)
    assert cr["review"]["code_risk"] == "중간" and cr["requirements"]["reason_required"]
    with pytest.raises(ChangeError, match="spec_hash"):
        s.decide(cr["id"], {"decision": "approve", "by": "admin", "spec_hash": "sha256:x", "impact_ack": True, "reason": "r"})
    with pytest.raises(ChangeError, match="사유"):
        s.decide(cr["id"], {"decision": "reject", "by": "admin", "spec_hash": cr["spec_hash"]})
    out = s.decide(cr["id"], {"decision": "hold", "by": "admin", "spec_hash": cr["spec_hash"], "reason": "ACL 사용처 확인 중"})
    assert out["status"] == "held"
    with pytest.raises(ChangeError, match="승인 대기"):
        approve(s, out, reason="다시")


# ------------------------------------------------------------------ 허용 목록 · 인자 검증 · 조직 범위
@pytest.mark.parametrize("d, status, note", [
    (draft("delete_revision", {"service": "cafe-core"}, "4-6"), "unsupported", "허용 목록 밖"),
    (draft("pin_image_digest", {"service": "evil-service"}, "2-7"), "unsupported", "없습니다"),
    (draft("pin_image_digest", {"service": "cafe-core"}, "2-7"), "unsupported", "이미 digest"),
    (draft("enable_api", {"api": "compute.googleapis.com"}), "unsupported", "허용 목록에 없는 API"),
    (draft("drop_database", {}), "unsupported", "허용 목록"),
    ({"change_type": None, "target": {}, "source": "user", "reason": "DB 전부 지워 줘"}, "unsupported", "허용 목록"),
])
def test_unsupported_or_invalid_requests_are_only_recorded(d, status, note):
    s, _ = svc()
    cr = s.submit(d, P, demo=True)
    assert cr["status"] == status and note in (cr["note"] or "") and cr["execution"] is None


def test_admin_request_letter():
    s, _ = svc()
    cr = s.submit(draft("admin_request", {"topic": "리소스 위치 제한 조직 정책"}, "5-2"), P, demo=True)
    letter = cr["preview"]["admin_request"]
    assert cr["status"] == "admin_request" and "gcp.resourceLocations" in letter["constraint"] and P in letter["subject"]


@pytest.mark.parametrize("text, ct", [
    ("cafe-core 이미지 digest로 고정해 줘", "pin_image_digest"),
    ("minutes-agent 누구나 호출하게 열어 줘", "allow_public_invoker"),
    ("syncspace-360 allUsers 공개 해제해 줘", "restrict_cloudrun_exposure"),
    ("gemini-chat max-instances 5로 제한해 줘", "set_max_instances"),
    ("gemini-chat 평문 키를 시크릿으로 옮겨 줘", "migrate_env_to_secret"),
    ("demo-uploads 버킷 공개 막아 줘", "harden_bucket"),
    ("Data Access 감사 로그 켜 줘", "enable_data_access_logs"),
])
def test_intake_code_rules(text, ct):
    names = {"services": ["cafe-core", "minutes-agent", "syncspace-360", "gemini-chat"], "buckets": ["demo-uploads"],
             "rules": ["default-allow-ssh"]}
    assert _code_rules(text, names)["change_type"] == ct


def test_max_instances_number_is_parsed_and_validated():
    s, _ = svc()
    cr = s.submit({"change_type": None, "target": {}, "source": "user", "reason": "gemini-chat max-instances 5로 제한해 줘"},
                  P, demo=True)
    assert cr["preview"]["to"] == {"max_instances": 5}


# ------------------------------------------------------------------ LLM 은 판정·명령을 바꿀 수 없다
class ReviewLLM:
    model = "fake-gemini"

    def __init__(self, review=None, intake=None):
        self.review, self.intake = review, intake
        self.calls = []

    def complete(self, system, prompt, *, json_output=False, google_search=False):
        self.calls.append(prompt)
        data = self.review if "security_review" in system else self.intake
        return LLMReply(json.dumps(data, ensure_ascii=False))


def test_agent_cannot_lower_risk_of_degrading_change():
    llm = ReviewLLM(review={"explanation": "웹훅 때문에 괜찮아요", "risk": "낮음", "risk_reason": "내부 서비스라서",
                            "alternatives": [{"title": "Cloud Scheduler OIDC 토큰 사용", "why": "공개 없이 호출"}]})
    s, _ = svc(llm=llm)
    cr = s.submit({"change_type": None, "target": {}, "source": "user", "reason": "minutes-agent 누구나 호출하게 열어 줘"},
                  P, demo=True)
    assert cr["direction"] == "degrades" and cr["requirements"]["execution"] == "plan_only"
    assert cr["review"]["agent_risk"] == "낮음" and cr["review"]["code_risk"] == "높음"
    assert any(a["by"] == "agent" for a in cr["review"]["alternatives"])
    assert cr["review"]["explanation"] == "웹훅 때문에 괜찮아요"


def test_agent_risk_adjustment_is_bounded():
    assert adjust_risk("중간", "낮음", "improves") == "낮음"
    assert adjust_risk("높음", "낮음", "improves") == "중간"          # 한 단계까지만
    assert adjust_risk("높음", "낮음", "degrades") == "높음"          # 보안 저하는 '높음' 아래로 못 내림
    assert adjust_risk("낮음", "엄청 낮음", "improves") == "낮음"
    assert requirements("조직", "neutral")["execution"] == "admin_request"


def test_llm_intake_cannot_invent_types_or_resources():
    s, _ = svc(llm=ReviewLLM(intake={"change_type": "run_shell", "target": {}}))
    assert s.submit({"change_type": None, "target": {}, "source": "user", "reason": "알아서 고쳐 줘"}, P, demo=True)["status"] == "unsupported"
    s, _ = svc(llm=ReviewLLM(intake={"change_type": "pin_image_digest", "target": {"service": "ghost-svc"}}))
    cr = s.submit({"change_type": None, "target": {}, "source": "user", "reason": "그거 고쳐 줘"}, P, demo=True)
    assert cr["status"] == "unsupported" and "없습니다" in cr["note"]


# ------------------------------------------------------------------ 안전
def test_no_secret_values_in_change_requests():
    s, _ = svc()
    cr = s.submit(draft("migrate_env_to_secret", {"service": "gemini-chat"}, "3-5"), P, demo=True)
    assert cr["preview"]["to"]["env"] == {"GEMINI_API_KEY": "secret GEMINI_API_KEY:1 (버전 고정)"}
    done = approve(s, cr, reason="평문 키 제거")
    assert done["status"] == "dry_run_done"
    blob = json.dumps(done, ensure_ascii=False)
    assert "AQ.A" not in blob and "--data-file=-" in blob


def test_audit_hash_chain_detects_tampering(tmp_path):
    store = ChangeStore(tmp_path / "g.db")
    s, _ = svc(store=store)
    approve(s, s.submit(draft("enable_firewall_logging", {"rule": "default-allow-ssh"}, "1-5"), P, demo=True))
    assert store.verify_chain()["ok"]
    con = sqlite3.connect(tmp_path / "g.db")
    con.execute("UPDATE audit_log SET actor = 'mallory' WHERE seq = 3")
    con.commit()
    v = store.verify_chain()
    assert not v["ok"] and v["broken_at"] == 3


def test_approval_waits_across_restart(tmp_path):
    """승인 대기 중에 서버를 재시작해도 (새 서비스 객체 = 새 프로세스) 이어서 진행된다."""
    db = tmp_path / "g.db"
    runner = SharedRunner()
    s1, _ = svc(store=ChangeStore(db), runner=runner)
    cr = s1.submit(draft("enable_firewall_logging", {"rule": "default-allow-ssh"}, "1-5"), P, demo=True)
    s2 = PermissionChangeService(runner, demo_runner_for=runner, db_path=str(db))
    assert s2.get(cr["id"])["pending_step"] == 1
    assert approve(s2, cr)["status"] == "dry_run_done"


def test_graph_has_no_path_to_executor_without_approval():
    s, _ = svc()
    g = s.graph.get_graph()
    into_exec = {e.source for e in g.edges if e.target == "executor"}
    into_fresh = {e.source for e in g.edges if e.target == "freshness_check"}
    assert into_exec == {"freshness_check"} and into_fresh == {"approval_gate", "second_approval"}


# ------------------------------------------------------------------ 관리자 에이전트 연결
def test_supervisor_routes_fix_request_to_permission_change():
    runner = SharedRunner()
    changes, _ = svc(runner=runner)
    agents = AgentService(runner, qa=QAService(db_path=":memory:"), changes=changes, demo_runner_for=runner)
    first = agents.run("5대 위험 전체 점검해 줘", P, demo=True)
    out = agents.run("1-2 고쳐 줘", P, demo=True, thread_id=first["thread_id"])
    reqs = out["change_results"][-1]["requests"]
    assert len(reqs) == 1 and reqs[0]["status"] == "pending_approval" and reqs[0]["change_type"] == "enable_data_access_logs"
    assert changes.get(reqs[0]["id"])["recommended_by"] == "visibility_agent"
    # 항목을 말하지 않으면 우선순위 1위 항목 하나만
    out = agents.run("고쳐 줘", P, demo=True, thread_id=first["thread_id"])
    assert {r["from_item"] for r in out["change_results"][-1]["requests"]} == {first["report"]["priorities"][0]["item_id"]}


# ------------------------------------------------------------------ 웹 API
def client():
    runner = SharedRunner()
    changes, _ = svc(runner=runner)
    app = create_app("sample-project-01", runner=FakeGcloud(), qa=QAService(db_path=":memory:"), changes=changes)
    app.state.agents.demo_deps.runner_for = runner
    return TestClient(app), changes


def test_api_create_list_decide_with_csrf():
    c, changes = client()
    token = c.get("/api/csrf").json()["token"]
    h = {"X-CSRF-Token": token}
    assert c.post("/api/changes", json={"item_id": "1-5", "demo": True}).status_code == 403
    r = c.post("/api/changes", json={"item_id": "1-5", "demo": True}, headers=h).json()
    ids = [x["id"] for x in r["requests"]]
    assert ids and all(x["status"] == "pending_approval" for x in r["requests"])
    lst = c.get("/api/changes?group=pending").json()
    assert lst["counts"]["pending"] == len(ids)
    cr = c.get(f"/api/changes/{ids[0]}").json()
    body = {"decision": "approve", "by": "admin", "spec_hash": cr["spec_hash"], "impact_ack": True}
    assert c.post(f"/api/changes/{ids[0]}/decision", json=body).status_code == 403            # CSRF 없음
    assert c.post(f"/api/changes/{ids[0]}/decision", json=body | {"spec_hash": "sha256:x"}, headers=h).status_code == 409
    assert c.post(f"/api/changes/{ids[0]}/decision", json=body | {"by": "a@b.com"}, headers=h).status_code == 400
    ok = c.post(f"/api/changes/{ids[0]}/decision", json=body, headers=h)
    assert ok.status_code == 200 and ok.json()["status"] == "dry_run_done"
    ev = [json.loads(x[6:]) for x in c.get(f"/api/changes/{ids[0]}/events").text.split("\n") if x.startswith("data: ")]
    assert ev[-1] == {"action": "status", "status": "dry_run_done", "label": "명령만 생성 (실행 안 함)"}
    assert c.get("/api/audit").json()["verify"]["ok"]
    assert c.get("/api/changes/../../etc").status_code == 404


def test_api_ask_about_change_passes_context():
    c, changes = client()
    h = {"X-CSRF-Token": c.get("/api/csrf").json()["token"]}
    cr = changes.submit(draft("enable_data_access_logs", {}, "1-2"), P, demo=True)
    out = c.post("/api/qa/ask", json={"question": "이 변경을 하면 뭐가 달라져?", "change_id": cr["id"]}, headers=h).json()
    assert out["source"] == "kb" and out["citations"][0]["id"] == "check-1-2"
