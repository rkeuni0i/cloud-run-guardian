"""LLM(Gemini) 대화 계층 테스트 — 실제 Vertex AI 대신 정해진 응답을 돌려주는 가짜 LLM 을 쓴다."""
from __future__ import annotations

import json

from fastapi.testclient import TestClient

from guardian.web.app import create_app
from guardian.web.llm import LLMError

from test_web import FakeGcloud


class FakeLLM:
    model = "fake-gemini"

    def __init__(self, script):
        self.script = list(script)   # 각 호출에 돌려줄 content (parts 목록)
        self.calls = []

    def generate(self, system, contents, tools):
        self.calls.append(json.loads(json.dumps(contents)))
        if not self.script:
            return {"role": "model", "parts": [{"text": "끝"}]}
        item = self.script.pop(0)
        if isinstance(item, Exception):
            raise item
        return {"role": "model", "parts": item}


def call(name, **args):
    return [{"functionCall": {"name": name, "args": args}}]


def setup(script):
    fake_llm, fake_gcloud = FakeLLM(script), FakeGcloud()
    c = TestClient(create_app("sample-project-01", runner=fake_gcloud, llm=fake_llm))
    demo = c.post("/api/analyze/demo", json={"analysis_id": "", "public": []}).json()
    return c, fake_llm, demo


def chat(c, message, demo=None, **extra):
    body = {"message": message, "project": "sample-project-01", "analysis_id": demo and demo["analysis_id"], **extra}
    r = c.post("/api/chat", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def test_info_reports_llm():
    c, _, _ = setup([])
    assert c.get("/api/info").json()["llm"] == {"enabled": True, "model": "fake-gemini"}


def test_set_public_tool_regrades_with_rule_engine():
    c, llm, demo = setup([
        call("set_public", service="syncspace-360", is_public=True),
        [{"text": "syncspace-360을 공개 서비스로 지정했어요."}],
    ])
    out = chat(c, "그거 다 보라고 연 거야", demo, focus={"analysis_id": demo["analysis_id"], "rule_id": "IAM-01", "service": "syncspace-360"})
    assert out["engine"] == "llm"
    types = [m["type"] for m in out["messages"]]
    assert types[0] == "text" and {"type": "set_public", "service": "syncspace-360", "value": True} in out["messages"]
    # 도구 결과(functionResponse)는 규칙 엔진의 재판정 결과: IAM-01 통과
    resp = llm.calls[1][-1]["parts"][0]["functionResponse"]["response"]["result"]
    iam01 = next(x for x in resp["after"]["results"] if x["rule_id"] == "IAM-01")
    assert iam01["result"] == "통과"
    # 화면 상태(선택 항목)가 LLM 에 전달됨
    assert "서비스 syncspace-360" in llm.calls[0][-1]["parts"][0]["text"]


def test_commands_come_from_rule_engine_not_llm():
    c, llm, demo = setup([
        call("explain_finding", rule_id="DATA-01", service="gemini-chat"),
        [{"text": "평문 키를 시크릿으로 옮기세요. 아래 명령을 참고하세요."}],
    ])
    out = chat(c, "gemini-chat 키 문제 어떻게 고쳐?", demo)
    cmds = next(m for m in out["messages"] if m["type"] == "commands")["items"]
    assert any("--set-secrets=GEMINI_API_KEY=GEMINI_API_KEY:1" in x for x in cmds)


def test_no_secret_values_reach_llm():
    c, llm, demo = setup([
        call("get_service", service="gemini-chat"),
        call("explain_finding", rule_id="DATA-01", service="gemini-chat"),
        [{"text": "ok"}],
    ])
    chat(c, "gemini-chat 상태 알려줘", demo)
    assert "AQ.A" not in json.dumps(llm.calls)


def test_analyze_project_tool_updates_graph():
    c, llm, _ = setup([call("analyze_project"), [{"text": "분석했어요."}]])
    out = chat(c, "내 프로젝트 최신 상태로 분석해줘")
    block = next(m for m in out["messages"] if m["type"] == "analysis")
    assert block["payload"]["source"]["type"] == "project"
    assert {s["name"] for s in block["payload"]["services"]} == {"cafe-core", "gemini-chat"}


def test_unknown_project_via_llm_is_rejected():
    c, llm, _ = setup([call("analyze_project", project="evil-project-1"), [{"text": "그 프로젝트는 접근할 수 없어요."}]])
    out = chat(c, "evil-project-1 분석해줘")
    resp = llm.calls[1][-1]["parts"][0]["functionResponse"]["response"]["result"]
    assert "error" in resp and not any(m["type"] == "analysis" for m in out["messages"])


def test_llm_failure_falls_back_to_rules():
    c, _, demo = setup([LLMError("Vertex AI 오류 503")])
    out = chat(c, "IAM-02가 뭐야?", demo)
    assert out["engine"] == "rules"
    assert out["messages"][0]["type"] == "error" and "규칙 기반" in out["messages"][0]["text"]
    assert any(m["type"] == "rule" for m in out["messages"])
