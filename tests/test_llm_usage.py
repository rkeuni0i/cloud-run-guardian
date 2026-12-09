"""LLM 호출 기록(llm_usage): 용도·토큰·응답 시간·추정 비용 — 실제 Vertex 호출 없음."""
from __future__ import annotations

import sqlite3
import time
from datetime import date

import pytest
from fastapi.testclient import TestClient

from guardian import llm_usage
from guardian.__main__ import main
from guardian.agents.llm import GeminiText, complete_as
from guardian.tools.demo import DEMO_PROJECT
from guardian.web import llm as web_llm
from guardian.web.app import create_app
from guardian.web.llm import LLMError, VertexGemini

from test_llm_config import OK, _fake_post

SECRET_PROMPT = "사용자가 붙여 넣은 비밀 sk-test-123"


@pytest.fixture
def usage(monkeypatch):
    log = llm_usage.UsageLog()
    monkeypatch.setattr(llm_usage, "USAGE", log)
    return log


def _gemini(location="global"):
    return VertexGemini("sample-project-01", model="gemini-3.8-flash", location=location, token_provider=lambda: "t")


def test_each_call_is_recorded_with_purpose_tokens_and_search(monkeypatch, usage):
    _fake_post(monkeypatch, 200, OK)
    llm = GeminiText(_gemini())
    complete_as("qa.web_search", llm, "시스템", SECRET_PROMPT, google_search=True)
    llm.complete("시스템", "용도 없이")
    a, b = usage.calls()
    assert (a.purpose, a.ok, a.search) == ("qa.web_search", True, True)
    assert (a.input_tokens, a.output_tokens, a.thinking_tokens) == (12, 1, 30)
    assert a.ms >= 0 and a.model == "gemini-3.8-flash"
    assert (b.purpose, b.search) == ("other", False)              # 용도를 안 붙이면 '기타'


def test_failures_are_recorded_with_kind(monkeypatch, usage):
    _fake_post(monkeypatch, 429, {"error": "quota"})
    with pytest.raises(LLMError), llm_usage.purpose("risk.access"):
        _gemini().post_raw({"contents": []})

    def boom(*a, **k):
        raise web_llm.httpx.ConnectError("down")
    monkeypatch.setattr(web_llm.httpx, "post", boom)
    with pytest.raises(LLMError):
        _gemini().post_raw({"contents": []})
    errs = [(c.purpose, c.ok, c.error) for c in usage.calls()]
    assert errs == [("risk.access", False, "http_429"), ("other", False, "connect")]
    s = usage.summary()["total"]
    assert s["calls"] == 2 and s["errors"] == 2 and s["input_tokens"] == 0


def test_cost_uses_dated_prices_region_and_override(monkeypatch):
    monkeypatch.delenv("GUARDIAN_LLM_PRICES", raising=False)
    m = "gemini-3.8-flash"
    # 2026년 출시 할인가 0.75 / 3.75, 2027-01-01 부터 1.50 / 7.50 (USD / 100만 토큰)
    assert llm_usage.estimate_cost(m, "global", 1_000_000, 1_000_000, date(2026, 12, 31)) == pytest.approx(4.50)
    assert llm_usage.estimate_cost(m, "global", 1_000_000, 1_000_000, date(2027, 1, 1)) == pytest.approx(9.00)
    assert llm_usage.estimate_cost(m, "us-central1", 1_000_000, 0, date(2026, 12, 9)) == pytest.approx(0.825)
    assert llm_usage.estimate_cost("unknown-model", "global", 10, 10) is None
    monkeypatch.setenv("GUARDIAN_LLM_PRICES", '{"unknown-model": [1, 2]}')
    assert llm_usage.estimate_cost("unknown-model", "global", 1_000_000, 1_000_000) == pytest.approx(3.0)


def test_summary_groups_by_purpose_with_percentiles():
    now = time.time()
    calls = [llm_usage.Call(now, "qa.relevance", "gemini-3.8-flash", "global", True, ms, 100, 10, 50)
             for ms in (100, 200, 300, 400, 1000)]
    calls.append(llm_usage.Call(now, "chat.agent", "mystery", "global", True, 50, 10, 10))
    s = llm_usage.summarize(calls)
    r = s["by_purpose"]["qa.relevance"]
    assert (r["calls"], r["ms_p50"], r["ms_p95"]) == (5, 300, 1000)
    assert r["input_tokens"] == 500 and r["cost_usd"] > 0 and r["unpriced"] == 0
    assert list(s["by_purpose"])[0] == "qa.relevance"                         # 많이 부른 용도부터
    assert s["total"]["calls"] == 6 and s["total"]["unpriced"] == 1             # 단가 모르는 모델은 비용에서 빼고 표시


def test_db_keeps_numbers_only_and_prunes_old_rows(tmp_path, monkeypatch, usage):
    db = str(tmp_path / "g.db")
    old = time.time() - (llm_usage.RETENTION_DAYS + 1) * 86400
    usage.attach_db(db)
    usage.record(llm_usage.Call(old, "qa.compose", "gemini-3.8-flash", "global", True, 10, 1, 1))
    _fake_post(monkeypatch, 200, OK)
    complete_as("qa.compose", GeminiText(_gemini()), "시스템", SECRET_PROMPT)
    with sqlite3.connect(db) as conn:
        cols = [r[1] for r in conn.execute("PRAGMA table_info(llm_calls)")]
        dump = repr(conn.execute("SELECT * FROM llm_calls").fetchall())
    assert "prompt" not in " ".join(cols) and "user" not in " ".join(cols)   # 내용·사용자 칸이 없다
    assert "sk-test" not in dump and "비밀" not in dump
    fresh = llm_usage.UsageLog()
    fresh.attach_db(db)                                                      # 다시 열 때 90일 지난 기록은 지운다
    assert [c.purpose for c in fresh.calls()] == ["qa.compose"] and fresh.calls()[0].ts > old


def test_cli_prints_summary(tmp_path, capsys):
    db = str(tmp_path / "g.db")
    log = llm_usage.UsageLog()
    log.attach_db(db)
    log.record(llm_usage.Call(time.time(), "supervisor.report", "gemini-3.8-flash", "global", True, 1200, 2000, 300, 700))
    assert main(["llm-usage", "--db", db]) == 0
    out = capsys.readouterr().out
    assert "호출 1회" in out and "supervisor.report" in out and "Vertex AI 가격표" in out
    assert main(["llm-usage", "--db", str(tmp_path / "없음.db")]) == 2


def test_admin_api_local_admin_and_closed_in_demo(usage):
    c = TestClient(create_app(DEMO_PROJECT, kb_admin=True))              # 앱이 시작하며 DB 를 붙인 뒤의 호출
    usage.record(llm_usage.Call(time.time(), "chat.agent", "gemini-3.8-flash", "global", True, 900, 3000, 200, 400))
    r = c.get("/api/admin/llm-usage?days=7").json()
    assert r["days"] == 7 and r["total"]["calls"] >= 1 and "chat.agent" in r["by_purpose"] and r["pricing"]
    assert TestClient(create_app(DEMO_PROJECT, kb_admin=False)).get("/api/admin/llm-usage").status_code == 403
    assert TestClient(create_app(DEMO_PROJECT, demo_only=True)).get("/api/admin/llm-usage").status_code == 404
