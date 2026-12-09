"""에이전트가 쓰는 LLM 연결 (기획안 17장: 기존 Vertex Gemini 호출 코드를 감싸기 — 추가 설치 없음).

지식 답변 에이전트는 '글 하나 넣고 글 하나 받기'만 필요하다:
  - 적합성 확인: JSON 으로 답 받기
  - 웹 검색:     Gemini 의 Google 검색 연동(grounding) → 근거 링크
  - 답변 작성:   검색 근거로 쉬운 설명

TextLLM 프로토콜만 맞추면 되므로 테스트에서는 가짜 LLM 을 끼운다.
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from typing import Protocol

from .. import llm_usage
from ..web.llm import MAX_OUTPUT_TOKENS, LLMError, VertexGemini

__all__ = ["GeminiText", "LLMError", "LLMReply", "TextLLM", "complete_as", "parse_json"]


@dataclass
class LLMReply:
    text: str
    sources: list[dict] = field(default_factory=list)   # [{title, url}] — Google 검색 연동일 때만


class TextLLM(Protocol):
    model: str

    def complete(self, system: str, prompt: str, *, json_output: bool = False,
                 google_search: bool = False) -> LLMReply: ...


class GeminiText:
    """VertexGemini(REST) → TextLLM."""

    def __init__(self, gemini: VertexGemini, max_tokens: int | None = None):
        self.gemini = gemini
        self.model = gemini.model
        self.max_tokens = max_tokens or MAX_OUTPUT_TOKENS

    def complete(self, system: str, prompt: str, *, json_output: bool = False,
                 google_search: bool = False) -> LLMReply:
        gen: dict = {"temperature": 0.2, "maxOutputTokens": self.max_tokens}
        if json_output:
            gen["responseMimeType"] = "application/json"
            # 판정·분류처럼 짧은 JSON 작업은 '생각' 단계를 줄여 빠르게 (측정: 1회 약 3.4초 → 2.5초).
            # GUARDIAN_LLM_THINKING=off 면 모델 기본값.
            level = os.environ.get("GUARDIAN_LLM_THINKING", "LOW").upper()
            if level in ("LOW", "MEDIUM", "HIGH"):
                gen["thinkingConfig"] = {"thinkingLevel": level}
        body: dict = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": gen,
        }
        if google_search:
            body["tools"] = [{"googleSearch": {}}]
        cand = self.gemini.post(body)
        parts = cand.get("content", {}).get("parts", [])
        text = "\n".join(p["text"] for p in parts if "text" in p and not p.get("thought")).strip()
        sources, seen = [], set()
        for chunk in (cand.get("groundingMetadata") or {}).get("groundingChunks") or []:
            web = chunk.get("web") or {}
            url = web.get("uri")
            if url and url not in seen:
                seen.add(url)
                sources.append({"title": web.get("title") or web.get("domain") or url, "url": url})
        return LLMReply(text=text, sources=sources)


def complete_as(purpose: str, llm: TextLLM, system: str, prompt: str, **kw) -> LLMReply:
    """용도 이름을 붙여 호출한다 (llm_usage 의 용도별 호출 수·토큰·비용 집계용)."""
    with llm_usage.purpose(purpose):
        return llm.complete(system, prompt, **kw)


_FENCE_RE = re.compile(r"^```(?:json)?\s*|\s*```$", re.S)


def parse_json(text: str) -> dict:
    """LLM 이 돌려준 JSON 읽기 (```json 울타리가 붙어 와도 읽는다). 실패하면 LLMError."""
    t = _FENCE_RE.sub("", text.strip())
    try:
        data = json.loads(t)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", t, re.S)
        if not m:
            raise LLMError(f"JSON 이 아닌 응답: {text[:120]}") from None
        try:
            data = json.loads(m.group(0))
        except json.JSONDecodeError:
            raise LLMError(f"JSON 이 아닌 응답: {text[:120]}") from None
    if not isinstance(data, dict):
        raise LLMError("JSON 객체가 아닌 응답")
    return data
