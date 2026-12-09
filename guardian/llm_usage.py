"""LLM 호출 기록: 용도별 호출 수 · 토큰 · 응답 시간 · 추정 비용.

모든 Gemini 호출은 VertexGemini.post_raw 한 곳을 지나므로 거기서 기록한다.
호출하는 쪽은 `with purpose("qa.relevance"):` 로 용도만 붙인다 (함수 모양은 그대로).

남기는 것: 시각 · 용도 · 모델 · 성공 여부 · 응답 시간 · 토큰 수 · 검색 연동 여부 · 오류 종류.
남기지 않는 것: 프롬프트·답변 내용, 사용자 식별자 (개인정보·비밀이 섞일 수 있어서).
"""
from __future__ import annotations

import contextvars
import json
import os
import sqlite3
import threading
import time
from collections import deque
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from datetime import date, datetime, timezone

__all__ = ["USAGE", "Call", "UsageLog", "estimate_cost", "purpose", "current_purpose"]

_PURPOSE: contextvars.ContextVar[str] = contextvars.ContextVar("llm_purpose", default="other")


@contextmanager
def purpose(name: str):
    """이 블록 안의 LLM 호출에 용도 이름을 붙인다."""
    token = _PURPOSE.set(name)
    try:
        yield
    finally:
        _PURPOSE.reset(token)


def current_purpose() -> str:
    return _PURPOSE.get()


# ---------------------------------------------------------------- 단가 (USD / 100만 토큰)
# 출처: Vertex AI 가격표 https://cloud.google.com/vertex-ai/generative-ai/pricing (2026-12-08 확인)
# 생각(thinking) 토큰은 출력 단가로 과금된다. global 이 아닌 리전은 10% 더 비싸다.
# Google 검색 연동은 토큰이 아니라 질의 단위 과금(월 5,000건 무료 후 1,000건당 $14)이라 비용에서 빼고 건수만 센다.
# 바꾸려면 환경변수 GUARDIAN_LLM_PRICES='{"모델": [입력, 출력]}' (모든 날짜에 그 값).
PRICES: dict[str, list[tuple[date, float, float]]] = {
    # (적용 시작일, 입력, 출력) — 시작일이 늦은 것부터 찾는다
    "gemini-3.8-flash": [(date(2027, 1, 1), 1.50, 7.50),
                         (date(2000, 1, 1), 0.75, 3.75)],      # 2026-12-31 까지 출시 할인가
}
NON_GLOBAL_MULTIPLIER = 1.10
PRICING_NOTE = ("Vertex AI 가격표 기준 추정 (2026-12-08 확인, 생각 토큰은 출력 단가). "
                "웹 검색 연동은 건수만 셈 — 월 5,000건 무료 후 1,000건당 $14")


def _price(model: str, day: date) -> tuple[float, float] | None:
    override = os.environ.get("GUARDIAN_LLM_PRICES")
    if override:
        try:
            got = json.loads(override).get(model)
            if got:
                return float(got[0]), float(got[1])
        except (ValueError, TypeError, IndexError):
            pass
    for start, p_in, p_out in PRICES.get(model, []):
        if day >= start:
            return p_in, p_out
    return None


def estimate_cost(model: str, location: str, input_tokens: int, output_tokens: int,
                  day: date | None = None) -> float | None:
    """추정 비용(USD). 단가를 모르는 모델이면 None."""
    p = _price(model, day or datetime.now(timezone.utc).date())
    if p is None:
        return None
    mult = 1.0 if location == "global" else NON_GLOBAL_MULTIPLIER
    return (input_tokens * p[0] + output_tokens * p[1]) / 1_000_000 * mult


# ---------------------------------------------------------------- 기록
@dataclass
class Call:
    ts: float
    purpose: str
    model: str
    location: str
    ok: bool
    ms: int
    input_tokens: int = 0
    output_tokens: int = 0          # 답변 토큰
    thinking_tokens: int = 0        # 생각 토큰 (출력 단가)
    search: bool = False            # Google 검색 연동을 썼는지
    error: str = ""                 # 실패면 종류 (예: "http_429", "timeout", "no_answer")

    @property
    def cost(self) -> float | None:
        day = datetime.fromtimestamp(self.ts, timezone.utc).date()
        return estimate_cost(self.model, self.location, self.input_tokens,
                             self.output_tokens + self.thinking_tokens, day)


_SCHEMA = """
CREATE TABLE IF NOT EXISTS llm_calls (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ts REAL NOT NULL,
  purpose TEXT NOT NULL,
  model TEXT NOT NULL,
  location TEXT NOT NULL,
  ok INTEGER NOT NULL,
  ms INTEGER NOT NULL,
  input_tokens INTEGER NOT NULL DEFAULT 0,
  output_tokens INTEGER NOT NULL DEFAULT 0,
  thinking_tokens INTEGER NOT NULL DEFAULT 0,
  search INTEGER NOT NULL DEFAULT 0,
  error TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_llm_calls_ts ON llm_calls(ts);
"""
RETENTION_DAYS = 90
_COLS = ("ts", "purpose", "model", "location", "ok", "ms", "input_tokens", "output_tokens",
         "thinking_tokens", "search", "error")
_INSERT = ("INSERT INTO llm_calls (ts, purpose, model, location, ok, ms, input_tokens, output_tokens, "
           "thinking_tokens, search, error) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)")
_SELECT = ("SELECT ts, purpose, model, location, ok, ms, input_tokens, output_tokens, thinking_tokens, search, error "
           "FROM llm_calls WHERE ts >= ? ORDER BY ts")


class UsageLog:
    """최근 호출은 메모리에, DB 를 붙이면 SQLite 에도 남긴다 (90일 지나면 지움)."""

    def __init__(self, keep: int = 2000):
        self._recent: deque[Call] = deque(maxlen=keep)
        self._lock = threading.Lock()
        self._conn: sqlite3.Connection | None = None

    def attach_db(self, db_path: str) -> None:
        conn = sqlite3.connect(db_path, check_same_thread=False)
        conn.executescript(_SCHEMA)
        conn.execute("DELETE FROM llm_calls WHERE ts < ?", (time.time() - RETENTION_DAYS * 86400,))
        conn.commit()
        with self._lock:
            self._conn = conn

    def record(self, call: Call) -> None:
        with self._lock:
            self._recent.append(call)
            if self._conn is not None:
                row = asdict(call)
                row["ok"], row["search"] = int(call.ok), int(call.search)
                self._conn.execute(_INSERT, tuple(row[c] for c in _COLS))
                self._conn.commit()

    def calls(self, since: float | None = None) -> list[Call]:
        with self._lock:
            if self._conn is None:
                return [c for c in self._recent if since is None or c.ts >= since]
            rows = self._conn.execute(_SELECT, (since or 0,)).fetchall()
        return [Call(**{**dict(zip(_COLS, r, strict=True)), "ok": bool(r[4]), "search": bool(r[9])}) for r in rows]

    def summary(self, since: float | None = None) -> dict:
        return summarize(self.calls(since))


def _pct(values: list[int], q: float) -> int | None:
    if not values:
        return None
    s = sorted(values)
    return s[min(len(s) - 1, int(round(q * (len(s) - 1))))]


def summarize(calls: list[Call]) -> dict:
    """용도별 · 전체 합계. 비용은 단가를 아는 호출만 더한다 (unpriced 에 모르는 호출 수)."""
    def agg(cs: list[Call]) -> dict:
        ok = [c for c in cs if c.ok]
        costs = [c.cost for c in ok]
        priced = [x for x in costs if x is not None]
        return {
            "calls": len(cs), "errors": len(cs) - len(ok), "search_calls": sum(c.search for c in cs),
            "input_tokens": sum(c.input_tokens for c in ok), "output_tokens": sum(c.output_tokens for c in ok),
            "thinking_tokens": sum(c.thinking_tokens for c in ok),
            "ms_p50": _pct([c.ms for c in ok], 0.5), "ms_p95": _pct([c.ms for c in ok], 0.95),
            "cost_usd": round(sum(priced), 6), "unpriced": len(costs) - len(priced),
        }
    by: dict[str, list[Call]] = {}
    for c in calls:
        by.setdefault(c.purpose, []).append(c)
    return {"total": agg(calls),
            "by_purpose": {k: agg(v) for k, v in sorted(by.items(), key=lambda kv: -len(kv[1]))},
            "since": min((c.ts for c in calls), default=None)}


USAGE = UsageLog()
