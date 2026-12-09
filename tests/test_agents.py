"""관리자 + 위험 담당 에이전트 테스트 (기획안 16장 '관리자 배분'·'그래프 경로'·'툴 격리' 테스트).

데모 데이터(gcloud 없음)와 가짜 LLM 으로 실제 클라우드·Vertex AI 없이 검증한다.
"""
from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from guardian.agents.graph import SUB_AGENTS, GuardianDeps, build_guardian_graph
from guardian.agents.llm import LLMError, LLMReply
from guardian.agents.qa.service import QAService
from guardian.agents.service import AgentService
from guardian.agents.supervisor.aggregate import aggregate, score
from guardian.agents.supervisor.routing import code_interpret, interpret
from guardian.tools.base import AREA_AGENT, AREAS
from guardian.tools.demo import DemoRunner, _real_ids
from guardian.web.app import create_app

from test_web import FakeGcloud


class FakeLLM:
    """시스템 지시로 어떤 역할의 호출인지 구분해 정해진 답을 준다."""
    model = "fake-gemini"

    def __init__(self, risk=None, route=None, answer="쉬운 요약입니다."):
        self.risk, self.route, self.answer = risk, route, answer
        self.calls: list[dict] = []

    def complete(self, system, prompt, *, json_output=False, google_search=False):
        self.calls.append({"system": system, "prompt": prompt})
        if "담당 에이전트야" in system:
            v = self.risk(prompt) if callable(self.risk) else self.risk
        elif "요청을 분류해" in system:
            v = self.route
        elif "지식베이스(FAQ) 항목이" in system:
            v = {"answer_id": None, "reason": "x"}
        else:
            return LLMReply(self.answer)
        if isinstance(v, Exception):
            raise v
        return LLMReply(json.dumps(v, ensure_ascii=False) if v is not None else "아님")


class CountingRunner:
    def __init__(self):
        self.calls = []

    def __call__(self, project):
        r = DemoRunner()
        self.calls.append(r)
        return r

    @property
    def commands(self):
        return [c for r in self.calls for c in r.calls]


def service(llm=None, runner=None):
    runner = runner or CountingRunner()
    svc = AgentService(runner, llm=llm, qa=QAService(db_path=":memory:", llm=None), demo_runner_for=runner)
    return svc, runner


def run(svc, request, **kw):
    kw.setdefault("project", "demo-project")
    return svc.run(request, kw.pop("project"), **kw)


# ------------------------------------------------------------------ 요청 해석 (코드 규칙)
@pytest.mark.parametrize("text, mode, areas, items", [
    ("5대 위험 전체 점검해 줘", "review", list(AREAS), []),
    ("전체 점검해줘", "review", list(AREAS), []),
    ("액세스 쪽만 봐 줘", "review", ["access"], []),
    ("로그 설정 괜찮아?", "review", ["visibility"], []),
    ("3-4 항목 점검해 줘", "review", [], ["3-4"]),
    ("TLS가 뭐야?", "explain", [], []),
    ("IAM-02가 왜 위험해?", "explain", ["access"], []),
    ("1-2 고쳐 줘", "remediate", ["visibility"] if False else None, ["1-2"]),
    ("개선 요청 만들어 줘", "remediate", None, []),
    ("cafe-core 이미지 digest로 고정해 줘", "change", None, []),
    ("minutes-agent 누구나 호출하게 열어 줘", "change", None, []),
    ("안녕", "other", [], []),
])
def test_code_interpret(text, mode, areas, items):
    out = code_interpret(text)
    assert out["mode"] == mode and out["items"] == items
    if areas is not None:
        assert out["areas"] == areas


def test_llm_cannot_open_the_change_path():
    llm = FakeLLM(route={"mode": "change", "areas": ["access"], "items": []})
    assert interpret("TLS가 뭐야?", llm)["mode"] == "explain"          # LLM 의 'change' 는 무시
    llm = FakeLLM(route={"mode": "review", "areas": ["access", "hacking"], "items": ["9-9"]})
    out = interpret("권한 쪽 어떤지 궁금해", llm)
    assert out["mode"] == "review" and out["areas"] == ["access"] and out["items"] == []
    # 개선 의사가 있으면 LLM 을 부르지 않고 코드 규칙대로
    llm = FakeLLM(route=AssertionError("부르면 안 됨"))
    assert interpret("1-2 고쳐 줘", llm)["mode"] == "remediate"


# ------------------------------------------------------------------ 전체 점검 (데모)
@pytest.fixture(scope="module")
def full():
    svc, runner = service()
    return svc, runner, run(svc, "5대 위험 전체 점검해 줘", demo=True)


def test_full_review_dispatches_five_agents_in_parallel(full):
    _, _, out = full
    assert out["mode"] == "review" and out["turns"] == 2          # 관리자: 해석·배분 1번 + 통합·답변 1번
    rep = out["report"]
    assert set(rep["by_area"]) == set(AREAS)
    assert sum(sum(a["counts"].values()) for a in rep["by_area"].values()) == 31
    started = [e["node"] for e in out["progress"] if not e.get("done") and e["node"].endswith("_agent")]
    finished = [e["node"] for e in out["progress"] if e.get("done")]
    assert set(started) == set(finished) == set(AREA_AGENT.values())
    nodes = [e["node"] for e in out["progress"]]
    collapsed = [n for i, n in enumerate(nodes) if i == 0 or n != nodes[i - 1]]      # 수집 진행 이벤트는 여러 번
    assert collapsed[:3] == ["supervisor", "collect_inventory", "supervisor"]
    assert any(e.get("progress") == 1.0 for e in out["progress"] if e["node"] == "collect_inventory")


def test_report_priorities_correlations_and_drafts(full):
    _, _, out = full
    rep = out["report"]
    prios = [p["priority"] for p in rep["priorities"]]
    assert prios == sorted(prios) and prios[0] == "P0"
    assert {"1-2", "3-2"} in [set(c["items"]) for c in rep["correlations"]]
    kinds = {d["change_type"] for d in rep["recommendations"]}
    assert {"enable_data_access_logs", "replace_service_account", "migrate_env_to_secret"} <= kinds
    assert not any(k.startswith("update_") for k in kinds)
    svc_drafts = [d for d in rep["recommendations"] if d["change_type"] == "replace_service_account"]
    assert [d["target"] for d in svc_drafts] == [{"service": "gemini-chat"}]
    assert 0 <= rep["score"] < 50
    assert "가장 먼저 볼 것" in out["answer"]


def test_risk_graph_tree(full):
    _, _, out = full
    tree = out["graph_risk"]
    assert tree["kind"] == "root" and [c["id"] for c in tree["children"]] == [f"ra-{a}" for a in AREAS]
    items = [i for c in tree["children"] for i in c["children"]]
    assert len(items) == 31 and all(i["id"] == f"ri-{i['rule_id']}" for i in items)
    i35 = next(i for i in items if i["rule_id"] == "3-5")
    assert i35["failed"] == 1 and i35["children"][0]["label"] == "gemini-chat"
    assert next(i for i in items if i["rule_id"] == "3-1")["manual"]


def test_no_secret_values_or_real_ids_leave_the_agents(full):
    _, _, out = full
    dumped = json.dumps(out, ensure_ascii=False)
    real_ids, real_nums = _real_ids()
    assert real_ids and real_nums                     # 픽스처에 실제 식별자가 있다는 전제 확인
    assert not any(x in dumped for x in real_ids | real_nums)
    assert "AQ.A" not in dumped                       # gemini-chat '교체 전' 평문 키 값


def test_only_read_only_commands(full):
    _, runner, _ = full
    assert runner.commands and all(c[0] not in ("deploy",) and "update" not in c and "create" not in c
                                   for c in runner.commands)


# ------------------------------------------------------------------ 서비스 하나만 점검
def test_service_scoped_review_checks_only_that_service():
    from guardian.tools.registry import TOOLS, service_scoped
    svc, runner = service()
    out = run(svc, "gemini-chat 5대 위험 점검해 줘", service="gemini-chat")
    rep = out["report"]
    n_service_items = sum(service_scoped(t) for t in TOOLS.values())
    assert 0 < n_service_items < 31
    assert sum(sum(a["counts"].values()) for a in rep["by_area"].values()) == n_service_items
    assert rep["service"] == "gemini-chat" and out["service"] == "gemini-chat"
    assert "gemini-chat" in out["graph_risk"]["label"]
    iam = [c for c in runner.commands if c[:3] == ["run", "services", "get-iam-policy"]]
    assert len(iam) == 1 and "gemini-chat" in iam[0]                  # 다른 서비스의 IAM 은 읽지 않음
    run_items = [c for r in svc._memory(out["thread_id"])["reviews"].values() for c in r["checks"]]
    others = {"cafe-core", "minutes-agent", "syncspace-360"}
    assert not any(o in res for c in run_items for res in c["resources"] for o in others)
    # 같은 대화의 후속 요청은 같은 서비스 범위로
    follow = run(svc, "3-5 고쳐 줘", thread_id=out["thread_id"])
    assert all(d.get("target", {}).get("service") in (None, "gemini-chat") for d in follow["change_results"][0]["drafts"])


def test_service_scoped_review_unknown_service_stops_early():
    svc, _ = service()
    out = run(svc, "5대 위험 점검해 줘", service="no-such-svc")
    assert out["report"] is None and "찾지 못했어요" in out["answer"]


# ------------------------------------------------------------------ 부분 점검·설명·변경 요청
def test_area_only_review_collects_and_dispatches_only_that_area():
    svc, runner = service()
    out = run(svc, "액세스 쪽만 봐 줘", demo=True)
    assert list(out["report"]["by_area"]) == ["access"]
    agents = {e["node"] for e in out["progress"] if e["node"].endswith("_agent")}
    assert agents == {"access_agent"}
    assert not any(c[0] in ("compute", "storage", "eventarc", "builds") for c in runner.commands)


def test_explain_goes_to_qa_agent_without_touching_the_cloud():
    svc, runner = service()
    out = run(svc, "TLS가 뭐야?", demo=True)
    assert out["mode"] == "explain" and out["qa"]["source"] == "kb" and out["qa"]["citations"][0]["id"] == "study-tls"
    assert out["answer"] == out["qa"]["answer"] and runner.calls == []
    assert [e["node"] for e in out["progress"]] == ["supervisor", "qa_agent"]


def test_question_about_checklist_item_uses_review_context():
    svc, _ = service()
    first = run(svc, "5대 위험 전체 점검해 줘", demo=True)
    out = run(svc, "1-2는 왜 필요해?", demo=True, thread_id=first["thread_id"])
    assert out["qa"]["source"] == "kb" and out["qa"]["citations"][0]["id"] == "check-1-2"


def test_remediate_uses_previous_review_and_changes_nothing():
    svc, runner = service()
    first = run(svc, "5대 위험 전체 점검해 줘", demo=True)
    n_calls = len(runner.calls)
    out = run(svc, "1-2 고쳐 줘", demo=True, thread_id=first["thread_id"])
    drafts = out["change_results"][-1]["drafts"]
    assert [d["change_type"] for d in drafts] == ["enable_data_access_logs"] and drafts[0]["from_item"] == "1-2"
    assert len(runner.calls) == n_calls                          # 다시 조회하지 않음
    assert "아무것도 바꾸지 않았어요" in out["answer"]


def test_remediate_without_previous_review_reviews_that_item_first():
    svc, runner = service()
    out = run(svc, "3-3 고쳐 줘", demo=True)
    assert list(out["report"]["by_area"]) == ["access"]
    assert [d["target"] for d in out["change_results"][-1]["drafts"]] == [{"service": "gemini-chat"}]


def test_direct_change_skips_review():
    svc, runner = service()
    out = run(svc, "cafe-core 이미지 digest로 고정해 줘", demo=True)
    assert out["mode"] == "change" and runner.calls == []
    assert out["change_results"][-1]["drafts"][0]["source"] == "user"


def test_greeting_gets_help():
    svc, _ = service()
    out = run(svc, "안녕", demo=True)
    assert out["mode"] == "other" and "5대 위험" in out["answer"]


def test_turn_limit_stops_the_loop():
    deps = GuardianDeps(runner_for=lambda p: DemoRunner(), max_turns=1)
    g = build_guardian_graph(deps)
    out = g.invoke({"request": "5대 위험 전체 점검해 줘", "project": "demo-project", "turns": 0, "phase": "start"},
                   {"recursion_limit": 40})
    assert out["phase"] == "done" and out["turns"] == 2 and "멈췄어요" in out["answer"]


def test_not_logged_in_stops_early():
    def broken(project):
        def run_(args):
            raise RuntimeError("Reauthentication failed.")
        return run_
    svc = AgentService(broken, qa=None)
    out = svc.run("5대 위험 전체 점검해 줘", "some-project")
    assert out["report"] is None and "gcloud auth login" in out["answer"]


# ------------------------------------------------------------------ LLM 해석은 사실을 바꿀 수 없다
def test_risk_agent_llm_can_adjust_priority_but_not_status():
    def risk(prompt):
        return {"summary": "버킷은 Cloud Build 기본 버킷이라 영향이 작아요.", "risk": "medium",
                "item_notes": {"2-2": {"priority": "P2", "reason": "Cloud Build 기본 버킷"},
                               "2-6": {"priority": "P0", "reason": "위반 아닌 항목은 조정 불가"},
                               "2-7": {"priority": "P9", "reason": "잘못된 값"}},
                "priority_notes": ["2-4 는 공개 웹 선언 확인 필요"]}
    llm = FakeLLM(risk=risk)
    svc, _ = service(llm=llm)
    out = run(svc, "구성 쪽만 봐 줘", demo=True)
    area = out["report"]["by_area"]["misconfig"]
    assert area["risk"] == "medium" and area["interpreted_by"] == "fake-gemini"
    p22 = next(p for p in out["report"]["priorities"] if p["item_id"] == "2-2")
    # P2 를 원했어도 기본값(P0)에서 한 단계까지만 (ADR-0012)
    assert (p22["base_priority"], p22["priority"], p22["adjust_reason"]) == ("P0", "P1", "Cloud Build 기본 버킷")
    reviewed = out["graph_risk"]["children"][0]["children"]
    assert next(i for i in reviewed if i["rule_id"] == "2-2")["failed"] == 1        # 판정은 그대로
    assert not any(p["item_id"] == "2-6" for p in out["report"]["priorities"])      # VM 없음(해당 없음)
    p27 = next(p for p in out["report"]["priorities"] if p["item_id"] == "2-7")
    assert p27["priority"] == p27["base_priority"] and not p27["adjust_reason"]      # 'P9' 같은 잘못된 값은 무시
    prompt = next(c["prompt"] for c in llm.calls if "담당 에이전트야" in c["system"])
    assert "AQ.A" not in prompt and "코드 툴이 확인한 사실" in prompt


def test_risk_agent_falls_back_to_code_when_llm_fails():
    svc, _ = service(llm=FakeLLM(risk=LLMError("503")))
    out = run(svc, "액세스 쪽만 봐 줘", demo=True)
    assert out["report"]["by_area"]["access"]["interpreted_by"] == "code"
    assert out["answer"] == "쉬운 요약입니다."                    # 관리자 최종 답변은 LLM


# ------------------------------------------------------------------ 그래프 구조 (경로 고정 · 하위끼리 호출 없음)
def test_graph_edges_only_go_through_supervisor():
    g = build_guardian_graph(GuardianDeps(runner_for=lambda p: DemoRunner())).get_graph()
    edges = {(e.source, e.target) for e in g.edges}
    for sub in SUB_AGENTS:
        assert {t for s, t in edges if s == sub} == {"supervisor"}             # 끝나면 항상 관리자에게
        assert not any(s in SUB_AGENTS and t in SUB_AGENTS for s, t in edges)  # 하위 → 하위 없음
    assert ("__start__", "supervisor") in edges
    assert not any("executor" in n or n.startswith("update_") for n in g.nodes)


# ------------------------------------------------------------------ 통합 규칙
def test_score_is_priority_weighted():
    checks = [{"item_id": "1-2", "status": "pass"}, {"item_id": "4-6", "status": "fail"},   # P0 통과, P2 위반
              {"item_id": "3-1", "status": "manual"}]
    assert score(checks) == 75.0
    assert score([{"item_id": "3-1", "status": "manual"}]) is None


def test_aggregate_dedupes_recommendations():
    d = {"change_type": "pin_image_digest", "target": {"service": "a"}, "from_item": "2-7"}
    r = {"agent": "misconfig_agent", "risk": "low", "summary": "", "checks": [], "recommendations": [d, dict(d)]}
    assert len(aggregate({"misconfig": r})["recommendations"]) == 1


# ------------------------------------------------------------------ 웹 API (SSE)
def sse(resp) -> list[dict]:
    return [json.loads(line[6:]) for line in resp.text.split("\n") if line.startswith("data: ")]


def test_api_agent_run_streams_progress_then_result():
    c = TestClient(create_app("sample-project-01", runner=FakeGcloud(), qa=QAService(db_path=":memory:")))
    h = {"X-CSRF-Token": c.get("/api/csrf").json()["token"]}
    r = c.post("/api/agent/run", json={"request": "5대 위험 전체 점검해 줘", "demo": True}, headers=h)
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/event-stream")
    events = sse(r)
    assert events[0]["type"] == "progress" and events[-1]["type"] == "result"
    res = events[-1]
    assert res["demo"] and len(res["graph_risk"]["children"]) == 5
    r2 = c.post("/api/agent/run", json={"request": "1-2 고쳐 줘", "demo": True, "thread_id": res["thread_id"]}, headers=h)
    assert sse(r2)[-1]["change_results"][-1]["drafts"][0]["change_type"] == "enable_data_access_logs"


def test_api_agent_run_rejects_unknown_project_and_bad_thread():
    c = TestClient(create_app("sample-project-01", runner=FakeGcloud(), qa=QAService(db_path=":memory:")))
    h = {"X-CSRF-Token": c.get("/api/csrf").json()["token"]}
    assert c.post("/api/agent/run", json={"request": "점검", "project": "evil-project-9"}, headers=h).status_code == 400
    r = c.post("/api/agent/run", json={"request": "안녕", "demo": True, "thread_id": "../../etc"}, headers=h)
    assert sse(r)[-1]["thread_id"] != "../../etc"
