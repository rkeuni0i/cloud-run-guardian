"""Vertex AI LLM 설정 기본값 · 응답 처리 · llm-check 명령 (실제 호출 없음)."""
from __future__ import annotations

import json

import httpx
import pytest

from guardian.__main__ import main
from guardian.agents.llm import GeminiText
from guardian.web import llm as web_llm
from guardian.web.llm import LLMError, VertexGemini, llm_defaults, ping


def _token():
    return "test-token"


class _Resp:
    def __init__(self, status: int, data: dict):
        self.status_code, self._data = status, data
        self.text = json.dumps(data)

    def json(self):
        return self._data


def _fake_post(monkeypatch, status: int, data: dict, seen: list | None = None):
    def post(url, json=None, timeout=None, headers=None):  # noqa: A002 — httpx 와 같은 이름
        if seen is not None:
            seen.append({"url": url, "body": json})
        return _Resp(status, data)
    monkeypatch.setattr(web_llm.httpx, "post", post)


OK = {"candidates": [{"content": {"parts": [{"text": "생각 중", "thought": True}, {"text": "OK"}]},
                      "finishReason": "STOP"}],
      "usageMetadata": {"promptTokenCount": 12, "candidatesTokenCount": 1, "thoughtsTokenCount": 30,
                        "totalTokenCount": 43},
      "modelVersion": "gemini-3.8-flash-001"}


def test_defaults_are_gemini_38_flash_global(monkeypatch):
    monkeypatch.delenv("GUARDIAN_LLM_MODEL", raising=False)
    monkeypatch.delenv("GUARDIAN_LLM_LOCATION", raising=False)
    assert llm_defaults() == ("gemini-3.8-flash", "global")
    g = VertexGemini("p1", token_provider=_token)
    assert g.model == "gemini-3.8-flash" and g.location == "global"
    assert g.url == ("https://aiplatform.googleapis.com/v1/projects/p1/locations/global"
                     "/publishers/google/models/gemini-3.8-flash:generateContent")


def test_env_overrides_defaults(monkeypatch):
    monkeypatch.setenv("GUARDIAN_LLM_MODEL", "gemini-4-neon")
    monkeypatch.setenv("GUARDIAN_LLM_LOCATION", "us")
    g = VertexGemini("p1", token_provider=_token)
    assert (g.model, g.location) == ("gemini-4-neon", "us")
    assert g.url.startswith("https://us-aiplatform.googleapis.com/v1/projects/p1/locations/us/")
    # 명령줄 값이 환경변수보다 우선
    assert VertexGemini("p1", model="gemini-3.8-flash", token_provider=_token).model == "gemini-3.8-flash"


def test_gemini_text_skips_thoughts_and_uses_big_output_limit(monkeypatch):
    seen: list = []
    _fake_post(monkeypatch, 200, OK, seen)
    reply = GeminiText(VertexGemini("p1", token_provider=_token)).complete("sys", "질문")
    assert reply.text == "OK"
    assert seen[0]["body"]["generationConfig"]["maxOutputTokens"] == web_llm.MAX_OUTPUT_TOKENS >= 8192


def test_empty_answer_from_thinking_budget_is_an_error(monkeypatch):
    _fake_post(monkeypatch, 200, {"candidates": [{"content": {"parts": [{"text": "…", "thought": True}]},
                                                  "finishReason": "MAX_TOKENS"}]})
    with pytest.raises(LLMError, match="MAX_TOKENS"):
        GeminiText(VertexGemini("p1", token_provider=_token)).complete("sys", "질문")


def test_function_call_only_answer_is_fine(monkeypatch):
    _fake_post(monkeypatch, 200, {"candidates": [{"content": {"parts": [
        {"functionCall": {"name": "get_overview", "args": {}}}]}, "finishReason": "STOP"}]})
    content = VertexGemini("p1", token_provider=_token).generate("sys", [], [])
    assert content["parts"][0]["functionCall"]["name"] == "get_overview"


@pytest.mark.parametrize("status, hint", [(403, "aiplatform.googleapis.com"), (404, "--llm-model")])
def test_http_errors_come_with_a_hint(monkeypatch, status, hint):
    _fake_post(monkeypatch, status, {"error": {"message": "nope"}})
    with pytest.raises(LLMError) as e:
        VertexGemini("p1", token_provider=_token).post({})
    assert str(status) in str(e.value) and hint in str(e.value)


def test_ping_reports_model_and_tokens(monkeypatch):
    _fake_post(monkeypatch, 200, OK)
    r = ping(VertexGemini("p1", token_provider=_token))
    assert r["reply"] == "OK" and r["model_version"] == "gemini-3.8-flash-001"
    assert r["tokens"] == {"input": 12, "output": 1, "thinking": 30, "total": 43}


def test_llm_check_command(monkeypatch, capsys):
    _fake_post(monkeypatch, 200, OK)
    monkeypatch.setattr(web_llm, "gcloud_token_provider", lambda: _token)
    monkeypatch.delenv("GUARDIAN_LLM_MODEL", raising=False)
    assert main(["llm-check", "--project", "p1", "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["ok"] and out["model"] == "gemini-3.8-flash" and out["project"] == "p1"

    _fake_post(monkeypatch, 403, {"error": "denied"})
    assert main(["llm-check", "--project", "p1"]) == 1
    assert "연결 실패" in capsys.readouterr().out

    monkeypatch.delenv("GUARDIAN_LLM_PROJECT", raising=False)
    assert main(["llm-check"]) == 2   # 프로젝트 없음


def test_gcloud_token_provider_uses_timeout_and_devnull(monkeypatch):
    import subprocess

    calls: list[dict] = []

    class R:
        returncode, stdout, stderr = 0, "tok-123\n", ""

    def fake_run(cmd, **kw):
        calls.append({"cmd": cmd, "kw": kw})
        return R()

    monkeypatch.setattr(web_llm.subprocess, "run", fake_run)
    get = web_llm.gcloud_token_provider()
    assert get() == "tok-123"
    assert calls[0]["kw"].get("stdin") is subprocess.DEVNULL
    assert calls[0]["kw"].get("timeout") == 60

    def timeout_run(cmd, **kw):
        raise subprocess.TimeoutExpired(cmd, 60)

    monkeypatch.setattr(web_llm.subprocess, "run", timeout_run)
    get2 = web_llm.gcloud_token_provider()
    with pytest.raises(LLMError):
        get2()


def test_vertex_retries_once_with_fresh_token_on_401(monkeypatch):
    calls = {"tok": 0, "post": 0}

    def tok():
        calls["tok"] += 1
        return f"t{calls['tok']}"
    tok.invalidate = lambda: None

    class Resp:
        def __init__(self, code):
            self.status_code, self.text = code, "{}"

        def json(self):
            return {"ok": True}

    def fake_post(url, json=None, timeout=None, headers=None):
        calls["post"] += 1
        return Resp(401 if headers["Authorization"] == "Bearer t1" else 200)

    monkeypatch.setattr(web_llm.httpx, "post", fake_post)
    assert VertexGemini("p1", token_provider=tok).post_raw({}) == {"ok": True}
    assert calls == {"tok": 2, "post": 2}


def test_llm_reason_hides_raw_error_json():
    from guardian.web.app import _llm_reason
    e = LLMError('Vertex AI 오류 401: {\n "error": {"code": 401, "message": "Request had invalid authentication"}}')
    assert _llm_reason(e) == "AI 접속 인증이 만료됐어요. 잠시 후 다시 물어봐 주세요"


# ------------------------------------------------------------------ Cloud Run 안 (비공개판 B2): 메타데이터 서버 토큰
class _MetaResp:
    def __init__(self, data, status=200):
        self.data, self.status_code = data, status

    def raise_for_status(self):
        if self.status_code >= 400:
            raise httpx.HTTPStatusError("err", request=httpx.Request("GET", "http://x"), response=httpx.Response(self.status_code))

    def json(self):
        return self.data


def test_metadata_token_is_cached_and_refreshed_after_invalidate():
    from guardian.web.llm import METADATA_TOKEN_URL, metadata_token_provider
    calls = []

    def get(url, headers, timeout):
        calls.append((url, headers))
        return _MetaResp({"access_token": f"tok-{len(calls)}", "expires_in": 3599})

    tok = metadata_token_provider(get)
    assert tok() == "tok-1" and tok() == "tok-1"           # 만료 전에는 다시 받지 않음
    assert calls == [(METADATA_TOKEN_URL, {"Metadata-Flavor": "Google"})]
    tok.invalidate()                                       # 401 → 새로 받기
    assert tok() == "tok-2"


def test_metadata_token_failure_is_llm_error():
    from guardian.web.llm import LLMError, metadata_token_provider
    with pytest.raises(LLMError, match="메타데이터 서버"):
        metadata_token_provider(lambda url, headers, timeout: _MetaResp({}, 404))()


def test_default_token_provider_uses_metadata_only_on_cloud_run(monkeypatch):
    from guardian.web import llm as web_llm
    monkeypatch.setattr(web_llm, "metadata_token_provider", lambda: "metadata")
    monkeypatch.setattr(web_llm, "gcloud_token_provider", lambda: "gcloud")
    monkeypatch.delenv("K_SERVICE", raising=False)
    assert web_llm.default_token_provider() == "gcloud"
    monkeypatch.setenv("K_SERVICE", "guardian-private")
    assert web_llm.default_token_provider() == "metadata"
